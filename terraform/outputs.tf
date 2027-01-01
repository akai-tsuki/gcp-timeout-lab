output "load_balancer_ip" {
  description = "Load balancer IP. Needed for the A record only when api_domain is set."
  value       = google_compute_global_address.api.address
}

output "api_url" {
  description = "API URL for the web page and scripts/test_timeout.py."
  value       = "https://${local.api_domain}/timeout-test"
}

output "hosting_origin" {
  description = "Origin allowed by CORS."
  value       = local.hosting_origin
}

output "function_uri" {
  description = "Direct function URI, used only for TC11 (must be unreachable)."
  value       = google_cloudfunctions2_function.api.service_config[0].uri
}

output "certificate_name" {
  description = "Managed certificate; wait until it is ACTIVE."
  value       = google_compute_managed_ssl_certificate.api.name
}

output "rewrites_function_uri" {
  description = "Direct URI of the second function, used for R04."
  value       = one(google_cloudfunctions2_function.rewrites[*].service_config[0].uri)
}
