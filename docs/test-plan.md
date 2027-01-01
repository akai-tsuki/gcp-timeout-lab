# 試験計画

構成と期待値の基準は [構成図](../GCP_timeout_lab_architecture.html)。結果は [test-results.md](test-results.md) に記録する。

## 実施前の確認

- 証明書がACTIVEで、許可した端末から `delay=0` が200になる。
- 試験端末のグローバルIPv4が `allowed_ipv4_cidr` と一致する。
- TLS検査をするソフトやプロキシを経由していない（証明書の発行者で確認）。
- 試験は直列で行う。curlとブラウザを同時に実行しない。

## TC01〜TC07（curl）

`python scripts/test_timeout.py https://API_DOMAIN/timeout-test --origin https://PROJECT_ID.web.app --confirm-cloud`

| ID | 対象 | 待機 / 上限 | スクリプトの合格条件 |
|---|---|---|---|
| TC01〜02 | 正常系 | 0, 10 / 90秒 | HTTP 200、応答の試験IDが一致 |
| TC03 | T2 | 29 / 90秒 | 同上 |
| TC04〜05 | T2 | 31, 50 / 90秒 | 同上（30秒を超えて成功） |
| TC06 | T3 | 70 / 90秒 | HTTP 504、59〜75秒 |
| TC07 | T1 | 40 / 30秒 | curl exit 28、29.5〜33秒 |

スクリプトの合格は「期待値と一致した」という意味で、発生箇所の確定ではない。次のログと照合して確定する。

## TC08〜TC12（手動）

| ID | 手順 | 合格条件 |
|---|---|---|
| TC08 | 画面でTC08を選び実行（70 / 90秒） | 約60秒でHTTP 504または通信エラー。同じ試験IDのRunログが504 |
| TC09 | 画面でTC09を選び実行（40 / 30秒） | 約30秒で「クライアント側タイムアウト」。完了ログの有無を記録 |
| TC10 | 自分が管理する許可外の回線から `curl -i "https://API_DOMAIN/timeout-test?delay=0&id=TC10-1"` | HTTP 403。LBログが `denied_by_security_policy` で、アプリログがない |
| TC11 | `curl -i "FUNCTION_URI/timeout-test?delay=0&id=TC11-1"`（URIは `terraform output function_uri`） | 応答がFunctionのものではない（仕様上は404）。アプリログがない |
| TC12 | DevToolsのNetworkを開いて画面を再読み込みし、TC12を実行 | 静的ファイルはHosting、APIはAPIドメイン。Hostingへの `/timeout-test` がない |
| TC13（追加） | `curl -i --max-time 30 "https://API_DOMAIN/timeout-test?delay=70&id=TC13-1"` | curl exit 28。LBに `client_disconnected_before_any_response`、Cloud Runに504 |

TC10は許可リストを変更して代用しない。許可外の回線がなければ未実施と記録する。

## ログの確認

`TEST_ID` を置き換え、Cloud Loggingのログエクスプローラで検索する。

```text
# LB
resource.type="http_load_balancer" httpRequest.requestUrl:"TEST_ID"

# Cloud Runリクエスト
resource.type="cloud_run_revision" log_id("run.googleapis.com/requests") httpRequest.requestUrl:"TEST_ID"

# アプリ
resource.type="cloud_run_revision" jsonPayload.test_id="TEST_ID"
```

| 観測 | 判定 |
|---|---|
| クライアントとRunがともに504、Runのlatencyが約60秒 | T3。Functionのタイムアウト |
| クライアントは中断、Runは200またはアプリ完了ログあり | T1。クライアントだけが待つのをやめた |
| LBが504で、対応するRunの504がない | Function以外が原因。`statusDetails` を調べる |
| 429 | 前の処理と重なった。無効とし、間隔を空けて再実施 |
| ブラウザだけが通信エラー | 原因を確定しない。CORS、TLS、Cloud Armorをcurlとログで切り分ける |

ログの反映には時間がかかる。完了ログがない場合は、数分待って再検索してから「なし」と記録する。
