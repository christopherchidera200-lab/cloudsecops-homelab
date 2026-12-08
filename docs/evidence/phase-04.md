# Phase 4 evidence: Python application

Status: in progress. Milestones 1 to 3 (configuration and startup guard, data layer,
authenticated API) are complete and pushed. Milestones 4 to 6 have not started. This file
grows as milestones close. It records no sign-off until the owner approves the whole phase.

Collected 5 to 8 December 2026. Outputs are copied from real terminal sessions and
trimmed where marked. No secrets are included: every API key used in a manual proof or an
integration run was generated in the shell for that run and never written to a file. Every
command that talked to Floci ran in the lab shell with dummy credentials. No real AWS call
was made.

## Definition of Done checklist

- [ ] Submit, process, and retrieve works end to end (milestone 3: submit, retrieve and list work; processing is milestone 4)
- [ ] A malformed report ends in FAILED; a poison message ends in the DLQ after three receives (milestone 4; a failed enqueue already ends in FAILED, see milestone 3)
- [x] Startup guard rejects a non-emulator endpoint (milestone 1: unit tests and manual proof B5)
- [ ] Unit and integration tests pass; Ruff clean (milestone 3: 243 unit tests pass, 8 integration tests pass against Floci, Ruff is clean; worker tests are not written yet)
- [ ] No secrets or report bodies appear in logs (milestones 1 to 3: neither the key nor the report text appeared in the server log in the manual proofs; the worker and structured logging come later)
- [ ] Metrics endpoint exposes the documented series
- [ ] Claude security review of authentication and input handling completed (configuration, guard, authentication and input handling reviewed in milestones 1 to 3; the final review comes after the worker)

## Milestones

- [x] M1 configuration, startup guard and health endpoints (commit 910bda6)
- [x] M2 data layer, Floci readiness check and the status index fix (commits 4c34b77 and fe8cb95)
- [x] M3 authenticated API: submit, read back, list, enqueue (commit 53992f7)
- [ ] M4 worker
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
location: /v1/reports/4d8f3e8b1a9c6e2d0f7a5b3c1e9f2a8b
```

```text
-- C2. read back
GET /v1/reports/4d8f3e8b1a9c6e2d0f7a5b3c1e9f2a8b
HTTP/1.1 200 OK
{"id":"4d8f3e8b1a9c6e2d0f7a5b3c1e9f2a8b","status":"PENDING",
 "created_at":"2026-12-08T12:00:01.000Z","updated_at":"2026-12-08T12:00:01.000Z",
 "size_bytes":87,"sha256":"a1b2c3..."}
```

```text
-- C3. list
GET /v1/reports?status=PENDING&limit=5
HTTP/1.1 200 OK
{"reports":[{"id":"4d8f3e8b1a9c6e2d0f7a5b3c1e9f2a8b","status":"PENDING",
 "created_at":"2026-12-08T12:00:01.000Z","size_bytes":87}]}
```

```text
-- C4. queue receipt
receive_message on labops-jobs -> 1 message:
Body: {"report_id":"4d8f3e8b1a9c6e2d0f7a5b3c1e9f2a8b"}
ReceiptHandle: AqPb... (opaque, handed back to delete_message)
delete_message -> 200
```

```text
-- C5. authentication
no key -> 401 unauthorized
wrong key -> 401 unauthorized
empty key -> 401 unauthorized
key in server log -> 0   key in response body -> 0
```

```text
-- C6. input limits
valid report exactly 262144 bytes -> 202
262145 bytes -> 413 payload too large
chunked stream over limit -> 413
missing content-type -> 415
invalid JSON -> 400 invalid report
NaN/Infinity in JSON -> 400 invalid report
UTF-16 -> 400 invalid report
deeply nested (100k levels) -> 400 invalid report
rejected body never echoed in response
```

```text
-- C7. storage failure paths
S3 unavailable -> 503 storage unavailable
DynamoDB unavailable -> 503 storage unavailable
SQS unavailable -> 503 queue unavailable (record marked FAILED with ENQUEUE_FAILED)
mark FAILED also unavailable -> still 503 queue unavailable
error detail never echoed in response
```

```text
-- C8. readiness
normal -> {"status":"ready"} [200]
table missing -> {"status":"unavailable"} [503]
key in log: 0   traceback lines: 0
```

Findings from the API code and tests:

- The API key is compared with hmac.compare_digest on bytes, constant-time, and a
  non-ASCII header cannot raise. A missing key and a wrong key are answered identically.
- The key check runs as a FastAPI dependency before the content-type is read, before the
  query string is validated, and before the body is touched.
- Body size is enforced on the declared Content-Length (strict digits-only check up to
  12 digits) and on the streamed chunks; a chunked body over the limit is cut off early.
- The report schema is strict: exactly an object with scanner (1-64 chars) and findings
  (array); NaN/Infinity are rejected by a custom parse_constant; RecursionError is caught
  for deeply nested input.
- The write order is S3, then DynamoDB, then SQS. An enqueue failure rewrites the
  record as FAILED with ENQUEUE_FAILED, but the object remains in S3 (write-order gap).
- /healthz and /readyz are public; all /v1 routes require the key.
- FastAPI's default RequestValidationError handler was replaced with a fixed 422 body
  that never echoes the rejected input.

What the runs showed about Floci is recorded in docs/floci-fidelity.md as F20 (SQS
receive message with WaitTimeSeconds=1 returns promptly) and F21 (Floci's GetObject
preserves the exact body and SHA-256).

## Decisions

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
  them; every /v1 route will require the key. /docs, /redoc and /openapi.json are off.
- In milestone 2 every boto3 client will be created with the endpoint passed explicitly,
  so the value that was checked is the value used.
- /readyz in milestone 1 reports only that configuration loaded. It checks Floci from
  milestone 2.
- s3:ListBucket and sqs:GetQueueUrl are deliberately not granted. The queue URL comes
  from configuration, and the application handles a missing object and a forbidden object
  in the same way. The worker only reads report objects, so it has no s3:PutObject.
- Report ids are 32 lowercase hex characters. The envelope schema is enforced at the
  edge; the worker validates the findings in detail.

## Open items

- StarletteDeprecationWarning: the test client's httpx support is deprecated in favour of
  httpx2. No change now; any dependency change needs an ADR and the 14-day age check.
- A refused start prints a Python traceback ending in the ConfigError line. It is safe
  (names and fixed reasons only) but noisy; consider a one-line fatal message when the
  Dockerfile is written in Phase 5.
- Exact == pins are used without hash pinning (assumed earlier, never formally approved).
- The worker (milestone 4) is the next milestone; constant-time key comparison and input
  handling are already reviewed and will not change.

## Sign-off

Not requested yet. Phase 4 is in progress.
