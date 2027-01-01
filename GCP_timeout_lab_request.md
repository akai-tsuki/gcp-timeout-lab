# GCP Timeout Lab — 構築・検証依頼

## 1. 目的

Google Cloud上に独立したタイムアウト検証用のサンプルシステムを構築し、ブラウザ・ロードバランサ・Cloud Functionsの各層で発生するタイムアウトの挙動を確認する。

同じディレクトリに配置した [GCP_timeout_lab_architecture.html](./GCP_timeout_lab_architecture.html) を、システム構成、検証対象、試験条件および期待結果の基準として参照する。

本プロジェクトは汎用的な個人検証用であり、公開可能な形で設計・実装・検証結果を整理する。他の環境の設定やデータ、会話履歴などは前提としない。

## 2. 依頼する作業

1. HTMLの構成・検証計画をレビューし、Google Cloud・Firebase・Terraformの公式ドキュメントに基づいて、実現性、注意点、不足事項を整理する。
2. 検証用アプリケーション、Terraform、Firebase Hosting用の静的ファイル、テストスクリプトおよび構築・削除手順を作成する。
3. ローカルでアプリケーションとWeb画面の動作を確認し、Terraformの構文・設定を検証する。
4. クラウド側の前提条件を確認し、構築計画と変更内容を提示する。必要な承認を受けた後、検証専用環境を構築する。
5. 検証を実施し、期待値と実測結果を比較する。ログを根拠にタイムアウト発生箇所を分析する。
6. 実測結果・判断根拠・再現手順・制約をドキュメント化し、公開用リポジトリとして整理する。

まずは設計レビュー、不足事項の抽出、ローカル実装・テストまで進める。対象のクラウド環境や権限、設定値が不明な場合は推測で補わず、必要な情報を依頼すること。

## 3. システム構成・実装条件

- Firebase Hosting：HTML、CSS、JavaScriptの静的配信。Cloud RunやCloud Functionsへの `rewrites` は設定しない。
- Webブラウザ：API用の別ドメインへHTTPSで直接リクエストする。サーバ待機時間とブラウザ待機上限を指定できる画面を作成し、`fetch` と `AbortController` で実装する。
- Classic Application Load Balancer：外部向けHTTPS、グローバルIP、Target HTTPS Proxy、URL Map、Backend Service、Serverless NEG。TerraformではClassicに対応する `EXTERNAL` を使用する。
- Backend Service：Serverless NEGを使用する。通常の30秒の `timeout_sec` は明示設定しない。
- Serverless NEG：Cloud Functions第2世代の実体となるCloud Runサービスを参照する。
- Cloud Functions第2世代：PythonのHTTP Function。既定リージョンは `asia-northeast1`、timeoutは60秒、最大インスタンス1、同時処理1。HTTP GETの `delay` パラメータにより0〜120秒待機し、JSONを返す。
- ログ：LBアクセスログ、Cloud Runリクエストログ、アプリ開始・完了ログをCloud Loggingで取得する。各リクエストに試験IDを付け、UTC時刻とIDで関連付ける。
- APIへのアクセスはHTTPSに限定し、検証端末の公開IPv4 /32だけをCloud Armorで許可する。デフォルト拒否とする。Functionの外部直接アクセスをingress制限で防ぎ、CORSは指定したHosting Originに限定する。CORSをアクセス制御とみなさない。

上記は設計条件である。サービス仕様やTerraformのprovider対応は公式情報で確認する。仕様や前提に矛盾が見つかった場合は、理由・根拠・代替案を示して判断を求め、無断で構成を変更しない。

### APIインターフェース

```http
GET https://<API_DOMAIN>/timeout-test?delay=40&id=TEST_ID
```

応答には試験ID、指定した待機秒数、実際の処理時間、結果を含める。不正な待機時間や試験IDはエラーとし、例外、CORS、入力検証もテストする。

Web画面では、API URL、待機時間、クライアント待機上限（1〜180秒）を指定し、実行・中止・HTTP結果・応答時間・開始／終了時刻・試験ID・エラーを表示する。結果履歴をJSONで保存できるようにする。秘密情報を静的ファイルやJavaScriptに埋め込まない。

## 4. タイムアウト検証

HTML構成図のT1〜T3を対応付けて検証する。

| ID | 対象 | Function待機 | クライアント上限 | 期待結果 |
|---|---|---:|---:|---|
| TC01〜02 | 疎通・正常系 | 0 / 10秒 | 90秒 | HTTP 200 |
| TC03 | T2：LB | 29秒 | 90秒 | HTTP 200 |
| TC04〜05 | T2：LB | 31 / 50秒 | 90秒 | 30秒超でもHTTP 200 |
| TC06 | T3：Function（curl） | 70秒 | 90秒 | 約60秒でHTTP 504の想定 |
| TC07 | T1：クライアント（curl） | 40秒 | 30秒 | curl exit 28の想定 |
| TC08 | T3：Function（ブラウザ） | 70秒 | 90秒 | HTTP 504、またはHTTP不明の通信エラー |
| TC09 | T1：ブラウザ | 40秒 | 30秒 | AbortControllerで中断 |
| TC10 | アクセス制御 | 0秒 | 90秒 | 許可外IPからのAPIリクエストは403 |
| TC11 | Ingress | 0秒 | 90秒 | 外部からFunction URIへの直接アクセスは不可 |
| TC12 | Hosting | 0秒 | 90秒 | DevToolsで静的ファイルとAPIのホストが異なることを確認 |

