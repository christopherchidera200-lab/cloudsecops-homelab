# Phase 3 evidence: Terraform (local)

Status: complete. Approved by the owner on 4 December 2026, with no open exceptions from this phase.

Collected 2 to 3 December 2026. Outputs are copied from real terminal sessions and
trimmed where marked. No secrets are included. Every Terraform and AWS CLI command ran
in a lab shell against the local Floci emulator with dummy credentials, except the
isolation tests G2 and the clean-environment cycle, which ran with no AWS_ variables and
a dead proxy so that nothing could leave the machine. No real AWS call was made.

## Definition of Done checklist

- [x] Second plan shows no changes
- [x] Destroy then apply succeeds
- [x] Resources verified through the CLI
- [x] Guard test: with the emulator endpoints removed and no real credentials, the configuration fails rather than reaching AWS (see the caveat under G2)
- [x] Account guard behaviour verified and documented (works)
- [x] IAM policy documents reviewed by Claude; limits of local IAM recorded in the fidelity register (F16)

## Evidence

### Tooling and provider pin

```text
terraform is /usr/bin/terraform   (statically linked Linux ELF, x86-64)
Terraform v1.16.2 on linux_amd64
```

AWS provider releases (2 Dec 2026, trimmed): the newest stable release at least 14 days
old was chosen.

```text
6.74.0 | 2026-11-23 | age=8d  | not chosen (too new)
6.73.0 | 2026-11-11 | age=20d | CHOSEN, registry=yes, linux_amd64=True, protocols=5.0
6.72.0 | 2026-11-04 | age=27d
```

```text
- Installed hashicorp/aws v6.73.0 (signed by HashiCorp)
terraform init: 56.4 s, .terraform is 772 MB (gitignored)
provider "registry.terraform.io/hashicorp/aws": version "6.73.0", constraints "6.73.0",
one h1 hash and sixteen zh hashes (checksums, not secrets); lock file committed
fmt -check exit 0; validate: Success
```

A deprecation warning on the first validate (the index hash_key) led to reading the
provider schema: in 6.73.0 the global_secondary_index hash_key and range_key are
deprecated in favour of a nested key_schema block. The table-level hash_key is not
deprecated. main.tf uses key_schema for the index; validate then had no warnings.

### Configuration (infra/local)

- versions.tf: Terraform "~> 1.16.2", AWS provider exactly 6.73.0.
- providers.tf: dummy credentials, shared credential and config files set to /dev/null,
  account guard allowed_account_ids = ["000000000000"] with the skip flags left off,
  and all six endpoints hard-coded to http://localhost:4566 (dynamodb, iam, s3, s3control,
  sqs, sts). No variable can repoint it.
- main.tf: an aws_caller_identity probe, one S3 bucket, one DynamoDB table with a status
  index, a dead-letter queue and a work queue (visibility timeout 30 s, maxReceiveCount 3).
- iam.tf: two aws_iam_policy_document data sources (api and worker), authored only.
- outputs.tf and README.md (usage and the reset note).

### First plan: the account guard accepts Floci

```text
data.aws_caller_identity.current: Read complete after 0s [id=000000000000]
Plan: 4 to add, 0 to change, 0 to destroy.
account_id = "000000000000"    bucket_name = "labops-artifacts"    table_name = "labops-jobs"
plan_exit=2
```

The first attempt, made while Floci was stopped, failed closed:
`retrieving caller identity from STS ... dial tcp 127.0.0.1:4566: connect: connection refused`.

### Apply, second plan, CLI verification

```text
aws_s3_bucket.artifacts: Creation complete after 0s
aws_dynamodb_table.jobs: Creation complete after 6s
aws_sqs_queue.jobs_dlq: Creation complete after 25s
aws_sqs_queue.jobs: Creation complete after 25s
Apply complete! Resources: 4 added, 0 changed, 0 destroyed.
No changes. Your infrastructure matches the configuration.   (plan exit 0, after the functional checks)
```

The AWS CLI, independent of Terraform, showed:

