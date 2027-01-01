# 公式仕様の参照先

確認日はすべて2027-01-01。各ページに最終更新日の表示は確認できなかった。一部の長いページは、要約を通じて確認した（※）。クラウド構築の前に再確認する。

| 番号 | 内容 | URL |
|---|---|---|
| R1 | Serverless NEGの制限、60分のタイムアウト | https://docs.cloud.google.com/load-balancing/docs/negs/serverless-neg-concepts |
| R2 | 外部ALBのタイムアウトと再試行（※一部） | https://docs.cloud.google.com/load-balancing/docs/https/request-distribution |
| R3 | Cloud ArmorとServerless NEG | https://docs.cloud.google.com/armor/docs/integrating-cloud-armor |
| R4 | Cloud Runのリクエストタイムアウト | https://docs.cloud.google.com/run/docs/configuring/request-timeout |
| R5 | Cloud Runのトラブルシューティング（504とクライアント切断は※） | https://docs.cloud.google.com/run/docs/troubleshooting |
| R6 | ingress制限 | https://docs.cloud.google.com/run/docs/securing/ingress |
| R7 | Functionsのリリースノート（PythonのGA時期） | https://docs.cloud.google.com/functions/docs/release-notes |
| R8 | 未認証アクセスと組織ポリシー | https://docs.cloud.google.com/run/docs/authenticating/public |
| R9 | Googleマネージド証明書 | https://docs.cloud.google.com/load-balancing/docs/ssl-certificates/google-managed-certs |
| R10 | Cloud Runの課金設定とCPU割り当て | https://docs.cloud.google.com/run/docs/configuring/billing-settings |
| R11 | 最大インスタンス到達時の待機と429 | https://docs.cloud.google.com/run/docs/about-instance-autoscaling |
| R12 | Functionsのビルド用サービスアカウント | https://docs.cloud.google.com/functions/docs/securing/build-custom-sa |
| R13 | LBのログ項目（※一部） | https://docs.cloud.google.com/load-balancing/docs/https/https-logging-monitoring |
| R14 | Firebase Hostingの設定 | https://firebase.google.com/docs/hosting/full-config |
| R15 | LBの料金 | https://cloud.google.com/load-balancing/pricing |
| R16 | Cloud Armorの料金（※一部） | https://cloud.google.com/armor/pricing |
| R17 | Terraform: Functions第2世代 | https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/cloudfunctions2_function |
| R18 | Terraform: Backend Service | https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/compute_backend_service |
| R19 | `cloud.goog` のDNS設定 | https://docs.cloud.google.com/endpoints/docs/openapi/cloud-goog-dns-configure |
| R20 | Functionsの上限値（HTTP関数は最大60分） | https://docs.cloud.google.com/functions/quotas |
| R21 | HostingからCloud Runへの転送、必要なingress設定 | https://firebase.google.com/docs/hosting/cloud-run |
| R22 | Hostingの転送の60秒の上限 | https://firebase.google.com/docs/hosting/serverless-overview |
| R23 | LBのメトリクスの一覧と反映の遅れ（※） | https://docs.cloud.google.com/monitoring/api/metrics_gcp_i_o |
| R24 | Cloud Runのメトリクスの一覧と反映の遅れ（※） | https://docs.cloud.google.com/monitoring/api/metrics_gcp_p_z |
| R25 | ログベースの指標 | https://docs.cloud.google.com/logging/docs/logs-based-metrics |
| R26 | HostingのログをCloud Loggingに送る機能 | https://firebase.google.com/docs/hosting/web-request-logs-and-metrics |

R17とR18は、同じ内容の元ファイルをproviderのGitHubリポジトリで確認した。

## 利用バージョン

| 対象 | バージョン |
|---|---|
| Terraform | 1.17.3 |
| Google provider | 8.12.0 |
| Python | 3.13（Windowsは3.13.9、Linux VMは3.13.18） |
| functions-framework | 3.10.3 |
| pytest | 9.2.0 |
| Node.js / Firebase CLI | 26.15.1 / 16.0.1 |
| Chromium（Playwright） | 161.0.8219.4 |
