# Provider configuration for the LOCAL root. It talks to the Floci emulator only.
#
# Layers that keep this root away from real AWS:
#   1. Every service endpoint below is hard-coded to the emulator. There is
#      deliberately no variable that could repoint them.
#   2. The credentials are obvious dummy values.
#   3. The shared credential and config files are redirected to /dev/null.
#   4. The account guard stops the run unless the endpoint reports Floci's account.
#   5. The lab shell (scripts/lab-env.sh) exports only dummy values.
provider "aws" {
  region = "us-east-1"

  # Dummy credentials: Floci accepts any value and real AWS rejects these.
  access_key = "test"
  secret_key = "test"

  # Never read the shared credential or config files, whatever the environment says.
  shared_config_files      = ["/dev/null"]
  shared_credentials_files = ["/dev/null"]

  # Account guard. The provider asks the endpoint "who am I?" (STS) and refuses to
  # continue unless the answer is Floci's default account. The skip_requesting_account_id
  # and skip_credentials_validation settings are deliberately left off so this check runs.
  allowed_account_ids = ["000000000000"]

  skip_metadata_api_check = true
  s3_use_path_style       = true

  # s3control is easy to miss: the S3 bucket resource reads its tags through the
  # S3 Control API, which otherwise takes its address from the environment.
  # Found by guard test G3 (an environment variable repointed it).
  endpoints {
    dynamodb  = "http://localhost:4566"
    iam       = "http://localhost:4566"
    s3        = "http://localhost:4566"
    s3control = "http://localhost:4566"
    sqs       = "http://localhost:4566"
    sts       = "http://localhost:4566"
  }
}
