# Phase 2 evidence: Floci

Status: complete. Approved by the owner on 2 December 2026, with no open exceptions from this phase.

Collected 30 November to 1 December 2026. Outputs are copied from real terminal
sessions and trimmed where marked; times are as each tool printed them (WAT or UTC).
No secrets are included. Every AWS command ran in a lab shell against the local
emulator with dummy credentials. No real AWS call was made.

## Definition of Done checklist

- [x] Floci pinned to an explicit version and reachable on 127.0.0.1 only
- [x] command -v aws and aws --version show the Linux build, not the shim or the Windows executable (closes exception E1)
- [x] Port binding proven loopback-only
- [x] All exercises completed: S3, DynamoDB (conditional writes, GSI), SQS (visibility timeout, DLQ redrive)
- [x] At least three fidelity-register entries, including DLQ redrive behaviour (11 entries, docs/floci-fidelity.md)
- [x] Reset procedure documented and tested
- [x] Idle and active memory recorded

## Evidence

### Linux AWS CLI (closes exception E1)

The download was verified against the AWS CLI team key before installing.

```text
gpg: key A6310ACC4672475C: public key "AWS CLI Team <aws-cli@amazon.com>" imported
pub   rsa4096 2019-09-18 [SC] [expires: 2027-07-01]
      FB5D B77F D5C1 18B8 0511  ADA8 A631 0ACC 4672 475C
gpg: Good signature from "AWS CLI Team <aws-cli@amazon.com>" [unknown]
gpg: WARNING: This key is not certified with a trusted signature!
gpg_exit=0
cee18910517b04198a454cc23c52c17181974f90f22a04b02b7d01d7935227ec  awscli-exe-linux-x86_64.zip
-rw-r--r-- 1 chris chris 76665460 Nov 30 15:37 awscli-exe-linux-x86_64.zip

/home/chris/.local/bin/aws
aws-cli/2.42.7 Python/3.14.10 Linux/6.6.114.1-microsoft-standard-WSL2 exe/x86_64.ubuntu.26
/home/chris/.local/bin/aws -> /home/chris/.local/aws-cli/v2/current/bin/aws

AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_CONFIG_FILE=/dev/null aws configure list:
profile    : <not set>
access_key : <not set>
secret_key : <not set>
region     : <not set>
```

The old shim was renamed, not deleted: ~/.local/bin/aws.windows-shim.disabled.

### ~/.aws replaced by an empty directory

The link to the Windows credential folder was moved aside and an empty local
directory put in its place. The Windows folder was not touched.

```text
before: lrwxrwxrwx ... /home/chris/.aws -> /mnt/c/Users/ADMIN/.aws
after:  drwx------ ... /home/chris/.aws
        lrwxrwxrwx ... /home/chris/.aws.windows-link -> /mnt/c/Users/ADMIN/.aws
Windows folder (names, sizes, dates only):
-rwxrwxrwx 1 chris chris  46 Sep 12 14:36 config
-rwxrwxrwx 1 chris chris 119 Sep 12 14:36 credentials
plain aws configure list, no redirects, empty ~/.aws: every field <not set>
```

### Floci image pin

Docker Hub tag list (30 Nov 2026, trimmed):

```text
2.6.0          | 2026-11-30 | 88 MB  | amd64,arm64 | sha256:8e4febf54c41f18b68d7970e81143fea68ed5f50c54688fae0f23a122587a7b5
2.6.0-compat   | 2026-11-30 | 186 MB | amd64,arm64 | sha256:fe5679d0dbc263b0084954366a59a05dbb59757b0b36f89c936d9e72f3cd2f9e
2.6.0-baseline | 2026-11-30 | 84 MB  | arm64       | sha256:d21e2027b680f558afb19d83d2bda5a527a19b90abed1138dd5fdb23af26fc70
```

- Chosen: floci/floci:2.6.0 by digest (plain native image).
- Not chosen: -compat (adds AWS CLI and boto3 for init scripts the lab does not use),
  -baseline (arm64 only), latest and nightly (they move).

