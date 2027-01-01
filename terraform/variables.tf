variable "project_id" {
  description = "ID of a Google Cloud project dedicated to this lab."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "project_id must be a valid Google Cloud project ID."
  }
}

variable "region" {
  description = "Region of the function and the serverless NEG."
  type        = string
  default     = "asia-northeast1"
}

variable "api_domain" {
  description = "Own FQDN for the API, with an A record to the load balancer IP. If null, a free cloud.goog name is created."
  type        = string
  default     = null

  validation {
    condition     = var.api_domain == null || can(regex("^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}$", var.api_domain))
    error_message = "api_domain must be a lowercase FQDN without a scheme or path."
  }
}

variable "allowed_ipv4_cidr" {
  description = "Public IPv4 address of the test client, as a /32."
  type        = string

  validation {
    condition = (
      can(cidrhost(var.allowed_ipv4_cidr, 0)) &&
      can(regex("^[0-9.]+/32$", var.allowed_ipv4_cidr)) &&
      !can(regex("^(0|10|127)\\.|^192\\.168\\.|^169\\.254\\.|^172\\.(1[6-9]|2[0-9]|3[01])\\.", var.allowed_ipv4_cidr))
    )
    error_message = "allowed_ipv4_cidr must be a single public IPv4 address with /32."
  }
}

variable "hosting_origin" {
  description = "Origin allowed by CORS. Defaults to https://PROJECT_ID.web.app."
  type        = string
  default     = null

  validation {
    condition     = var.hosting_origin == null || can(regex("^https://[a-z0-9.-]+$", var.hosting_origin))
    error_message = "hosting_origin must be https://HOST without a trailing slash or path."
  }
}

variable "enable_hosting_rewrites" {
  description = "Create the second function, reached through Firebase Hosting rewrites. Enable only while testing."
  type        = bool
  default     = false
}

variable "rewrites_token" {
  description = "Token that the second function requires in X-Lab-Token. It is stored in the Terraform state."
  type        = string
  default     = null
  sensitive   = true

  validation {
    condition     = !var.enable_hosting_rewrites || can(regex("^[A-Za-z0-9_-]{32,128}$", var.rewrites_token))
    error_message = "rewrites_token must be 32-128 characters of A-Z a-z 0-9 _ - when enable_hosting_rewrites is true."
  }
}
