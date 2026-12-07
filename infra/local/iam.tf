# IAM policy documents for the two application identities.
# These are authored and reviewed here only. Floci does not enforce IAM, so they
# are never attached to anything in this root. Each one lists exactly what that
# identity needs, and no wildcard actions or resources.
#
# Decisions recorded in Phase 4 (milestone 2):
# - s3:ListBucket and sqs:GetQueueUrl are deliberately not granted. The queue URL
#   comes from configuration, and the application handles a missing object and a
#   forbidden object in the same way.
# - The worker only reads report objects, so it has no s3:PutObject.

data "aws_iam_policy_document" "api" {
  statement {
    sid    = "JobsTable"
    effect = "Allow"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:Query",
    ]
    resources = [
      aws_dynamodb_table.jobs.arn,
      "${aws_dynamodb_table.jobs.arn}/index/status-index",
    ]
  }

  statement {
    sid    = "ArtifactObjects"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
    ]
    resources = ["${aws_s3_bucket.artifacts.arn}/*"]
  }

  statement {
    sid       = "EnqueueJobs"
    effect    = "Allow"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.jobs.arn]
  }
}

data "aws_iam_policy_document" "worker" {
  statement {
    sid    = "JobsTable"
    effect = "Allow"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:UpdateItem",
    ]
    resources = [aws_dynamodb_table.jobs.arn]
  }

  statement {
    sid       = "ArtifactObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.artifacts.arn}/*"]
  }

  statement {
    sid    = "ConsumeJobs"
    effect = "Allow"
    actions = [
      "sqs:ChangeMessageVisibility",
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:ReceiveMessage",
    ]
    resources = [aws_sqs_queue.jobs.arn]
  }
}