```text
size=87567747 user="" digest=floci/floci@sha256:8e4febf54c41f18b68d7970e81143fea68ed5f50c54688fae0f23a122587a7b5
pull time 34.3 s
```

### First start failed under cap_drop ALL

```text
floci  | chroot: cannot change root directory to '/': Operation not permitted
state=exited exit=125 restarts=0
```

The image entrypoint starts as root and re-executes as uid 1001 with
chroot --userspec. Experiments on a throwaway container (127.0.0.1:14566, same limits):

| Capabilities | Result |
|---|---|
| ALL dropped, only SYS_CHROOT added | exited 125: "chroot: failed to set supplemental groups: Operation not permitted" |
| ALL dropped, add SYS_CHROOT, SETUID, SETGID | running, HTTP 200, started in 1.5 s, process uid 1001 |
| Docker default capability set (control) | running, HTTP 200 |

compose.yaml uses the smallest working set (SETGID, SETUID, SYS_CHROOT).

### Hardening as applied

```text
state=running exit=0 restarts=0
readonly=true capdrop=[ALL] capadd=[CAP_SETGID CAP_SETUID CAP_SYS_CHROOT] secopt=[no-new-privileges:true]
memory=536870912 memswap=536870912 nanocpus=1000000000 pids=200
privileged=false portbindings={"4566/tcp":[{"HostIp":"127.0.0.1","HostPort":"4566"}]}
USER 1001  COMMAND application
after the tmpfs fix: mounts=0 [] tmpfs={"/app/data":"","/tmp":""}
status: Up (healthy)
```

Not verified: the effective capabilities of the running process (the image has no
grep). Only the configuration is recorded.

### Port binding proof

Floci was running and answering when these were taken.

```text
docker port floci:  4566/tcp -> 127.0.0.1:4566
ss in WSL:          LISTEN 0 4096 127.0.0.1:4566 0.0.0.0:*
Windows listener:   LocalAddress 127.0.0.1  LocalPort 4566  State Listen
loopback:           http_code=200
WSL address 172.27.57.199:  curl: (7) Failed to connect ... Could not connect to server  (exit 7)
Windows LAN address 192.168.37.1:  RemotePort 4566  TcpTestSucceeded : False
```

The refusals could also be caused by the Windows firewall, so the listener addresses are
the primary evidence. The real off-host scan is scenario S1 in Phase 10. The same
checks were repeated on the new container after make reset: docker port and ss showed
only 127.0.0.1:4566 and the WSL-address call failed (exit 7).

### Isolation check and first calls

```text
OK    lab environment loaded (LAB_ENV=1)
OK    AWS_ENDPOINT_URL targets loopback
OK    dummy credentials in use
OK    AWS credential and config files redirected to /dev/null
OK    no profile or session token set
OK    aws resolves to a Linux install under ~/.local
OK    aws --version reports a Linux build
aws s3 ls                       -> empty, exit 0
aws sts get-caller-identity     -> Account 000000000000, Arn arn:aws:iam::000000000000:root
```

Tamper tests for the check itself (Task 2.2): a normal shell exits 1; a lab shell exits 0;
a non-loopback endpoint exits 1; AWS_PROFILE set exits 1; executing lab-env.sh instead of
sourcing it is refused.

### Exercises

Full commands: docs/floci-exercises.md.

- S3: upload and download hashes identical; ETag equals the MD5; missing key fails with
  NoSuchKey; deleting a non-empty bucket fails with BucketNotEmpty; cleanup leaves an
  empty list.
- DynamoDB: conditional create works and the duplicate fails with
  ConditionalCheckFailedException; the status-index query returns j1 and j2 only; the
  optimistic-locking update succeeds once and then fails; final item status running,
  version 2; scan count 3.
- SQS: visibility timeout 5 s. The message was received (count 1), hidden on an immediate
  receive, and returned after 6 s (count 2). Later receives on the main queue returned
  None; the main queue then showed 0 visible and 0 in flight, and the DLQ showed 1
  visible. The DLQ receive returned the message with ApproximateReceiveCount 4.

