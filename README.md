# GCP Timeout Lab

ブラウザ、ロードバランサ、Cloud Functions第2世代のどこでタイムアウトが起きるかを確かめる検証環境。

```text
ブラウザ ─ HTTPS ─ Firebase Hosting（静的ファイルのみ、rewritesなし）
   └──── HTTPS ─ Classic ALB ─ Backend Service + Cloud Armor ─ Serverless NEG ─ Cloud Functions（60秒）
```

**状態:** ローカルのアプリと画面、Terraformの `validate`、モックテスト、TC01〜TC13は想定どおり（2027-01-01）。Hostingのrewrites経由の試験では、想定外の送り直しを確認した。検証環境は同日に削除済み。

| 文書 | 内容 |
|---|---|
| **[最終レポート](docs/monitoring-report.md)** | **タイムアウトを検知するために、何を監視するか** |
| [構成図](GCP_timeout_lab_architecture.html) / [依頼書](GCP_timeout_lab_request.md) | 構成と要件 |
| [設計レビュー](docs/design-review.md) | 実現性、注意点、判断が必要な点 |
| [試験計画](docs/test-plan.md) / [クラウド結果](docs/test-results.md) | TC01〜TC12 |
| [タイムアウトの判定方法](docs/timeout-detection.md) | Functionの処理が長いときの見分け方とログの検索条件 |
| [タイムアウト値の設定場所](docs/timeout-settings.md) | クライアント、LB、Cloud Runの上限がどこで決まるか |
| [結果の図](docs/images/timeout-timeline.svg) / [図と比較表](docs/visual-summary.html) | 実測のタイムライン。比較表はHTMLなので、ダウンロードしてブラウザで開く |
| [rewritesありの構成案](docs/hosting-rewrites-plan.md) / [結果](docs/hosting-rewrites-results.md) | Hosting経由でCloud Runを呼ぶ場合。**60秒を超えると、1回の送信で処理が最大16回実行された** |
| [ローカル検証](docs/local-validation.md) / [参照先](docs/references.md) | 実施結果と根拠 |

## ローカルで動かす

Python 3.13とcurlが必要。

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r tests/requirements.txt
.venv\Scripts\python -m pytest tests
.venv\Scripts\python scripts/local_api.py
```

Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r tests/requirements.txt
.venv/bin/python -m pytest tests
.venv/bin/python scripts/local_api.py
```

http://127.0.0.1:5000/ を開き、API URLに `http://127.0.0.1:8080/timeout-test` を指定する。別の端末からcurlの試験も実行できる（全件で約5分）。

```powershell
.venv\Scripts\python scripts/test_timeout.py http://127.0.0.1:8080/timeout-test --interval 1
```

## Terraformを検証する

Terraform 1.9以降が必要（1.17.3で作成）。次の手順はGoogle Cloudに接続せず、認証情報も使わない。

```bash
python3 scripts/package_source.py
cd terraform
terraform init -backend=false
terraform fmt -check -recursive
terraform validate
terraform test
```

`certificate signed by unknown authority` で失敗する場合は、セキュリティソフトのTLS検査が原因の可能性がある。影響を受けない環境で実行する。

## Linux VMで開発する

VMに必要なもの: SSH接続、git、curl、Python 3.13（venvを含む）、Terraform。クラウド構築時はgcloudとNode.js（Firebase CLI用）も使う。目安は2 vCPU、メモリ4GB、ディスク20GB（4 vCPU、8GB、32GBのUbuntu 24.04で確認）。

