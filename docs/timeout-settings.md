# タイムアウトの値は、どこで設定されているか

タイムアウトが起きたときの見分け方は [timeout-detection.md](timeout-detection.md) を参照。

## 一覧

| 対象 | この検証での上限 | 設定している場所 | 変更できる範囲 |
|---|---|---|---|
| クライアント（ブラウザ） | 30秒または90秒 | 画面の「クライアント待機上限」。[app.js](../hosting/public/app.js) のタイマーと `AbortController` で中断する | 1〜180秒（この画面の仕様） |
| クライアント（curl） | 30秒または90秒 | `--max-time`。[test_timeout.py](../scripts/test_timeout.py) の `CASES` で試験ごとに指定 | 自由 |
| LB | 60分 | **設定する場所はない**。Serverless NEGを使う場合の、Google Cloud側の固定値 | 変更できない |
| Cloud Run（Function） | 60秒 | [main.tf](../terraform/main.tf) の `timeout_seconds` | HTTP関数は最大60分 |

処理が長引くと、最も短い上限に最初に達する。クライアントの上限が30秒の試験ではクライアントが、90秒の試験ではCloud Run（60秒）が先になる。

## 間違えやすい点

### LBの `timeoutSec: 30` は、実際の上限ではない

Backend Serviceの設定には `timeoutSec: 30` と表示される。Terraformでは指定していないため、既定値とみられる。Serverless NEGには適用されず、50秒の処理も成功した（TC05）。

ただし、**バックエンドがServerless NEG以外（VMなど）の場合は、この値が実際の上限になる**。調査では、値を見る前にNEGの種類を確認する。

### クライアントの上限は、Google Cloudの設定には出てこない

呼び出す側のプログラムが決める値なので、呼び出し元のコードや設定を確認する。ライブラリやツールに既定値がある場合は、指定していなくてもタイムアウトする。

### Cloud Runの値は、Functionの設定から反映される

Functionの `timeout_seconds` が、実体であるCloud Runサービスの `timeoutSeconds` になる。Terraformで管理している場合は、コンソールで直接変えずにTerraformを変更する。直接変えると、次の適用で元に戻ることがある。

### 60秒には、起動時間も含まれるとみられる

上限は、アプリの処理開始からではなく、Cloud Runがリクエストを受けてから数えられる。TC13では、受付からアプリの開始ログまで約0.8秒かかり、受付から60.0秒で打ち切られた。しばらくアクセスがなかった後の試験だったため、0.8秒の大部分はインスタンスの起動時間とみられる。

## 現在の値を確認するコマンド

設定を変更しない、読み取りだけのコマンド。いずれもこの検証環境で実行し、コメントの値が返ることを確認した。

```bash
# Cloud Run（Function）の上限 → 60
gcloud run services describe SERVICE --region REGION \
  --format="value(spec.template.spec.timeoutSeconds)"

# NEGの種類 → SERVERLESS なら、次のtimeoutSecは適用されない
gcloud compute network-endpoint-groups list \
  --format="table(name,networkEndpointType)"

# Backend Serviceに表示される値 → 30
gcloud compute backend-services describe BACKEND_SERVICE --global \
  --format="value(timeoutSec)"
```

根拠: [参照先](references.md)のR1、R2、R4、R20。実測値は[クラウド検証の結果](test-results.md)。