### Fidelity register

docs/floci-fidelity.md has 11 entries (F1 to F11) and an open-items list. "On AWS" is
"not tested" until Phase 12.

### Reset test

```text
before: id=3066ce1fcfaf started=2026-11-30T23:12:51Z   (bucket reset-test-bucket existed)
after:  id=95439103f35f started=2026-11-30T23:18:02Z state=running restarts=0
reset_seconds_to_first_answer=6.1 (includes the teardown)
aws s3 ls after reset: empty, s3_exit=0
volumes before and after: 28 and 28
```

### Resources

Floci limit is 512 MiB.

| Reading | Floci memory | PIDs | WSL used |
|---|---|---|---|
| Idle, first start, 20 s after the first calls | 34.46 MiB | 61 | 1.5 Gi (1.5 Gi before the start) |
| After the S3 and DynamoDB exercises | 68.59 MiB | 59 | 1.5 Gi |
| After the SQS exercises | 69.18 MiB | 59 | 1.5 Gi |
| Idle after the tmpfs fix | 27.08 MiB | 60 | not captured |
| After make reset | 27.14 MiB | 60 | not captured |

WSL used memory was 887 MiB at the Phase 1 idle baseline and 1.5 Gi with Floci
running. The difference is not explained by Floci's own 27 to 69 MiB and was not
diagnosed.

### Volume incident and cleanup

The image declares /app/data as a Docker volume, so every start created an unnamed
volume that make down left behind. Six were created on 30 November by our commands
(a failed compose start, a docker create for an export, three capability experiments and
the first working start). They were confirmed unused (0 containers), and all were
removed by name: the total went from 34 to 28, the count that existed before this
phase. One of the six held 1.161 kB although storage mode was memory; the others were
0 B. The cleanup went ahead although that check was meant to require all 0 B; the
volume was ours, so nothing else was affected. A tmpfs over /app/data now prevents the
problem: 34 volumes before and after a restart, then 28 and 28 after a reset. Ad hoc
containers must be removed with docker rm -fv.

## Commits in this phase

```text
e3cbb37 feat: add lab environment and isolation check; record linux aws cli
f4df56e feat: add Floci compose (digest-pinned, loopback only) and Makefile
e5b4a6d fix: add the three capabilities Floci's entrypoint needs
6cc3dab fix: mount tmpfs over /app/data to stop anonymous volumes
2f7bf48 docs: add Floci fidelity register and manual exercise sheet
```

## Exceptions and residual risks

- E1 (from Phase 1): CLOSED. aws now resolves to a verified Linux build, and the
  ~/.aws link to the Windows credentials is replaced by an empty directory.
- R7: Floci has no authentication, and its image command binds 0.0.0.0 with unsafe
  network exposure enabled. The host-side publish on 127.0.0.1 is the only control.
  The off-host scan is scenario S1 in Phase 10.
- R8: the Windows LAN test could also be blocked by the firewall; the listener
  addresses are the primary evidence.
- R9: Floci 2.6.0 was published on the day it was pinned. The digest pin stops silent
  change; moving the pin is a deliberate edit with a smoke test.
- R10: the capabilities of the running process were not verified, only the configuration.
- Carried over from Phase 1: R1 (Hermes file reads are not restricted), R2 (gh token
  scopes), R3 (Windows AWS keys unverified), R4 (C: is 91% full), R5 (limited Windows
  memory headroom), R6 (Hermes drops final newlines).

## Decisions

- The lab environment is a sourced script (scripts/lab-env.sh) with an isolation check,
  not a gitignored env file as the v3 text described.
- The ~/.aws link was replaced by an empty local directory (owner chose option A).
- Floci storage mode is memory; no Docker socket; console disabled; no data volume.
- FLOCI_HOSTNAME is not set in Phase 2; it is added in Phase 5, when other containers
  need queue URLs.
- The image is pinned by digest; no latest or nightly tags.

## Sign-off

Phase completion approved by owner: Christopher, 2 December 2026.
