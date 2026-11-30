# Lab environment. Source this file in every lab shell:
#   source scripts/lab-env.sh
# It points all AWS tooling at the local Floci emulator with dummy credentials
# and sends the real AWS credential and config files to /dev/null.
# It makes no AWS call. Do not execute it; source it.

(return 0 2>/dev/null) || { echo "Source this file: source scripts/lab-env.sh" >&2; exit 1; }

export AWS_ENDPOINT_URL="http://localhost:4566"
export AWS_DEFAULT_REGION="us-east-1"
export AWS_REGION="us-east-1"
export AWS_ACCESS_KEY_ID="test"
export AWS_SECRET_ACCESS_KEY="test"
unset AWS_SESSION_TOKEN AWS_PROFILE AWS_DEFAULT_PROFILE
export AWS_SHARED_CREDENTIALS_FILE=/dev/null
export AWS_CONFIG_FILE=/dev/null
export AWS_EC2_METADATA_DISABLED=true
export AWS_PAGER=""
export LAB_ENV=1