### 判定上の注意

- Serverless NEGを利用するBackend Serviceの通常の30秒タイムアウトは適用されないことを、30秒超の正常応答で確認する。仕様上の60分上限そのものは、このFunction timeout=60秒の構成では実測対象外とする。
- 通信中断とサーバ側の処理終了は別の事象である。開始・完了ログを確認し、処理継続の有無を記録する。
- プラットフォーム生成のHTTPエラーにCORSヘッダがない場合、ブラウザではHTTPステータスを読み取れないことがある。curlとログを照合し、通信エラーだけでFunction側のタイムアウトと断定しない。
- 起動時間・ネットワーク遅延・キュー待ちなどの誤差を考慮する。試験は直列とし、前の処理が継続している可能性を考慮して間隔をあける。
- 上表は期待値であり、実測結果ではない。失敗・未実施・ブロックされた試験も、原因とともに記録する。
- Firebase Hostingによるバックエンド転送、外部認証、API Gateway、負荷試験、外部監視ツールとの連携は対象外とする。

## 5. 成果物

以下を標準のリポジトリ構成とする。既存ファイルがない場合は作成し、既に存在する場合は内容を確認して必要な箇所のみ更新する。

```text
gcp-timeout-lab/
├── README.md                      # 目的・構築・検証・削除手順
├── GCP_timeout_lab_architecture.html # 構成・検証計画
├── GCP_timeout_lab_request.md     # この依頼書
├── .gitignore
├── app/
│   ├── main.py
│   └── requirements.txt
├── hosting/
│   ├── firebase.json
│   └── public/
│       ├── index.html
│       ├── style.css
│       └── app.js
├── terraform/
│   ├── versions.tf
│   ├── main.tf
│   ├── variables.tf
│   ├── outputs.tf
│   └── terraform.tfvars.example
├── scripts/
│   ├── local_api.py
│   └── test_timeout.py
├── tests/
├── docs/
│   ├── references.md
│   ├── test-plan.md
│   ├── local-validation.md
│   └── test-results.md
└── evidence/
    └── README.md
```

- README：Windows PowerShellまたは一般的なCLI環境で再現できる手順、必要な権限、API有効化、DNS／TLS、料金・アクセス制御、削除方法を記載する。
- Terraform：project ID、APIドメイン、許可IPなどを変数化し、サンプル値のみを配布する。適用前にformat・validate・planの結果を確認する。
- テスト：ローカルの正常系・異常系、ブラウザ操作、GCPでの実測。curlによるTC01〜TC07の試験をスクリプト化し、TC08〜TC12は手順と判定基準を明示する。
- 検証結果：試験ID、設定値、日時（UTC）、HTTPステータス／curl終了コード／ブラウザエラー、実測秒数、LB・Run・アプリログ、判定、差分、原因および残課題を記録する。
- 公式仕様：根拠となるドキュメントURL、確認日、利用したバージョンを記録する。

## 6. 実施条件と安全上の制約

- 検証専用のGoogle Cloud/Firebaseプロジェクトだけを対象にする。実際のサービス環境へ接続しない。
- GCPの設定変更、IAM変更、API有効化、DNS変更、`terraform apply` / `destroy`、Firebase deploy、クラウドへの試験リクエストは、対象・影響・費用を提示し、実行者の明示的な承認を受けるまで実行しない。
- 課金が発生するリソースを明示し、予算通知（課金停止ではない）を検討する。アクセス制限が確認できない場合は公開しない。組織ポリシーの回避や過大な権限付与は行わない。
- 構築に必要なプロジェクトID、API用ドメイン、公開IPv4 /32、認証、権限、課金の前提が不足する場合、未実施と記録して追加情報を求める。
- 実際の認証情報、秘密鍵、トークン、個人情報、実環境のプロジェクトID・IP・ドメイン、Terraform state/plan、未加工のログやスクリーンショットを公開対象に含めない。ローカル設定と証跡はGit管理外にし、サンプル値・マスキング済みの結果のみ公開可能とする。
- GitHubへのpushや公開範囲の変更はタスク対象外とし、別途明示的な指示がある場合のみ実行する。
- 事実、公式仕様、仮説、期待値、実測結果を区別し、未実施の試験を成功として扱わない。

## 7. 完了条件

1. HTMLで示した最小構成が実装され、構成図・実装・試験計画が一致している。
2. ローカルテストとクラウド構築前の検証が実施され、その結果が記録されている。
3. 承認されたクラウド環境でTC01〜TC12を実施し、T1〜T3の期待値・実測・判定根拠を説明できる。未実施や期待値との差異がある項目は明確に区別されている。
4. 再現可能な構築・試験・削除手順、公式仕様の参照先、残存課題がそろっている。
5. 公開対象のファイルに固有情報や秘密情報が含まれず、GitHubリポジトリとして共有できる状態になっている。

## 8. 最初の報告

まず次の4点を提示する。

- 構成レビューの結果と、要確認の技術的論点
- 不足している前提条件・権限・設定値
- 実装と検証の具体的な作業計画
- 作成・更新したファイルと、実施したローカルテストの結果

次の段階にクラウド変更が必要なら、変更内容と影響を提示し、承認待ちとする。
