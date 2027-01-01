# 構成案: Firebase Hostingのrewrites経由でCloud Runを呼ぶ場合のタイムアウト検証

**状態: 2027-01-01に実施済み。** この文書の期待値と仮説は、実施前のまま残している。R05とR06は期待と異なったため、新しいFunctionを同時処理10件・CPU 1に変更して再試験した。実測は [hosting-rewrites-results.md](hosting-rewrites-results.md) を参照。

## 確かめたいこと

Firebase HostingからCloud Runへ転送すると、**Hostingに60秒の上限がある**と公式に書かれている（R21、R22）。Cloud Runの上限を120秒に延ばし、次の3点を実測する。

1. 70秒の処理は、Hostingの60秒で504になるか。
2. そのとき、Cloud Runの処理は続くか。ログから「Hostingで切れた」と判定できるか。
3. 画面とAPIが同じドメインになると、ブラウザで504を読み取れるか。

## 構成

```mermaid
flowchart LR
    B["ブラウザ"] -- "既存の画面" --> H1["Hosting（既存サイト）<br/>rewritesなし"]
    B -- "既存のAPI" --> L["LB + Cloud Armor"] --> F1["既存のFunction<br/>上限60秒"]
    B -- "新しい画面とAPI" --> H2["Hosting（新しいサイト）<br/>rewritesあり・上限60秒"]
    H2 -- "/timeout-test" --> F2["新しいFunction<br/>上限120秒・トークン必須"]
```

既存の経路と並べて新しい経路を作る。既存のサイト、LB、Cloud Armor、ingress制限の設定は変えない。

| 項目 | 既存 | 新しい経路 | 理由 |
|---|---|---|---|
| Hostingのサイト | 既定のサイト | 2つ目のサイトを追加 | 「rewritesなし」の構成をそのまま残す |
| Function名 | `gcp-timeout-lab` | `gcp-timeout-lab-hosting` | 既存の制限を緩めない |
| Functionの上限 | 60秒 | **120秒** | Hostingの60秒と区別する |
| ingress | 内部とLBのみ | **すべて** | rewritesに必要。制限すると403になる（R21） |
| アクセス制御 | Cloud Armor | **トークン** | Cloud Armorを通らないため |
| 最大インスタンス / 同時処理 | 1 / 1 | 1 / 1 | 条件をそろえ、費用も抑える |

新しいサイトの `firebase.json` に、次の設定を加える。

```json
"rewrites": [
  {
    "source": "/timeout-test",
    "run": { "serviceId": "gcp-timeout-lab-hosting", "region": "asia-northeast1" }
  }
]
```

## アクセス制御

新しいFunctionは、HostingのURLからも、Cloud Runの直接のURLからも、誰でも到達できる。依頼書の「アクセス制限が確認できない場合は公開しない」を満たすため、次のようにする。

- リクエストヘッダ `X-Lab-Token` が一致しなければ、待機せずに401を返す。
- トークンはVMで乱数から作り、Git管理外の `terraform.tfvars` だけに書く。
- 画面では実行時に手で入力する。静的ファイル、URL、結果の履歴には残さない。
- 試験のときだけ作り、終わったらすぐに削除する。

トークンはFunctionの環境変数とTerraformのstateにも保存されるため、プロジェクトの閲覧権限がある人には見える。短期間の検証用としては許容し、実際のシステムではSecret Managerと利用者の認証を使う。

## 試験

| ID | 経路 | 待機 / クライアント上限 | 期待値 | 確かめること |
|---|---|---|---|---|
| R01 | ブラウザ → Hosting | 0 / 90秒 | 200。画面とAPIが同じホスト | 転送されること |
| R02 | curl → Hosting | 0 / 90秒、トークンなし | 401 | アクセス制御。**最初に実施** |
| R03 | curl → Hosting | 50 / 90秒 | 200 | 60秒以内は成功すること |
| R04 | curl → Cloud Run直接 | 70 / 90秒 | 200、約70秒 | Cloud Run自体は70秒を処理できること（対照） |
| R05 | curl → Hosting | 70 / 90秒 | **約60秒で504** | Hostingの60秒の上限 |
| R06 | ブラウザ → Hosting | 70 / 90秒 | 約60秒で504。**ステータスを読める見込み** | 既存のTC08（通信エラー）との違い |
| R07 | ブラウザ → Hosting | 40 / 30秒 | 30秒で中断。サーバは完了する見込み | 既存のTC09との比較 |

アクセス制御を確かめるR02から始め、失敗したらそこで止める。直列で実施し、前の処理が終わる時刻から15秒以上空ける。所要時間は約7分。

R04が200でR05が504なら、違いは経路だけなので、切ったのはHostingだと言える。

## ログでの判定（仮説）

この経路にはLBのログがない。次の組み合わせになると予想する。

| | クライアント | Cloud Run | アプリ |
|---|---|---|---|
| Hostingの上限（R05） | 60秒で504 | **504以外**。処理時間は約70秒 | 70秒で完了 |
| Functionの上限（既存のTC06） | 60秒で504 | 504、上限到達のメッセージ | 70秒で完了 |

つまり、**クライアントは504なのにCloud Runに504がなければ、Hosting側で切れた**と判定できる見込み。

## まだ分かっていないこと

- Hostingが転送に失敗したとき、自動で再試行するか。同じ試験IDの `request_started` が2回出ないかで確認する。
- Hostingのアクセスログを、Cloud Loggingで見られるか。見られる場合は判定に加える。
- Hostingが切断したことが、Cloud Runのログにどう残るか。

## ローカルでの確認結果

2027-01-01に、Hostingの転送をまねたローカルサーバで実施した。

- R01〜R04とR07は期待どおり。
- R05とR06は、ローカルでは判定できない。Hostingの60秒の上限がなく、70秒で200になる。
- トークンは、試験の証跡にもサーバのログにも残らなかった。

## 変更したファイル

| 対象 | 内容 |
|---|---|
| `app/main.py` | 環境変数でトークンが指定されたときだけ、ヘッダを確認する |
| `hosting/public/` | トークンの入力欄を追加する。空欄ならヘッダを送らず、既存の動作は変わらない |
| `hosting/firebase.rewrites.json` | 新しいサイト用の設定。既存の `firebase.json` は変えない |
| `terraform/rewrites.tf` | 新しいFunctionと呼び出し許可を追加する。既定では作らず、変数 `enable_hosting_rewrites` で有効にする |
| `scripts/test_rewrites.py`、`tests/` | R01〜R07とトークン確認のテストを追加する |

`app/main.py` を変えると、同じソースを使う既存のFunctionも再デプロイされる。設定と動作は変わらないが、変更後にTC01で疎通を確認する。

## 費用と削除

- LBやCloud Armorのような固定費は増えない。Functionの実行とビルドの従量分だけで、ごくわずかな見込み。最大1インスタンスなので、不正に呼ばれた場合も増え方は限られる。
- 終了後は、変数を無効にして適用し、新しいFunctionを削除する。新しいサイトはFirebase CLIで削除する。

## 対象外

- 60秒を超える処理を成功させる方法（非同期処理など）
- Hostingのキャッシュの検証。APIは `Cache-Control: no-store` を返す
- 利用者の認証

根拠: [参照先](references.md)のR6、R21、R22。
