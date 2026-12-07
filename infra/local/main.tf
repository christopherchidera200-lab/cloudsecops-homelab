# Local root: the lab's data layer, created in the Floci emulator only.
# Names are fixed (no variables) so a plan cannot be repointed by accident.
# The bucket name is not globally unique on purpose: this root never touches real AWS.
# The real-AWS version (Phase 12) will add a unique suffix.

locals {
  tags = {
    project = "cloudsecops-homelab"
    managed = "terraform-local"
  }
}

# Guard probe. Reading the caller identity forces the provider to ask the endpoint
# "who am I?" on every plan and apply. The account guard in providers.tf then
# refuses to continue unless the answer is Floci's account.
data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "artifacts" {
  bucket        = "labops-artifacts"
  force_destroy = true
  tags          = local.tags
}

resource "aws_dynamodb_table" "jobs" {
  name         = "labops-jobs"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "job_id"

  attribute {
    name = "job_id"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  # Time key for the status index, so status queries can return newest first.
  attribute {
    name = "created_at"
    type = "S"
  }

  global_secondary_index {
    name            = "status-index"
    projection_type = "ALL"

    key_schema {
      attribute_name = "status"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "created_at"
      key_type       = "RANGE"
    }
  }

  tags = local.tags
}

# Dead-letter queue: collects messages that keep failing.
resource "aws_sqs_queue" "jobs_dlq" {
  name                      = "labops-jobs-dlq"
  message_retention_seconds = 1209600
  tags                      = local.tags
}

# Work queue: a message received three times without being deleted moves to the DLQ.
resource "aws_sqs_queue" "jobs" {
  name                       = "labops-jobs"
  visibility_timeout_seconds = 30

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.jobs_dlq.arn
    maxReceiveCount     = 3
  })

  tags = local.tags
}
