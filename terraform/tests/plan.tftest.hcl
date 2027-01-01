# Runs against a mock provider: no credentials, no network calls to Google Cloud.
mock_provider "google" {}

variables {
  project_id        = "example-lab-project"
  allowed_ipv4_cidr = "203.0.113.10/32"
}

run "design_conditions" {
  command = plan

  assert {
    condition     = google_compute_backend_service.api.load_balancing_scheme == "EXTERNAL" && google_compute_global_forwarding_rule.https.load_balancing_scheme == "EXTERNAL"
    error_message = "The load balancer must be the classic scheme."
  }
  assert {
    condition     = google_compute_global_forwarding_rule.https.port_range == "443"
    error_message = "Only HTTPS may be exposed."
  }
  assert {
    condition     = google_compute_backend_service.api.log_config[0].enable && google_compute_backend_service.api.log_config[0].sample_rate == 1 && !google_compute_backend_service.api.enable_cdn
    error_message = "Logs must be sampled at 100% and CDN disabled."
  }
  assert {
    condition = (
      google_cloudfunctions2_function.api.service_config[0].timeout_seconds == 60 &&
      google_cloudfunctions2_function.api.service_config[0].max_instance_count == 1 &&
      google_cloudfunctions2_function.api.service_config[0].max_instance_request_concurrency == 1 &&
      google_cloudfunctions2_function.api.service_config[0].ingress_settings == "ALLOW_INTERNAL_AND_GCLB"
    )
    error_message = "Function settings differ from the design."
  }
  assert {
    condition     = google_cloudfunctions2_function.api.service_config[0].environment_variables["ALLOWED_ORIGIN"] == "https://example-lab-project.web.app"
    error_message = "CORS must default to the project's Hosting origin."
  }
}

# Mock apply: nothing is created. Some rule attributes are only known after apply.
run "mock_apply" {
  command = apply

  assert {
    condition = (
      length(google_compute_security_policy.api.rule) == 2 &&
      [for r in google_compute_security_policy.api.rule : r.action if r.priority == 2147483647] == ["deny(403)"] &&
      flatten([for r in google_compute_security_policy.api.rule : r.match[*].config[*].src_ip_ranges if r.action == "allow"]) == ["203.0.113.10/32"]
    )
    error_message = "Cloud Armor must allow only the test client and deny by default."
  }
}

run "goog_domain_by_default" {
  command = apply

  assert {
    condition     = google_compute_managed_ssl_certificate.api.managed[0].domains == tolist(["timeout-api.endpoints.example-lab-project.cloud.goog"])
    error_message = "The certificate must cover the cloud.goog name."
  }
  assert {
    condition     = yamldecode(google_endpoints_service.dns[0].openapi_config)["x-google-endpoints"][0].target == google_compute_global_address.api.address
    error_message = "The cloud.goog name must point to the load balancer."
  }
}

run "own_domain_replaces_goog_domain" {
  command = plan
  variables {
    api_domain = "timeout-api.example.com"
  }

  assert {
    condition     = length(google_endpoints_service.dns) == 0 && output.api_url == "https://timeout-api.example.com/timeout-test"
    error_message = "An own domain must not create a cloud.goog name."
  }
}

run "rejects_wide_range" {
  command = plan
  variables {
    allowed_ipv4_cidr = "203.0.113.0/24"
  }
  expect_failures = [var.allowed_ipv4_cidr]
}

run "rejects_private_address" {
  command = plan
  variables {
    allowed_ipv4_cidr = "192.168.1.10/32"
  }
  expect_failures = [var.allowed_ipv4_cidr]
}

run "rejects_url_as_domain" {
  command = plan
  variables {
    api_domain = "https://timeout-api.example.com"
  }
  expect_failures = [var.api_domain]
}

run "rejects_wildcard_origin" {
  command = plan
  variables {
    hosting_origin = "*"
  }
  expect_failures = [var.hosting_origin]
}

run "rewrites_are_off_by_default" {
  command = plan

  assert {
    condition     = length(google_cloudfunctions2_function.rewrites) == 0 && length(google_cloud_run_v2_service_iam_member.rewrites_public) == 0
    error_message = "The public second function must not exist by default."
  }
}

run "rewrites_enabled" {
  command = plan
  variables {
    enable_hosting_rewrites = true
    rewrites_token          = "0123456789abcdef0123456789abcdef"
  }

  assert {
    condition = (
      google_cloudfunctions2_function.rewrites[0].service_config[0].timeout_seconds == 120 &&
      google_cloudfunctions2_function.rewrites[0].service_config[0].max_instance_count == 1 &&
      google_cloudfunctions2_function.rewrites[0].service_config[0].ingress_settings == "ALLOW_ALL" &&
      nonsensitive(google_cloudfunctions2_function.rewrites[0].service_config[0].environment_variables["REQUIRED_TOKEN"]) == "0123456789abcdef0123456789abcdef"
    )
    error_message = "The second function differs from the plan, or has no token."
  }
  assert {
    condition     = google_cloudfunctions2_function.api.service_config[0].ingress_settings == "ALLOW_INTERNAL_AND_GCLB" && google_cloudfunctions2_function.api.service_config[0].timeout_seconds == 60
    error_message = "The first function must stay restricted."
  }
}

run "rewrites_need_a_token" {
  command = plan
  variables {
    enable_hosting_rewrites = true
  }
  expect_failures = [var.rewrites_token]
}
