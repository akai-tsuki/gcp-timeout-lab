# Function（Cloud Run）の処理が長いときの、タイムアウトの判定方法

Cloud Functions第2世代の実体はCloud Runなので、ログはCloud Runのものを見る。判定表の4つの状況は、すべて2027-01-01に実測した。

## 結論

- **Functionのタイムアウト**は、Cloud Runのリクエストログに「504」「上限とほぼ同じ処理時間」「上限に達したというメッセージ」の3つがそろうことで判定する。
- ただし、**Cloud Runの504は、クライアントが504を受け取ったことを意味しない**。クライアントが先に中断していても、Cloud Runには504が残る（下表のD）。
- **クライアントのタイムアウト**は、Cloud Runのログだけでは判定できない。切断は記録されず、200か504だけが残るため、ロードバランサ（LB）のログの `client_disconnected_before_any_response` を見る。
- どちらの場合も、**処理が完了したかどうかはアプリの完了ログで別に確認する**。

## 処理時間と上限の関係で、4つに分かれる

| | 条件 | クライアント | LBのログ | Cloud Runのログ | アプリ | 根拠 |
|---|---|---|---|---|---|---|
| A | 処理がどちらの上限よりも短い | 200 | 200 | 200 | 完了 | 実測（TC05） |
| B | Functionの上限に先に達する | 504。ブラウザでは通信エラー | 504、`response_sent_by_backend` | **504**、60.0秒、上限到達のメッセージ | 504の後に完了 | 実測（TC06、TC08） |
| C | クライアントの上限に先に達し、処理はFunctionの上限内に終わる | 中断 | ステータスなし、**`client_disconnected_before_any_response`** | 200、40.0秒 | 中断の後に完了 | 実測（TC07、TC09） |
| D | クライアントの上限に先に達し、処理はFunctionの上限も超える | 中断 | ステータスなし、**`client_disconnected_before_any_response`** | **504**、60.0秒、上限到達のメッセージ | 504の後に完了（70.0秒） | 実測（TC13） |

BとDは、Cloud Runのログでは区別できない。CとDは、LBのログでは区別できない。**LBとCloud Runの両方を見て、初めて4つに分けられる。**

LBの上限は60分で変更できない。このためFunctionの上限が60分未満なら、LBが先にタイムアウトすることは想定しなくてよい。Backend Serviceに表示される `timeoutSec: 30` は適用されない（TC04、TC05で実測）。

## 判定の手順

```mermaid
flowchart TD
    S["遅い、またはエラーになった<br/>リクエスト"] --> L{"LBのログに<br/>client_disconnected_… がある"}
    L -- "ある" --> C{"クライアントが先に切断した。<br/>Cloud Runのステータス"}
    C -- "200" --> C1["クライアントの上限だけを超えた（C）"]
    C -- "504" --> D1["両方の上限を超えた（D）"]
    L -- "ない" --> R{"Cloud Runの<br/>ステータス"}
    R -- "504" --> M{"処理時間が上限とほぼ同じで<br/>上限到達のメッセージがある"}
    M -- "はい" --> B["Functionのタイムアウト（B）"]
    M -- "いいえ" --> O["アプリや連携先が返した<br/>504の可能性"]
    R -- "200" --> A["タイムアウトではない（A）<br/>遅いだけ"]
    R -- "429 / 500" --> Q["インスタンスの空き待ち、<br/>またはアプリの異常"]
    C1 --> F["アプリの完了ログで<br/>処理が終わったかを確認"]
    D1 --> F
    B --> F
```

### 似ているが、Functionのタイムアウトではないもの

次の判別方法は公式のトラブルシューティングに基づくもので、この環境では再現していない。

| 症状 | 見分け方 |
|---|---|
| アプリや連携先が返した504 | 処理時間が上限より短く、上限到達のメッセージがない |
| インスタンスの空き待ち | 429または500。`no available instance` というメッセージが出る。最大インスタンス数や同時処理数が小さいと起きやすい |

## ログの検索条件

Cloud Loggingのログエクスプローラで使う。`SERVICE` はFunction名に、`48s` は自分の上限の8割程度に置き換える。以下は、いずれも今回の試験ログに対して実行し、狙った試験だけが見つかることを確認した。

**Functionのタイムアウト（B、D）** → TC06、TC08、TC13だけが該当。BとDの区別には、同じ `trace` のLBのログを見る

```text
resource.type="cloud_run_revision"
resource.labels.service_name="SERVICE"
log_id("run.googleapis.com/requests")
httpRequest.status=504
textPayload:"maximum request timeout"
```

**クライアントが先に切断（C、D）** → TC07、TC09、TC13だけが該当

```text
resource.type="http_load_balancer"
jsonPayload.statusDetails="client_disconnected_before_any_response"
```

**上限に近づいている処理（予兆）** → TC05、TC06、TC08、TC13が該当

```text
resource.type="cloud_run_revision"
resource.labels.service_name="SERVICE"
log_id("run.googleapis.com/requests")
httpRequest.latency>="48s"
```

**Functionの上限を過ぎてから完了した処理** → TC06、TC08、TC13だけが該当

```text
resource.type="cloud_run_revision"
resource.labels.service_name="SERVICE"
jsonPayload.event="request_completed"
jsonPayload.elapsed_seconds>60
```

最後の条件は、アプリが処理時間をログに出していることが前提になる（この検証用アプリの独自項目）。

## 1件のリクエストを、ログをまたいで追う

LBとCloud Runのリクエストログは `trace` の値が同じになる（TC05〜TC09、TC13で実測）。試験IDのような目印がなくても、片方の `trace` でもう片方を検索できる。

```text
trace="projects/PROJECT_ID/traces/TRACE_ID"
```

一方、この検証用アプリのログには `trace` が付いていなかった。代わりに試験IDで関連付けた。実際のシステムでは、次のどちらかを用意しておく。

- アプリのログに、受信した `X-Cloud-Trace-Context` ヘッダのトレースIDを `logging.googleapis.com/trace` として出力する。
- リクエストごとの業務IDを、URLかログに残す。

## 判定できるように、あらかじめ用意しておくこと

1. **アプリで開始・完了・処理時間をログに出す。** Cloud Runの504だけでは、処理が終わったかどうかが分からない。
2. **LBのアクセスログを有効にする。** 無効だと、クライアント側の切断を見落とす。
3. **ブラウザの「通信エラー」だけで判断しない。** Cloud Runが返す504にはCORSヘッダがなく、画面のJavaScriptからはステータスを読めない。
4. **更新系の処理は、再実行しても二重にならないようにする。** B、C、Dのどれでも、エラーになった後に処理が完了していた。

## 上限に含まれる時間

60秒の上限は、アプリの処理開始からではなく、Cloud Runがリクエストを受けてから数えられる。TC13では、受付からアプリの開始ログまで約0.8秒かかり、受付から60.0秒で打ち切られた。しばらくアクセスがなかった後の試験だったため、インスタンスの起動時間とみられる。起動に時間がかかる構成では、その分だけ処理に使える時間が短くなる。

## この結果の範囲

- 処理は `sleep` による待機で、各試験は1回ずつ実施した。CPUを使い続ける処理や、別の言語・フレームワークでは、504の後の動作が異なる可能性がある。
- 公式には、504の後もインスタンスは終了せず処理が続くことが「ある」とされ、必ず完了する保証はない。リクエスト処理中だけCPUを割り当てる課金方式では、途中で進まなくなることも考えられる。

根拠: [参照先](references.md)のR1、R2、R4、R5、R10、R11、R13。実測値は[クラウド検証の結果](test-results.md)。
