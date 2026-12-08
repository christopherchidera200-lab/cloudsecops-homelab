# Floci fidelity register

Where Floci behaves differently from real AWS, or in an unusual way. Floci version:
2.6.0 (native image, pinned by digest in compose.yaml). Findings are from hands-on
exercises on 30 November 2026.

"Not tested" means real AWS has not been used for that behaviour. Phase 12 may fill that
column in. Do not treat an allow or deny result from Floci as proof of AWS behaviour.

| ID | Behaviour tested | Result on Floci | Result on AWS | Impact |
|----|------------------|-----------------|---------------|--------|
| F1 | sts get-caller-identity | Returns account 000000000000 and the root ARN, with the dummy test credentials | Not tested; returns the real caller | Never use it as an identity or isolation check locally |
| F2 | DynamoDB create-table status | Table and index report ACTIVE immediately | Not tested; AWS normally reports CREATING first | Wait-for-active logic is never exercised locally |
| F3 | DynamoDB delete-table status | Reports ACTIVE in the response | Not tested; AWS normally reports DELETING | Same as F2 |
| F4 | Startup and log noise | Docker is deliberately unreachable; warnings at start and an INFO retry line every 5 seconds | n/a | Monitoring must not alert on these lines |
| F5 | SQS dead-letter redrive (maxReceiveCount 2, visibility timeout 5 s) | A message that was never deleted was delivered twice, then not returned, and appeared in the DLQ; the DLQ copy showed receive count 4 | Not tested | The worker can rely on poison-message quarantine; do not assert on the exact count |
| F6 | SQS queue URL format | http://localhost:4566/000000000000/name | https://sqs.region.amazonaws.com/account/name | Build queue URLs from configuration; FLOCI_HOSTNAME is needed in Phase 5 |
| F7 | SQS receipt handle | Readable string containing region, account, queue, message id and a signature | Opaque | Never parse it |
| F8 | S3 default encryption | head-object reports AES256 without being asked | Likely the same on current S3 (not verified) | Informational |
| F9 | Image declares /app/data as a Docker volume | Every start created an unnamed volume that survived make down; one held 1.161 kB although storage mode was memory | n/a | Mitigated by a tmpfs over /app/data in compose.yaml; use docker rm -fv for ad hoc containers |
| F10 | Entrypoint privileges | Starts as root, then re-executes as uid 1001 with chroot --userspec | n/a | cap_drop ALL plus SETUID, SETGID and SYS_CHROOT; found by experiment |
| F11 | Default network exposure | The image command binds 0.0.0.0 inside the container and enables unsafe network exposure | n/a | The host-side publish on 127.0.0.1 is the only exposure control; proven in docs/evidence/phase-02.md |
| F12 | Terraform operation timing | SQS queue: create about 25 s, in-place update about 25 s, destroy about 42 s. S3 bucket about 1 s. DynamoDB table: create about 6 s, destroy under 1 s | Not tested | A full apply or destroy takes one to one and a half minutes; CI timeouts must allow it |
| F13 | SQS redrive on the Terraform-built queues (maxReceiveCount 3) | Received three times (counts 1, 2, 3); the fourth receive returned nothing and the message moved to the DLQ; one receive from the DLQ showed count 5 | Not tested | Same as F5; the move happens on the receive attempt after the limit |
| F14 | Terraform idempotency and drift | After every apply the next plan reported no changes. Hand edits and a hand deletion were detected by plan and repaired by apply | Not tested | No perpetual diffs on the table, index, queues or bucket with provider 6.73.0 |
| F15 | S3 Control tag API used by the provider's bucket resource | Floci answers it; every plan and apply of the bucket worked | Not tested | s3control must be pinned in the provider endpoints block (found by guard test G3) |
| F16 | IAM policy enforcement | Not tested. The policy documents are built locally by Terraform and never attached to anything; nothing in Floci checks them | Real AWS enforces them | Least privilege is verified by reading only until Phase 12; a missing action such as s3:ListBucket would show up only on real AWS |
| F17 | DynamoDB conditional create (attribute_not_exists) | A second PutItem with the same key and that condition is rejected with ConditionalCheckFailedException | Not tested | The application's create_record relies on it; works as expected |
| F18 | DynamoDB global secondary index with hash and range keys | Query on status-index (status HASH, created_at RANGE) with ScanIndexForward=false returns items newest-first | Not tested | The list_by_status function uses this; works as expected |
| F19 | DynamoDB index key change applied in-place | Changing the index from status HASH to status HASH, created_at RANGE was an in-place update; the apply finished and the new index was queryable immediately | Not tested | The Terraform plan for milestone 2 used an in-place change; no table recreation needed |
| F20 | SQS receive with WaitTimeSeconds=1 | Returns promptly whether messages are available or not | Not tested | The integration test uses WaitTimeSeconds=1; it returns in under a second |
| F21 | S3 GetObject preserves the exact body and SHA-256 | A body written by PutObject is returned byte-for-byte by GetObject; the SHA-256 matches | Not tested | The manual proof and integration test both verified this |

## Open items (not yet tested)

- IAM policy enforcement (assumed absent; Floci describes IAM and STS as partial)
- Behaviour with wrong or missing credentials
- FIFO queues and S3 pre-signed URLs
- Anything that needs Docker (Lambda, RDS, EC2): cannot work here because the Docker
  socket is deliberately not provided