```text
buckets: ["labops-artifacts"]
table labops-jobs: ACTIVE, PAY_PER_REQUEST, key job_id (HASH); attributes job_id and status;
  index status-index ACTIVE, key status (HASH), projection ALL
queues: labops-jobs, labops-jobs-dlq
labops-jobs: VisibilityTimeout 30, RedrivePolicy {"deadLetterTargetArn":"arn:aws:sqs:us-east-1:000000000000:labops-jobs-dlq","maxReceiveCount":3}
labops-jobs-dlq: MessageRetentionPeriod 1209600
```

Functional checks: an S3 object round trip with identical SHA-256; a conditional DynamoDB
put and a status-index query returning the item; a poison message received three times
(counts 1, 2, 3), then not returned; the main queue showed 0 visible and 0 in flight and
the dead-letter queue showed 1. All test data was removed again.

### Destroy and re-apply

```text
destroy plan: Plan: 0 to add, 0 to change, 4 to destroy.
Apply complete! Resources: 0 added, 0 changed, 4 destroyed.   real 1m31s
CLI afterwards: no buckets, no tables, no queues; terraform state list empty
fresh plan: Plan: 4 to add;  apply: 4 added, real 0m56s;  second plan: No changes (exit 0)
```

| Operation | Time in Floci |
|---|---|
| SQS queue create | 25 to 26 s each |
| SQS queue in-place update | 25 s |
| SQS queue destroy | 42 s each |
| S3 bucket create or destroy | about 1 s |
| DynamoDB table create | 6 to 7 s |

### Dead-letter queue, shown properly

```text
main queue receive 1: {"job_id":"poison2"} 1
main queue receive 2: {"job_id":"poison2"} 2
main queue receive 3: {"job_id":"poison2"} 3
main queue receive 4: None
DLQ: ApproximateNumberOfMessages 1
one receive from the DLQ: {"job_id":"poison2"} 5     (then deleted; DLQ 0 and 0)
```

### Drift exercises

- Drift 1: the work queue's visibility timeout was set to 60 by hand. The plan showed
  `~ visibility_timeout_seconds = 60 -> 30` and `Plan: 0 to add, 1 to change`; the apply
  repaired it; the next plan exited 0; the CLI read 30.
- Drift 2: the bucket was deleted by hand. The plan said it "has been deleted" outside
  Terraform and proposed `Plan: 1 to add`; the apply recreated it; the final plan exited 0.
- Plans that touch a resource also list the two policy documents as "read during apply".

### Floci reset exercise

```text
make reset; CLI: no buckets, no tables, no queues; terraform.tfstate still lists 4 resources
plan WITHOUT deleting the state: aws_dynamodb_table.jobs, aws_s3_bucket.artifacts,
  aws_sqs_queue.jobs and aws_sqs_queue.jobs_dlq "has been deleted"; Plan: 4 to add (exit 2)
apply: Creation complete (S3 1 s, DynamoDB 7 s, queues 26 s and 25 s); next plan: No changes
```

The README had said to delete the state first. That was wrong: Terraform notices the
vanished resources by itself. The README was corrected in commit 3b760c1.

### Guard tests

Positive: every plan and apply read `data.aws_caller_identity.current` and got
`[id=000000000000]`, which is on the allowed list.

G1, wrong account (a copy with allowed_account_ids = ["111111111111"]):

```text
Error: AWS account ID not allowed: 000000000000
g1_exit=1
```

G2, endpoints removed, clean environment, dead proxy (a copy outside the repository):

```text
Error: Retrieving AWS account details: validating provider credentials: retrieving caller
identity from STS: ... Post "https://sts.us-east-1.amazonaws.com/": proxyconnect tcp:
dial tcp 127.0.0.1:9: connect: connection refused
g2_exit=1
```

Caveat: the dead proxy is what stopped that request. Without it the provider would have
sent one "who am I?" request with the dummy test credentials to real AWS STS and been
rejected. No resource is touched and no real credential is involved (the credential
files are redirected to /dev/null and ~/.aws is empty), but the credential check itself
would have left the machine. The DoD wording is therefore true for every resource
operation, and true for the credential check only with the proxy in place.

G3, the environment repointing the real configuration (AWS_ENDPOINT_URL and
AWS_ENDPOINT_URL_STS set to a dead address): the plan FAILED, which showed a gap:

