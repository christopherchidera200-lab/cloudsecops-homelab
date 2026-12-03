output "account_id" {
  description = "Account the provider is talking to; the guard requires Floci's 000000000000."
  value       = data.aws_caller_identity.current.account_id
}

output "bucket_name" {
  value = aws_s3_bucket.artifacts.bucket
}

output "table_name" {
  value = aws_dynamodb_table.jobs.name
}

output "queue_url" {
  value = aws_sqs_queue.jobs.url
}

output "dlq_url" {
  value = aws_sqs_queue.jobs_dlq.url
}

output "api_policy_json" {
  value = data.aws_iam_policy_document.api.json
}

output "worker_policy_json" {
  value = data.aws_iam_policy_document.worker.json
}
