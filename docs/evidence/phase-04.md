# Phase 4 evidence: Python application

Status: in progress. Milestones 1 to 4 (configuration and startup guard, data layer,
authenticated API, worker) are complete and pushed. Milestones 5 and 6 have not started.
This file grows as milestones close. It records no sign-off until the owner approves the
whole phase.

Collected 5 to 11 December 2026. Outputs are copied from real terminal sessions and
trimmed where marked. No secrets are included: every API key used in a manual proof or an
integration run was generated in the shell for that run and never written to a file. Every
command that talked to Floci ran in the lab shell with dummy credentials. No real AWS call
was made.

## Definition of Done checklist

- [x] Submit, process, and retrieve works end to end (milestones 3 and 4: manual proof with the real API and worker processes)
- [x] A malformed report ends in FAILED; a poison message ends in the DLQ after three receives (milestone 4: integration tests and manual proof; the exact receive count is not asserted, see F5 and F13)
- [x] Startup guard rejects a non-emulator endpoint (milestone 1: unit tests and manual proof B5)
- [ ] Unit and integration tests pass; Ruff clean (milestone 4: 400 unit tests and 14 integration tests pass against Floci, Ruff is clean; the final run is milestone 6)
- [ ] No secrets or report bodies appear in logs (milestones 1 to 4: neither the key nor the report text appeared in the API log or the worker's log, which is empty; structured logging comes in milestone 5)
- [ ] Metrics endpoint exposes the documented series
- [ ] Claude security review of authentication and input handling completed (configuration, guard, authentication, input handling and the worker's message handling reviewed in milestones 1 to 4; the final review comes after milestone 5)

## Milestones

- [x] M1 configuration, startup guard and health endpoints (commit 910bda6)
- [x] M2 data layer, Floci readiness check and the status index fix (commits 4c34b77 and fe8cb95)
- [x] M3 authenticated API: submit, read back, list, enqueue (commit 53992f7)
- [x] M4 worker, settings split and detailed report validation (commits ceb7e77 and 14ee5c4)
- [ ] M5 metrics and logging
- [ ] M6 integration tests and final lint

## Evidence

### Milestone 1: configuration, startup guard and health endpoints

Layout: the pinned requirements files were moved under app/ as architecture v3 section 7
shows. The move was two renames at 100%, with the file hashes unchanged.

```text
d74ba75 refactor: move pinned requirements under app/ (architecture v3 section 7)
910bda6 feat: add labops configuration, emulator endpoint guard and health endpoints (phase 4, milestone 1)
3cc9a20..910bda6  main -> main
```

Pinned versions the code runs against (from the requirements files; Python 3.14.4):
fastapi 0.165.0, starlette 1.10.0, pydantic 2.14.4, uvicorn 0.54.0, httpx 0.28.1,
pytest 9.2.0, ruff 0.17.6. No dependency was added in any milestone so far.

Files committed in 910bda6 (7 files, 545 lines) and their SHA-256 values:

```text
a6a9cd32e38d328bdf83049be2982074e5a1d2c38d12185bb0bdeeb0022613ca  app/pyproject.toml
91447944015cec709e8aa7655f7e9d64e1e4508e7023a57fe3746911c0fc6fed  app/src/labops/__init__.py
0a62077fb2a34720308f2075c6ed4d51e6110f2de75a7716ee744082f694fc4d  app/src/labops/config.py
a2383436fc6cb139a495e14a32be56726292a5b77d1c2bef3b2480a8d7ba81c2  app/src/labops/main.py
22fd8e88e3d1c619c175d70b2b138d39df735c06de8cf586f0c4c6e5bc9a27bf  app/tests/conftest.py
1621b308e8e3cf8f7ab041e1d860ad135ff789108f6319e8b26c9eb95ec1bdb5  app/tests/unit/test_config.py
8cb427990f5556224ba31960e1b0b815eff791423cc1308b083035ab8060f675  app/tests/unit/test_health.py
```

Quality gate on the final files (trimmed):

```text
ruff format --check: 6 files already formatted
ruff check: All checks passed!
pytest: 90 passed, 1 warning in 1.27s
pytest_exit=0
warning: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is
deprecated; install `httpx2` instead.
```

Manual proof (the API ran on 127.0.0.1:18000 with a shell-generated key; trimmed):

```text
-- B2. listening socket
LISTEN  0  2048  127.0.0.1:18000  0.0.0.0:*

-- B3. endpoints
GET /healthz -> HTTP/1.1 200 OK   {"status":"ok"}
GET /readyz  -> HTTP/1.1 200 OK   {"status":"ready"}
/docs -> 404   /redoc -> 404   /openapi.json -> 404   /unknown -> 404
POST /healthz -> 405

-- B4. server log
INFO:     Started server process [27430]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:18000 (Press CTRL+C to quit)
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     Application shutdown complete.
INFO:     Finished server process [27430]
key occurrences in log: 0

-- B5. refuses a non-emulator endpoint (LABOPS_AWS_ENDPOINT_URL=https://s3.amazonaws.com)
exit=1
labops.config.ConfigError: LABOPS_AWS_ENDPOINT_URL: Value error, scheme must be http
endpoint or key echoed: 0

-- B6. refuses missing configuration (all six variables unset)
exit=1
labops.config.ConfigError: LABOPS_API_KEY: missing or empty; LABOPS_AWS_ENDPOINT_URL:
missing or empty; LABOPS_AWS_REGION: missing or empty; LABOPS_DYNAMODB_TABLE: missing or
empty; LABOPS_S3_BUCKET: missing or empty; LABOPS_SQS_QUEUE_URL: missing or empty
no leftover process
```

Real queue URL format (terraform output from local state, no AWS call). It matches the
strict pattern the application enforces:

```text
http://localhost:4566/000000000000/labops-jobs
```

Findings from reviewing Hermes' drafts before anything was executed:

- The first draft used field aliases but built the model with field names, so a valid
  configuration would have been rejected.
- A test fixture read the real environment, and a test used a private pytest attribute.
- The endpoint check parsed the URL but stored the raw text. Python's URL parser drops
  tabs, newlines and leading spaces, so the checked value and the stored value could
  differ. Fixed by rejecting whitespace and control characters before parsing, requiring
  the canonical form, and storing the canonical value.
- Validation was split across two places, and Pydantic's own error text can include the
  rejected value. Fixed by keeping every rule on the model and building error messages
  from variable names and fixed reasons only.
- The queue URL accepted any http or https host. It now uses the same host and port rules
  as the endpoint, a strict path pattern, and an exact canonical match.
- An empty user-info part (http://:@127.0.0.1:4566) slipped past the username check. Any
  at-sign in the host part is now refused.
- The tests for the API key rules had been dropped. They were restored, with length
  boundaries at 32 and 256.

Process notes:

- Hermes reported that files ended with a newline and that content was copied exactly. The
  command output showed otherwise on more than one occasion: files had no trailing
  newline, and a later write restored an older main.py. Claims are accepted only with
  pasted output. Python files get their newline from the formatter, pyproject.toml got
  one byte appended by command, and task packets now carry the full text of every file
  with an expected SHA-256 that is checked before anything else runs.

### Milestone 2: data layer, readiness check and the status index

Terraform first. The status index had only a hash key, but architecture v3 asks for a
status-plus-time index, so created_at was added as its range key. The worker policy lost
s3:PutObject because the worker only reads report objects. The two actions Amendment 4
left open were settled: s3:ListBucket and sqs:GetQueueUrl are deliberately not granted.
The plan was saved, reviewed, and applied exactly as saved.

```text
terraform plan (saved, reviewed before applying), trimmed:
  # aws_dynamodb_table.jobs will be updated in-place
  + attribute { name = "created_at", type = "S" }
  - global_secondary_index { status HASH }
  + global_secondary_index { status HASH, created_at RANGE }
Plan: 0 to add, 1 to change, 0 to destroy.
(both policy documents are re-read during apply because they depend on the table)

terraform apply of the saved plan:
Apply complete! Resources: 0 added, 1 changed, 0 destroyed.

second plan (-detailed-exitcode):
No changes. Your infrastructure matches the configuration.
plan_exit=0

live table and index (read back through the CLI), trimmed:
table ACTIVE; attributes job_id, created_at, status; table key job_id HASH
status-index ACTIVE: status HASH, created_at RANGE
index query on the empty table: Count 0, ScannedCount 0
worker policy as rendered: s3:GetObject only on the artifact objects
```

Terraform files (commit 4c34b77):

```text
d1919231ee0386effe0556563480d7c8ad0e101cc35d94df2c146ac571532fd2  infra/local/main.tf
df9f862fb7aa7791f73728dfde96c08412c9413161b20388ef7c1be134d3c641  infra/local/iam.tf
```

Application files (commit fe8cb95: 6 files, 676 insertions, 7 deletions):

```text
4594464226ec5f76e89982037708bfa9515c1c8e4484a768ce41af93edb35ca8  app/src/labops/storage.py
074b31ca9a16c2044c4c923064d9a8dd31c3285ff94a3bec048e4671851299cb  app/src/labops/main.py
a502421e730df4d779b89bb1a55e73a164058d3a156ad28983fc6061707b4925  app/tests/conftest.py
b4edd185295d6a5b2a9c569f7adf3f86ad66d5f0c306967da49689f74750cd96  app/tests/unit/test_storage.py
548414fe78961d37032ee45ca75b7bce9faedbbcea9e2eecc9cd61d2ee9fcfb9  app/tests/unit/test_health.py
c614429cf0ea1a77a8b3e68c99a4d36794657ee31b0b9b5615b44c6bb4bba456  app/tests/integration/test_storage_floci.py
```

Quality gate (trimmed):

```text
ruff check: All checks passed!
plain run: 136 passed, 5 skipped, 1 warning   (skip reason: no LABOPS_* variables are set)
lab shell, integration tests only: 5 passed, 136 deselected
```

Readiness proof against live Floci (trimmed):

```text
-- normal configuration
healthz -> {"status":"ok"} [200]
readyz  -> {"status":"ready"} [200]
-- table that does not exist
healthz -> {"status":"ok"} [200]
readyz  -> {"status":"unavailable"} [503]
key occurrences in log: 0   traceback or error lines in log: 0
```

Nothing was left behind by the tests or the proofs: the DynamoDB scan counted 0 items and
the raw S3 listing had no Contents. The CLI prints no KeyCount for that reply; this is
the CLI's behaviour, not a Floci finding.

What the runs showed about Floci is recorded in docs/floci-fidelity.md as F17 (conditional
create refuses a duplicate), F18 (a status index with a range key returns newest first)
and F19 (changing an index key in place is applied instantly).

Process notes:

- The first plain test run ended with 136 passed and 5 errors. The terminal already had
  LAB_ENV=1 exported, so the integration fixture did not skip and then failed on missing
  LABOPS_* variables. Fixed: the fixture skips when no LABOPS_* variable is set at all, and
  a partly set or invalid configuration still errors instead of hiding.
- The same block printed block_exit=0 although pytest had failed, because pytest was piped
  into tail. Blocks that pipe now run with pipefail, and the pytest summary line is read
  directly.

### Milestone 3: authenticated API

Commit 53992f7 (7 files, 945 insertions, 2 deletions), SHA-256 values:

```text
f18a13f17a4be0090f158208d8fa8c61b35dd1c189da642881b2b1433c5a7840  app/src/labops/storage.py
92393b24c7593b7cfd10df9ea3f6d7280086ba537a1329b6b28b4c22463ecb50  app/src/labops/auth.py
51e247f0c5d8881b6542fa53b4ea93a587ade46768d0cbfeaa4a14d8b7dde345  app/src/labops/reports.py
059b362e0e2f67212e188d9a756d014ffed0649d127c84dc6d0fd46d583d8ce8  app/src/labops/main.py
ab56304697a58c7b67f8c7c5cf9cb2a0df32930d878cd553ee07f42a79836ead  app/tests/unit/test_storage_queue.py
e5142cc3c9cc46bfb8318cc0ea5ea0743cac1160419726e8161c04311e99b184  app/tests/unit/test_api.py
196376422ef65d395b33c52c279bfc293a580a4aea935c0317731ffb330a8275  app/tests/integration/test_api_floci.py
```

Quality gate (trimmed):

```text
ruff format --check: 14 files already formatted
ruff check: All checks passed!
plain run: 243 passed, 8 skipped, 1 warning in 5.91s   (skips: no LABOPS_* variables are set)
lab shell, integration tests only: 8 passed, 243 deselected in 1.85s
```

Manual end-to-end proof against live Floci (the API ran on 127.0.0.1:18000 with a
shell-generated key; trimmed):

```text
-- C1. submit
HTTP/1.1 202 Accepted
location: /v1/reports/4b448dd10ab444a6a37adf2b90fb52e8
{"id":"4b448dd10ab444a6a37adf2b90fb52e8","status":"PENDING"}

-- C2. read it back (no s3_key in the answer)
{"id":"4b448dd10ab444a6a37adf2b90fb52e8","status":"PENDING","created_at":"2026-12-08T11:58:38.834Z","updated_at":"2026-12-08T11:58:38.834Z","size_bytes":40,"sha256":"a3740e05f376cd38d747458cbdb4d51e17f56069944a65b710ed661e48f62e50"}

-- C3. list PENDING
{"reports":[{"id":"4b448dd10ab444a6a37adf2b90fb52e8","status":"PENDING","created_at":"2026-12-08T11:58:38.834Z","size_bytes":40}]}

-- C4. refusals
no key              -> 401
wrong key, list     -> 401
wrong content type  -> 415
not JSON            -> 400
missing findings    -> 400
300000-byte body    -> 413
malformed id        -> 404
unknown valid id    -> 404
bad status          -> 422

-- C5. server log
key occurrences: 0
report text occurrences: 0
traceback or error lines: 0

-- C6. cleanup and queue check
messages for this report: 1
record after cleanup: None
no leftover process

-- D. nothing left behind
DynamoDB scan Count: 0
queue: ApproximateNumberOfMessages "0", ApproximateNumberOfMessagesNotVisible "0"
S3 raw listing: no Contents
```

The integration tests also exercised the failure path against live Floci: with the queue
URL pointed at a queue that does not exist, the API answered 503 with the fixed body
queue unavailable, and the record was rewritten as FAILED with error code ENQUEUE_FAILED,
its sha256 intact, while the report object stayed in S3 (the documented write-order gap).
See F20 and F21 in docs/floci-fidelity.md.

Authoring notes:

- Before the packet was sent, Claude built the code in a separate scratch environment and
  broke it on purpose in five ways (a plain equality check instead of compare_digest, the
  size limits removed, the failed-enqueue marking removed, the internal S3 key added to the
  public view, the conditional expression dropped from the create). The unit tests caught
  every break. This was Claude's own check in an environment that is not the project's, so
  it is not part of the evidence above.
- Ruff's formatter, set to the Python 3.14 target, writes except ValueError, RecursionError:
  without parentheses (PEP 758). That is valid on Python 3.14 only, which is the version
  this project pins.

### Milestone 4: the worker

Milestone 4 was committed in two parts. Part 1 (commit ceb7e77: 8 files, 963 insertions,
27 deletions) split the settings into a shared base, the API's settings and the worker's
settings (the worker never receives the API key), and added the detailed report rules, the
worker's storage calls and the API's summary object. Part 2 (commit 14ee5c4: 3 files, 721
insertions) added the worker itself.

Part 1 files, SHA-256 values:

```text
8904e3eab3def02943a4dd0b0d489071fcaf1a4b30265399d8e1b36a1d6de6f8  app/src/labops/config.py
78219085263594917a82ac8b58841b12b052936621a4c87d59d333ca6bce5c8d  app/src/labops/reports.py
631c87807faa24ca200b77386aa39e5f0bbbf64a405e644b0856800c72ad239e  app/src/labops/findings.py
e50a509d2de4a63bb6e5357c05cd12bff476083650b803b34933edd13b92a315  app/src/labops/worker_storage.py
ea55adc46a6a6fe4130f1406b2de30a1e013ffec3edde3998979be575398613b  app/tests/unit/test_config_worker.py
12c63f66f81be6d2c6f744daac15a75ee10d00fd0b56943c6873f03ac6a7b99b  app/tests/unit/test_findings.py
d381ef4427d2bbfc88ab3889c9fcc324d44e965607ac3c73d79ea7a4d46f14d1  app/tests/unit/test_worker_storage.py
e8953dab22d9c73a78eee7e6828ca922f7973411042d9e176405515857185bf9  app/tests/unit/test_api_summary.py
```

Part 2 files, SHA-256 values:

```text
5ccf97d8ebaa30de4b9eb464240b2952e182bb87f360cd3d739ece68353d511d  app/src/labops/worker.py
574eec1cff370c9ecef522a5bcbf755778a252ba08a89f109adca6181b8fa42b  app/tests/unit/test_worker.py
5342a02633bd1616d77203511beeb96dbdcf1a23a974d6e4f9bd34465edce92f  app/tests/integration/test_worker_floci.py
```

Quality gates (trimmed):

```text
part 1: ruff check: All checks passed!
part 1: plain run: 353 passed, 8 skipped, 1 warning in 6.29s
part 1: lab shell, integration tests only: 8 passed, 353 deselected in 1.07s
part 2: ruff format --check: 23 files already formatted
part 2: ruff check: All checks passed!
part 2: plain run: 400 passed, 14 skipped, 1 warning in 4.55s
part 2: lab shell, integration tests only: 14 passed, 400 deselected in 14.25s
slowest integration tests: poison message to the dead-letter queue 4.06 s,
good report processed 2.19 s, redelivered message 2.09 s
```

The six worker integration tests ran against live Floci: a good report is processed and its
summary is returned as an object; a malformed report ends FAILED with INVALID_FINDINGS and
has no summary; a redelivered message changes nothing (the record view is identical before
and after); a report object replaced in S3 fails with CHECKSUM_MISMATCH; a deleted report
object fails with REPORT_UNAVAILABLE; and a poison message ends in the dead-letter queue.

Manual proof with the real worker and API as separate processes (the worker was started
without the API key; shell-generated key for the API; trimmed):

```text
-- P1. start the worker without the API key, and the API with it
API key variable in the worker process: 0 (want 0)
API key variable in the API process:    1 (want 1)

-- P2. a good report goes in and comes out PROCESSED
status: PROCESSED
{"id":"461afb4c334640a6928383f0cb3fc307","status":"PROCESSED","created_at":"2026-12-11T07:00:46.368Z","updated_at":"2026-12-11T07:00:46.450Z","size_bytes":140,"sha256":"75f9cd90e4999deccb7e55c9ce82d12581e4fb3391437912c221c61f9603bcef","summary":{"scanner":"manual-worker-proof","total":3,"by_severity":{"critical":0,"high":1,"medium":0,"low":2}}}

-- P3. a report that passes the API but has a bad finding comes out FAILED
status: FAILED
{"id":"64acb8ce7d57472e83c64899753ad70d","status":"FAILED","created_at":"2026-12-11T07:00:46.746Z","updated_at":"2026-12-11T07:00:46.772Z","size_bytes":80,"sha256":"2c5822a737a23a02a711a3cd0372ae81de3902949d3e8eccd5abe14c0a9b1737","error_code":"INVALID_FINDINGS"}
the worker is still running after a FAILED report

-- P4. SIGTERM stops the worker cleanly
worker exit=0 after 20 s

-- P5. logs
worker log size in bytes: 0
API key occurrences in either log: 0
report text occurrences in either log: 0
traceback or error lines in either log: 0

-- P6 and D. cleanup and nothing left behind
cleaned both records -> None
DynamoDB items: 0
main queue and dead-letter queue: "ApproximateNumberOfMessages": "0", "ApproximateNumberOfMessagesNotVisible": "0"
S3 raw listing: no Contents
no leftover process
```

Each report reached its final state within about 0.1 seconds of being accepted. The worker's
log stayed empty and the API's log held no key and no report text.

What the runs showed about Floci is recorded in docs/floci-fidelity.md as F22 (a deleted
report object), F23 (the poison message path), F24 (the conditional update) and F25 (long
polling).

Operational note: recovery after a host restart (8 December). Floci keeps its state in
memory only, so a restart of Docker or of the host removes the bucket, the table and both
queues, while the Terraform state file stays on disk. The recovery is make up, then a plan,
then an apply. It was run end to end once:

```text
make up: Container floci Started; health: healthy
listening socket: 127.0.0.1:4566 only
make check: all seven lines OK
terraform plan: the four resources reported as deleted outside Terraform
Plan: 4 to add, 0 to change, 0 to destroy.
apply: bucket 0 s, table 6 s, dead-letter queue 25 s, work queue 26 s
Apply complete! Resources: 4 added, 0 changed, 0 destroyed.
second plan: No changes. Your infrastructure matches the configuration.
read back: status-index ACTIVE (status HASH, created_at RANGE); both queue URLs present
plain run: 243 passed, 8 skipped; integration tests: 8 passed
```

Process notes for milestone 4:

- Hermes was asked to write part 1 verbatim. It rewrote the fake storage class in
  test_api_summary.py as a subclass of Storage (two extra lines) and still reported the
  files as written correctly. The hash check caught it before anything was committed, and
  the file was written again from the shell and checked. For the rest of the milestone every
  file was written from the shell and hash-checked before it replaced anything.
- The first push of part 1 failed with Could not resolve host: github.com after the host
  restart. The commit was verified and safe locally, and was pushed once the name resolved.
- The first run of part 2 stopped before the commit: the plain test run ended with one error
  because the poison message integration test built its storage without the lab skip guard.
  The cause was incomplete checking by Claude (only the unit tests had been run in the
  scratch copy). The fix is one line, and the full plain suite is now checked in every
  environment state: without LAB_ENV, with LAB_ENV=1 but no LABOPS_ variables, and with a
  partly set invalid configuration (which must error, not skip).
- The commit step is chained to every check, and the push is a separate step, so a network
  failure cannot hide a verification result.

Authoring note: before the packets were sent, Claude broke the worker on purpose in eight
ways in a separate scratch environment (poison messages deleted instead of delayed, the
duplicate check removed, the checksum comparison removed, a transient read error deleting
the message, the pending condition removed from the update, the worker settings demanding the
API key, every finding counted as low, the object read not capped). The unit tests caught
every break. That check is not part of the evidence above.

## Decisions

Milestone 1:

- Requirements files and pyproject.toml live under app/, following architecture v3
  section 7.
- Configuration comes only from environment variables with a LABOPS_ prefix and no
  defaults. The API key is a required setting (32 to 256 printable ASCII characters, no
  whitespace), held as a secret string.
- Settings use plain Pydantic and os.environ. pydantic-settings is not added (it would
  need an ADR).
- The endpoint guard accepts only http, the hosts 127.0.0.1, localhost and floci, port
  4566, no credentials, no path beyond an optional slash, no query or fragment. The name
  floci is trusted only because of the Docker network (decision D13).
- The queue URL must have the form http://<allowed host>:4566/<12 digits>/<queue name>.
- Error messages name the variable and a fixed reason, never a value.
- /healthz, /readyz and (later) /metrics need no key so probes and Prometheus can reach
  them. /docs, /redoc and /openapi.json are off.

Milestone 2:

- Every AWS client is built with the checked endpoint passed explicitly, so no
  AWS_ENDPOINT_URL environment variable can redirect it. Timeouts are 2 s to connect and
  5 s to read, with one retry (two attempts in total). The S3 client uses path-style
  addressing because the emulator is reached by name.
- Report ids are generated by the application (32 lowercase hexadecimal characters) and
  checked against a strict pattern before every use. The S3 key is reports/<id>.json.
  Nothing a client sends becomes part of a key.
- A record holds job_id, status, created_at, updated_at, sha256, size_bytes and s3_key. It
  is created once with attribute_not_exists(job_id). Statuses are PENDING, PROCESSED and
  FAILED. Times are fixed-width UTC strings so they sort.
- The status index has created_at as its range key, so a status query returns the newest
  first.
- /readyz checks Floci with one GetItem on an id that never exists, which needs only
  dynamodb:GetItem. It does not touch S3, because HeadBucket would need s3:ListBucket.
- s3:ListBucket and sqs:GetQueueUrl are not granted, and the worker has no s3:PutObject.
- Unit tests use stubbed clients and a fixture that removes real AWS credentials, profiles
  and the metadata service. Integration tests run only when LAB_ENV=1 and LABOPS_*
  variables are set, and they delete what they create.

Milestone 3:

- Every /v1 route needs the X-API-Key header. The comparison uses hmac.compare_digest on
  bytes. A missing key and a wrong key get the same 401 with the fixed body unauthorized.
  The key check runs before the body is read or the query is validated.
- POST /v1/reports accepts application/json only (415 otherwise), at most 262,144 bytes
  (413 otherwise, checked on the declared length and while streaming), strict UTF-8 and
  strict JSON without NaN or Infinity, and a top-level object with a scanner string (1 to
  64 characters) and a findings list (400 otherwise). The worker will validate the
  findings in detail, so a malformed report fails there and the failure is recorded.
- The write order is S3, then DynamoDB, then SQS. The queue message holds only the report
  id. The answer is 202 with the id, the status and a Location header.
- A storage failure answers 503 storage unavailable. A failed enqueue answers 503 queue
  unavailable and rewrites the record as FAILED with error code ENQUEUE_FAILED through a
  conditional PutItem that applies only while the record is PENDING. The API policy has
  PutItem but not UpdateItem, so this needs no IAM change.
- GET /v1/reports/{id} returns the public fields only (never the S3 key). A malformed id is
  a 404 and never reaches storage. GET /v1/reports?status=&limit= returns a short view,
  newest first, one page of at most 100.
- Every error body has a fixed form. FastAPI's default validation error, which repeats the
  rejected input, is replaced by a fixed 422 body.

Milestone 4:

- The worker is its own process (python -m labops.worker) and never receives the API key. The
  settings are a shared base (EmulatorSettings) with two classes: Settings for the API (shared
  fields plus the key) and WorkerSettings (shared fields only). The endpoint guard and the
  queue URL rules are shared, not copied. The worker's storage calls are a subclass of the
  API's Storage, so the API's code did not change.
- Message handling: a message that is not exactly {"report_id": "<32 hex characters>"}, an id
  with no record, or a record the API could not have written is poison. It is left on the
  queue with its visibility set to 1 s, so it is delivered again and the queue's redrive
  policy moves it to the dead-letter queue. A record that is no longer PENDING is a duplicate
  delivery: the message is deleted and nothing changes. A timeout or server error from S3 or
  DynamoDB leaves the message alone, so it is retried by redelivery.
- Results: a missing or forbidden report object ends FAILED with REPORT_UNAVAILABLE; a body
  whose length or SHA-256 differs from the record ends FAILED with CHECKSUM_MISMATCH; a body
  that is not valid UTF-8 and JSON or not a valid envelope ends FAILED with INVALID_REPORT; a
  report whose findings break the rules ends FAILED with INVALID_FINDINGS; anything valid ends
  PROCESSED with a summary. Retrying could not change these outcomes, so the message is deleted.
- Finding rules: at most 1,000 findings; each is an object with a severity of low, medium,
  high or critical (exact case) and a title of 1 to 200 characters, and may have a description
  of at most 2,000 characters. Other fields are ignored.
- The summary is a compact JSON object stored in a string: scanner, total and a count for each
  severity in a fixed order. The API returns it as an object; a stored value that is not a
  JSON object is returned as stored.
- A status change is a conditional UpdateItem that applies only while the record is PENDING,
  so a message delivered twice cannot overwrite a result. The worker's policy already allowed
  every call it makes, so there was no IAM change.
- The report object is read with a cap of the recorded size plus one byte, and both the length
  and the SHA-256 are compared with the record.
- The worker's queue client has a 25 s read timeout so a 20 s long poll can finish; every other
  client keeps the 5 s timeout. The wait is 20 s.
- On SIGTERM or SIGINT the worker finishes the message in hand and exits. It writes no logs and
  never copies a message or a report into an error; logging arrives with milestone 5.

## Open items

- StarletteDeprecationWarning: the test client's httpx support is deprecated in favour of
  httpx2. No change now; any dependency change needs an ADR and the 14-day age check.
- A refused start prints a Python traceback ending in the ConfigError line. It is safe
  (names and fixed reasons only) but noisy; consider a one-line fatal message when the
  Dockerfile is written in Phase 5.
- There is no lockout or rate limit on the API key. A random key of 32 or more characters
  makes guessing impractical, but nothing slows an attacker down.
- The write-order gap is documented, not solved: if the DynamoDB write fails after the S3
  write, an orphan object remains; if the enqueue fails and the marking also fails, the
  record stays PENDING with nothing queued.
- The report listing returns the first page only; there is no cursor.
- One storage call can take up to about 10 seconds when the endpoint hangs (5 s read
  timeout, two attempts), so the readiness probe settings in Phase 6 must allow for it.
- The summary is stored by the worker as a JSON object inside a string and returned by the
  API as an object. A stored value that is not a JSON object is returned as stored.
- The worker takes up to 20 seconds to stop after SIGTERM, because it finishes the long poll
  it is in. The termination grace period in Phase 6 must be longer than that.
- The worker writes no logs and exposes no metrics yet; both arrive in milestone 5.
- Whether the worker needs sqs:GetQueueAttributes on the dead-letter queue for a depth
  metric is decided in milestone 5.
- Exact == pins are used without hash pinning (assumed earlier, never formally approved).

## Sign-off

Not requested yet. Phase 4 is in progress.
