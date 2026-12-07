# Phase 4 evidence: Python application

Status: in progress. Milestone 1 (configuration, startup guard and health endpoints) is
complete and pushed. Milestones 2 to 6 have not started. This file grows as milestones
close. It records no sign-off until the owner approves the whole phase.

Collected 5 to 6 December 2026. Outputs are copied from real terminal sessions and
trimmed where marked. No secrets are included: the API key used in the manual proof was
generated in the shell for that run and never written to a file. In this milestone the
application makes no AWS call (no AWS client exists yet), and the Terraform output read
for the queue URL came from the local state file only.

## Definition of Done checklist

- [ ] Submit, process, and retrieve works end to end
- [ ] A malformed report ends in FAILED; a poison message ends in the DLQ after three receives
- [x] Startup guard rejects a non-emulator endpoint (milestone 1: unit tests and manual proof B5)
- [ ] Unit and integration tests pass; Ruff clean (milestone 1: 90 unit tests pass and Ruff is clean; integration tests are not written yet)
- [ ] No secrets or report bodies appear in logs (milestone 1: no key in the server log; report handling is not built yet)
- [ ] Metrics endpoint exposes the documented series
- [ ] Claude security review of authentication and input handling completed (configuration and guard reviewed in milestone 1; authentication arrives with the first /v1 route)

## Milestones

- [x] M1 configuration, startup guard and health endpoints (commit 910bda6)
- [ ] M2 S3 and DynamoDB
- [ ] M3 enqueue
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
pytest 9.2.0, ruff 0.17.6. No dependency was added in this milestone.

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
  one byte appended by command, and task packets now carry the full text of every file.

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

## Open items

- StarletteDeprecationWarning: the test client's httpx support is deprecated in favour of
  httpx2. No change now; any dependency change needs an ADR and the 14-day age check.
- A refused start prints a Python traceback ending in the ConfigError line. It is safe
  (names and fixed reasons only) but noisy; consider a one-line fatal message when the
  Dockerfile is written in Phase 5.
- Constant-time API key comparison arrives with the first /v1 route.
- s3:ListBucket and sqs:GetQueueUrl in the IAM policy documents are still to be settled
  in this phase (Amendment 4).
- Exact == pins are used without hash pinning (assumed earlier, never formally approved).

## Sign-off

Not requested yet. Phase 4 is in progress.
