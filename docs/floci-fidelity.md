# Floci fidelity register

Where Floci behaves differently from real AWS, or in an unusual way. Floci version:
2.6.0 (native image, pinned by digest in compose.yaml). F1 to F11 are from hands-on
exercises on 30 November 2026, F12 to F16 were added in Phase 3 (2 to 3 December) and F17
to F25 in Phase 4 (7 to 11 December).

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
| F17 | DynamoDB conditional create: PutItem with attribute_not_exists(job_id) on an id that already exists | Refused with ConditionalCheckFailedException, and the first record was kept unchanged (integration test, 7 and 8 December) | Not tested | Duplicate-write protection can be tested locally |
| F18 | DynamoDB index query on a status index with a created_at range key, ScanIndexForward false | Two records created a millisecond apart came back newest first, and a Limit of 2 returned both (integration test, 7 and 8 December) | Not tested | Newest-first listing can be tested locally |
| F19 | Changing a global secondary index key schema in place through Terraform | The plan removed and re-added the index inside one in-place table update; the apply finished in 0 s, the table and index were ACTIVE, the second plan showed no changes and an index query worked (Terraform apply, 7 to 8 December) | Not tested; AWS rebuilds the index and reports it as CREATING while it backfills | An index change looks instant locally; do not use it to estimate real timing |
| F20 | DynamoDB conditional PutItem with attribute_exists(job_id) AND #s = :pending, using ExpressionAttributeNames and ExpressionAttributeValues | Accepted and applied while the record was PENDING: it was rewritten as FAILED with its error code, and the record then appeared under the FAILED status (integration test, 8 December). Floci refusing the write when the condition is false was not observed | Not tested | The refusal case is covered only by stubbed unit tests that check the exact request; add a live test if the worker depends on it |
| F21 | SQS send to a queue that does not exist | The send failed and the application treated it as a failed enqueue (integration test, 8 December). The error code was not recorded | Not tested | A missing queue is detectable locally; record the code if a later test needs it |
| F22 | S3 GetObject on a report object that was deleted | The read failed with a code the worker maps to "report unavailable" (NoSuchKey or AccessDenied) and the record ended FAILED with REPORT_UNAVAILABLE (integration test, 11 December). The exact code was not recorded | Not tested; real S3 without s3:ListBucket answers AccessDenied for a missing key | The worker treats both codes alike, so it does not depend on which one Floci uses |
| F23 | SQS poison message: receive, then ChangeMessageVisibility to 1 s, repeated | The message came back after about a second each time and reached the dead-letter queue; the whole test took 4.06 s (integration test, 11 December). The number of receives was not recorded | Not tested | The dead-letter path can be tested in seconds; the redrive policy (three receives) still decides when the move happens |
| F24 | DynamoDB conditional UpdateItem: SET #s and #u plus #m or #e, condition #s = :pending, with ExpressionAttributeNames and ExpressionAttributeValues | Accepted and applied on a PENDING record: it became PROCESSED with a summary, or FAILED with an error code (integration tests and manual proof, 11 December). Floci refusing the update when the record is not PENDING was not observed, because the duplicate-delivery test is stopped by the worker's own status check before any update | Not tested | Same open question as F20; the refusal is covered only by stubbed unit tests |
| F25 | SQS long polling: ReceiveMessage with WaitTimeSeconds 20 on an empty queue | The call waited for the whole wait time: the worker stopped about 20 s after SIGTERM, when its current poll ended (manual proof, 11 December) | Not tested | Shutdown can take up to the wait time; the termination grace period in Phase 6 must be longer |

## Open items (not yet tested)

- IAM policy enforcement (assumed absent; Floci describes IAM and STS as partial)
- Behaviour with wrong or missing credentials
- FIFO queues and S3 pre-signed URLs
- Whether Floci refuses a conditional write when its condition is false (see F20 and F24)
- Anything that needs Docker (Lambda, RDS, EC2): cannot work here because the Docker
  socket is deliberately not provided
