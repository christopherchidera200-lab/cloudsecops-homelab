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

## Open items (not yet tested)

- IAM policy enforcement (assumed absent; Floci describes IAM and STS as partial)
- Behaviour with wrong or missing credentials
- FIFO queues and S3 pre-signed URLs
- Anything that needs Docker (Lambda, RDS, EC2): cannot work here because the Docker
  socket is deliberately not provided
