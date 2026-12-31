terraform {
  required_version = "~> 1.13.0"
}

variable "existing_host" {
  description = "Approved HTTPS hostname of an already provisioned deployment host."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9.-]*[a-z0-9])?[.][a-z]{2,}$", var.existing_host))
    error_message = "Specify the existing deployment hostname."
  }
}

variable "image" {
  description = "Reviewed CodeSentinel image with a verified immutable registry digest."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9./_-]+@sha256:[0-9a-f]{64}$", var.image))
    error_message = "Provide an image reference with its immutable SHA-256 digest."
  }
}

variable "evidence_id" {
  description = "Reference to the reviewed cost, authorization, and TLS evidence record."
  type        = string
  validation {
    condition     = can(regex("^[a-zA-Z0-9._-]{8,120}$", var.evidence_id))
    error_message = "An operator-provided evidence reference is required."
  }
}

resource "terraform_data" "release_inventory" {
  input = {
    host        = var.existing_host
    image       = var.image
    evidence_id = var.evidence_id
  }
}

output "release_inventory" {
  description = "Plan-only inventory for deploying to an existing host."
  value       = terraform_data.release_inventory.output
}