```text
Error: listing tags for S3 (Simple Storage) Bucket (labops-artifacts): operation error
S3 Control: ListTagsForResource ... Get "http://000000000000.127.0.0.1:9/v20180820/tags/..."
g3_exit=1
```

The bucket resource reads its tags through the S3 Control API, which was not in the
endpoints block, so its address came from the environment. In a shell without
AWS_ENDPOINT_URL that call would have gone to real AWS with dummy credentials. The fix
(commit 3b760c1) pins s3control to the emulator.

Proof of the fix: a copy of the configuration with resource names changed to isoprobe-,
run with no AWS_ variables at all and HTTPS_PROXY pointing at a dead address
(NO_PROXY=localhost,127.0.0.1):

```text
environment: CHECKPOINT_DISABLE, HOME, HTTPS_PROXY, HTTP_PROXY, NO_PROXY, PATH
plan: Plan: 4 to add (exit 2)     apply: Apply complete! Resources: 4 added
second plan: No changes (exit 0)  destroy plan: 4 to destroy
destroy: Apply complete! Resources: 0 added, 0 changed, 4 destroyed
no proxyconnect or dial tcp errors at any step
Floci afterwards: only the labops-* resources remained
```

A full create, read and destroy cycle used localhost only. Any request for a
real AWS host would have been refused by the proxy and named in an error.

### IAM policy review

Both policies use fixed ARNs, no wildcard actions and no wildcard resources except the
object path inside the one bucket.

- api: dynamodb GetItem, PutItem and Query on the table and the status index; s3 GetObject
  and PutObject on objects in labops-artifacts; sqs SendMessage on the work queue.
- worker: dynamodb GetItem and UpdateItem on the table; s3 GetObject and PutObject on the
  same objects; sqs ReceiveMessage, DeleteMessage, ChangeMessageVisibility and
  GetQueueAttributes on the work queue.

Open points for Phase 4, when the application exists: neither policy allows
s3:ListBucket, and neither allows sqs:GetQueueUrl, which the SDK calls if the app looks
up a queue by name instead of using a configured URL. They were not added blindly because
Floci cannot show whether they are needed. Floci does not check the policies at all, so
they are reviewed by reading only until Phase 12 (fidelity register F16).

### Resources

| Reading | Floci memory | PIDs |
|---|---|---|
| After the apply and functional checks | 68.44 MiB | 59 |
| After the drift exercises | 70.26 MiB | 59 |
| After the reset exercise (new container) | 56.77 MiB | 59 |

The limit is 512 MiB.

## Commits in this phase

```text
b20c294 feat: add terraform local root skeleton with pinned aws provider and lock file
68a6f17 feat: add terraform local data layer (s3, dynamodb, sqs with dlq) and iam policy documents
3b760c1 fix: pin the s3control endpoint to the emulator; correct the reset note
```

## Exceptions and residual risks

- R11: the credential check in the guard tests would leave the machine without the dead
  proxy (see G2). It carries only dummy credentials.
- R12: a new resource type may call a service that is not pinned. Repeat the
  clean-environment cycle whenever resources are added or the provider version changes.
- R13: SQS operations take 25 to 42 s each in Floci, so applies and destroys take one to
  one and a half minutes. CI timeouts must allow for it.
- R14: Hermes's written reports can lose markup characters (it dropped the # signs of a
  comment and of a Markdown heading) although the files were correct. Hashes, not the
  reports, are the authority.
- Carried over: R1 to R6 (Phase 1) and R7 to R10 (Phase 2).

## Decisions

- Provider pinned exactly to 6.73.0, the newest stable release at least 14 days old; the
  lock file is committed; Terraform is constrained to ~> 1.16.2.
- The account guard relies on the endpoint's STS answer; the skip_requesting_account_id
  and skip_credentials_validation flags stay off.
- Every service the provider uses for these resources is pinned in the endpoints block,
  including s3control.
- Names are fixed (no variables). Work queue: visibility timeout 30 s, maxReceiveCount 3.
- The IAM policy documents are authored only and never attached.
- Bucket protections (versioning, encryption, public access block) are deferred to the
  Phase 12 module; in provider 6.x they are separate resources.
- The optional VPC exercise (D6) was not done in this phase.

## Sign-off

Phase completion approved by owner: Christopher, 4 December 2026.
