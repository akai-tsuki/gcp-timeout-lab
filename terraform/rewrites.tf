# Second path: browser -> Firebase Hosting rewrites -> this function.
# It bypasses the load balancer and Cloud Armor, so the function requires a token.
resource "google_cloudfunctions2_function" "rewrites" {
  count = var.enable_hosting_rewrites ? 1 : 0

  name     = "${local.name}-hosting"
  location = var.region

  build_config {
    runtime         = "python313"
    entry_point     = "timeout_test"
    service_account = google_service_account.build.id

    source {
      storage_source {
        bucket = google_storage_bucket.source.name
        object = google_storage_bucket_object.source.name
      }
    }
  }

  service_config {
    timeout_seconds                  = 120 # Longer than the 60 s limit of Hosting
    min_instance_count               = 0
    max_instance_count               = 1
    max_instance_request_concurrency = 10 # Room for the requests that Hosting resends
    available_memory                 = "256M"
    available_cpu                    = "1"         # Required when concurrency is above 1
    ingress_settings                 = "ALLOW_ALL" # Hosting rewrites fail with 403 otherwise
    service_account_email            = google_service_account.runtime.email

    environment_variables = {
      REQUIRED_TOKEN = var.rewrites_token
    }
  }

  depends_on = [google_project_iam_member.build]
}

resource "google_cloud_run_v2_service_iam_member" "rewrites_public" {
  count = var.enable_hosting_rewrites ? 1 : 0

  name     = google_cloudfunctions2_function.rewrites[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}
