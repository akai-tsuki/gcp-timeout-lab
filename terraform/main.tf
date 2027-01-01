locals {
  name           = "gcp-timeout-lab"
  hosting_origin = coalesce(var.hosting_origin, "https://${var.project_id}.web.app")
  goog_domain    = "timeout-api.endpoints.${var.project_id}.cloud.goog"
  api_domain     = coalesce(var.api_domain, local.goog_domain)
  source_zip     = "${path.module}/../build/function-source.zip"

  services = toset([
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudfunctions.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "servicemanagement.googleapis.com",
    "storage.googleapis.com",
  ])

  build_roles = toset([
    "roles/artifactregistry.writer",
    "roles/logging.logWriter",
    "roles/storage.objectViewer",
  ])
}

resource "google_project_service" "lab" {
  for_each = local.services

  service            = each.value
  disable_on_destroy = false
}

# --- Function (Cloud Functions 2nd gen) ---------------------------------------

resource "google_service_account" "runtime" {
  account_id   = "${local.name}-run"
  display_name = "Timeout lab runtime (no roles)"

  depends_on = [google_project_service.lab]
}

resource "google_service_account" "build" {
  account_id   = "${local.name}-build"
  display_name = "Timeout lab function build"

  depends_on = [google_project_service.lab]
}

resource "google_project_iam_member" "build" {
  for_each = local.build_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.build.email}"
}

resource "google_storage_bucket" "source" {
  name                        = "${var.project_id}-timeout-lab-source"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true

  depends_on = [google_project_service.lab]
}

# Created by scripts/package_source.py. The hash in the name triggers redeploys.
resource "google_storage_bucket_object" "source" {
  name   = "function-${filesha256(local.source_zip)}.zip"
  bucket = google_storage_bucket.source.name
  source = local.source_zip
}

resource "google_cloudfunctions2_function" "api" {
  name     = local.name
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
    timeout_seconds                  = 60 # T3
    min_instance_count               = 0
    max_instance_count               = 1
    max_instance_request_concurrency = 1
    available_memory                 = "256M"
    ingress_settings                 = "ALLOW_INTERNAL_AND_GCLB"
    service_account_email            = google_service_account.runtime.email

    environment_variables = {
      ALLOWED_ORIGIN = local.hosting_origin
    }
  }

  depends_on = [google_project_iam_member.build]
}

# The load balancer does not add credentials, so the service must accept
# unauthenticated calls. Ingress and Cloud Armor restrict who can reach it.
resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloudfunctions2_function.api.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# --- Classic Application Load Balancer ----------------------------------------

resource "google_compute_region_network_endpoint_group" "api" {
  name                  = "${local.name}-neg"
  region                = var.region
  network_endpoint_type = "SERVERLESS"

  cloud_run {
    service = basename(google_cloudfunctions2_function.api.service_config[0].service)
  }
}

resource "google_compute_security_policy" "api" {
  name        = "${local.name}-armor"
  description = "Allow only the test client; deny everything else."

  rule {
    action      = "allow"
    priority    = 1000
    description = "Test client"

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = [var.allowed_ipv4_cidr]
      }
    }
  }

  rule {
    action      = "deny(403)"
    priority    = 2147483647
    description = "Default deny"

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
  }

  depends_on = [google_project_service.lab]
}

# T2: timeout_sec is intentionally not set. It does not apply to serverless NEGs.
resource "google_compute_backend_service" "api" {
  name                  = "${local.name}-bks"
  load_balancing_scheme = "EXTERNAL"
  protocol              = "HTTPS"
  enable_cdn            = false
  security_policy       = google_compute_security_policy.api.id

  backend {
    group = google_compute_region_network_endpoint_group.api.id
  }

  log_config {
    enable      = true
    sample_rate = 1.0
  }
}

resource "google_compute_url_map" "api" {
  name            = "${local.name}-urlmap"
  default_service = google_compute_backend_service.api.id
}

# DNS only: Service Management creates an A record for the cloud.goog name.
# The Endpoints proxy is not used and API traffic does not pass through it.
resource "google_endpoints_service" "dns" {
  count = var.api_domain == null ? 1 : 0

  service_name = local.goog_domain
  openapi_config = yamlencode({
    swagger = "2.0"
    info    = { title = local.name, version = "1.0.0" }
    host    = local.goog_domain
    schemes = ["https"]
    "x-google-endpoints" = [{
      name   = local.goog_domain
      target = google_compute_global_address.api.address
    }]
    paths = {
      "/timeout-test" = {
        get = {
          operationId = "timeoutTest"
          responses   = { "200" = { description = "OK" } }
        }
      }
    }
  })

  depends_on = [google_project_service.lab]
}

resource "google_compute_managed_ssl_certificate" "api" {
  name = "${local.name}-cert"

  managed {
    domains = [local.api_domain]
  }

  depends_on = [google_project_service.lab, google_endpoints_service.dns]
}

resource "google_compute_target_https_proxy" "api" {
  name             = "${local.name}-https-proxy"
  url_map          = google_compute_url_map.api.id
  ssl_certificates = [google_compute_managed_ssl_certificate.api.id]
}

resource "google_compute_global_address" "api" {
  name = "${local.name}-ip"

  depends_on = [google_project_service.lab]
}

# HTTPS only: no forwarding rule is created for port 80.
resource "google_compute_global_forwarding_rule" "https" {
  name                  = "${local.name}-https"
  load_balancing_scheme = "EXTERNAL"
  ip_address            = google_compute_global_address.api.id
  port_range            = "443"
  target                = google_compute_target_https_proxy.api.id
}
