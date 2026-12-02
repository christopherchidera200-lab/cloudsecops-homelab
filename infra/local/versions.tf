# Terraform and provider versions for the local (Floci) root.
# The AWS provider is pinned to an exact version: 6.73.0 was the newest stable release
# at least 14 days old when it was chosen (published 2026-11-11). The lock file
# (.terraform.lock.hcl) is committed so every machine installs identical bytes.
terraform {
  required_version = "~> 1.16.2"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.73.0"
    }
  }
}