Ubuntu 24.04の標準Pythonは3.12なので、[uv](https://docs.astral.sh/uv/)で3.13の仮想環境を作る。

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r tests/requirements.txt
```

`.venv/`、`.tools/`、`build/`、`terraform/.terraform/` はOSごとに異なるため、コピーせずVMで作り直す。

画面は、手元のPCからSSHのポート転送で開ける。

```powershell
ssh -L 5000:127.0.0.1:5000 -L 8080:127.0.0.1:8080 USER@VM_HOST
```

Google CloudとGitHubには、VMから接続する。表示されるURLを手元のブラウザで開いて認証する。認証情報はVMのホームディレクトリに保存されるため、VMを共有しない。

```bash
gcloud auth login --no-launch-browser
gcloud config set project PROJECT_ID
gh auth login
```

TC08とTC09は、TLS検査をするソフトが入っていないブラウザで行う。画面のないVMでは、ヘッドレスChromiumで自動実行できる。

```bash
uv pip install --python .venv/bin/python playwright
.venv/bin/playwright install --with-deps --only-shell chromium
.venv/bin/python scripts/test_browser.py https://PROJECT_ID.web.app https://API_DOMAIN/timeout-test --confirm-cloud
```

Node.jsの起動時に `libatomic.so.1` がないと表示された場合は、`sudo apt-get install libatomic1` を実行する。

## クラウドに構築する

**変更と課金が発生する。対象と費用を確認し、承認を得てから実行する。**

### 事前に用意するもの

- 検証専用のGoogle Cloudプロジェクト（課金有効、Firebaseを追加済み）
- API用ドメインは不要。既定でGoogleの無料サブドメイン `timeout-api.endpoints.PROJECT_ID.cloud.goog` を作る。独自ドメインを使う場合だけ、`api_domain` に指定する
- 試験端末のグローバルIPv4（/32）。自宅などの固定でない回線では変わることがある
- 構築者の権限。Editor相当に加え、プロジェクトIAM、Cloud Run IAM、サービスアカウントの管理が必要。個別に付ける場合の例:
  `roles/serviceusage.serviceUsageAdmin`、`roles/resourcemanager.projectIamAdmin`、`roles/iam.serviceAccountAdmin`、`roles/iam.serviceAccountUser`、`roles/cloudfunctions.admin`、`roles/run.admin`、`roles/storage.admin`、`roles/compute.loadBalancerAdmin`、`roles/compute.securityAdmin`、`roles/firebasehosting.admin`、`roles/servicemanagement.admin`、`roles/logging.viewer`

Terraformが有効化するAPIは `terraform/main.tf` の `local.services` にある。初回だけは、Service Usage APIとCloud Resource Manager APIの手動での有効化が必要になることがある。

### 費用の目安

| 項目 | 単価（2027-01-01確認） | 30日間の概算 |
|---|---|---:|
| 転送ルール（5件まで） | $0.025/時 | 約$18 |
| Cloud Armorポリシー | 約$5/月 | 約$5 |
| Cloud Armorルール（2件で計算） | 約$1/月・件 | 約$2 |

合計は月$25前後、1日なら$1未満。Functions、ビルド、ストレージ、ログ、通信、ドメインは含まない。予算通知を設定する。ただし通知だけでは課金は止まらない。

### 手順

1. `terraform/terraform.tfvars.example` を `terraform.tfvars` にコピーして編集する。
2. 認証し、計画を確認する。

   ```bash
   gcloud auth application-default login --no-launch-browser
   python3 scripts/package_source.py
   cd terraform
   terraform init
   terraform plan -out tfplan
   ```

3. 計画の承認後に適用する。APIの有効化やIAMの反映が間に合わず失敗した場合は、数分待って計画からやり直す。

   ```bash
   terraform apply tfplan
   ```

4. 独自ドメインを使う場合だけ、`terraform output load_balancer_ip` の値をAレコードに設定する。AAAAレコードは作らない。`cloud.goog` の場合は自動で設定される。
5. 証明書がACTIVEになるまで待つ。

   ```bash
   gcloud compute ssl-certificates describe gcp-timeout-lab-cert --global --format="value(managed.status)"
   ```

6. 許可外の回線から403になることを確認する（TC10）。確認できなければ公開を続けない。
7. 画面を配信する。

   ```bash
   cd hosting
   npx firebase-tools login
   npx firebase-tools deploy --only hosting --project PROJECT_ID
   ```

8. [試験計画](docs/test-plan.md)に従って実施する。

CORSで許可するのは `https://PROJECT_ID.web.app` だけ。`firebaseapp.com` から開くと、APIの応答を読めない。

## 削除する

```bash
cd hosting
npx firebase-tools hosting:disable --project PROJECT_ID
cd ../terraform
terraform plan -destroy -out tfplan
terraform apply tfplan
```

続けて次を行う。

- 独自ドメインを使った場合は、Aレコードを削除する。
- `gcf-v2-sources-*` と `gcf-v2-uploads-*` のバケット、Artifact Registryの `gcf-artifacts` が残っていないか確認する。
- 有効化したAPIは無効に戻らない。プロジェクトが不要なら、プロジェクトごと削除するのが確実。

## 公開前の確認

`git status` で、`*.tfvars`、state、plan、`evidence/` の中身が含まれていないことを確認する。CORSは読み取り元のページを制限するだけで、アクセス制御ではない。アクセス元はCloud Armorとingressで制限している。

## ライセンス

[MIT License](LICENSE)
