"""The labops worker: turns PENDING records into PROCESSED or FAILED.

Run it with: python -m labops.worker

What happens to each queue message:

* A message that is not usable (not JSON, the wrong shape, an invalid id, no such record,
  a record that is not one the API wrote) is poison. It is left on the queue with a short
  delay, so SQS delivers it again and moves it to the dead-letter queue after three
  receives.
* A record that is no longer PENDING means a duplicate delivery: the message is deleted.
* A timeout or server error from S3 or DynamoDB says nothing about the report, so the
  message is left alone and SQS delivers it again later.
* Everything else ends in a recorded result (PROCESSED, or FAILED with a fixed error code)
  and the message is deleted, because retrying could not change the outcome.

The worker never logs and never copies any part of a message or a report into an error.
"""

import hashlib
import json
import re
import signal
import threading
from contextlib import suppress

from labops.config import WorkerSettings
from labops.findings import ReportRejectedError, parse_report, summarize
from labops.storage import (
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_PROCESSED,
    StorageError,
    is_valid_report_id,
    utc_now,
)
from labops.worker_storage import (
    QueueMessage,
    RecordNotPendingError,
    ReportUnavailableError,
    WorkerStorage,
)

# Must equal the API's limit on a report body (a unit test checks that they match).
MAX_REPORT_BYTES = 262_144
POISON_DELAY_SECONDS = 1
LONG_POLL_SECONDS = 20
ERROR_BACKOFF_SECONDS = 5

OUTCOME_PROCESSED = "processed"
OUTCOME_FAILED = "failed"
OUTCOME_DUPLICATE = "duplicate"
OUTCOME_POISON = "poison"
OUTCOME_RETRY = "retry"

ERROR_REPORT_UNAVAILABLE = "REPORT_UNAVAILABLE"
ERROR_CHECKSUM_MISMATCH = "CHECKSUM_MISMATCH"

_SHA256 = re.compile(r"[0-9a-f]{64}")


def _report_id_from(body: str) -> str | None:
    """The message must be exactly {"report_id": "<32 lowercase hex characters>"}."""
    try:
        data = json.loads(body)
    except ValueError, RecursionError:
        return None
    if not isinstance(data, dict) or set(data) != {"report_id"}:
        return None
    report_id = data["report_id"]
    return report_id if is_valid_report_id(report_id) else None


def _facts_from(record: dict) -> tuple[str, int] | None:
    """The checksum and size the API recorded, or None if the record is not one of ours."""
    sha256, size = record.get("sha256"), record.get("size_bytes")
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
        return None
    if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size <= MAX_REPORT_BYTES:
        return None
    return sha256, size


def _delete(storage: WorkerStorage, message: QueueMessage, outcome: str) -> str:
    # If the delete fails the message comes back later and is handled as a duplicate.
    with suppress(StorageError):
        storage.delete_message(message.receipt_handle)
    return outcome


def _poison(storage: WorkerStorage, message: QueueMessage) -> str:
    with suppress(StorageError):
        storage.defer_message(message.receipt_handle, POISON_DELAY_SECONDS)
    return OUTCOME_POISON


def _finish(
    storage: WorkerStorage,
    message: QueueMessage,
    report_id: str,
    status: str,
    *,
    summary: str | None = None,
    error_code: str | None = None,
) -> str:
    outcome = OUTCOME_PROCESSED if status == STATUS_PROCESSED else OUTCOME_FAILED
    try:
        storage.finish_record(report_id, status, utc_now(), summary=summary, error_code=error_code)
    except RecordNotPendingError:
        outcome = OUTCOME_DUPLICATE
    except StorageError:
        return OUTCOME_RETRY
    return _delete(storage, message, outcome)


def process_message(storage: WorkerStorage, message: QueueMessage) -> str:
    """Handle one queue message and return what happened (one of the OUTCOME_ values)."""
    report_id = _report_id_from(message.body)
    if report_id is None:
        return _poison(storage, message)
    try:
        record = storage.get_record(report_id)
    except StorageError:
        return OUTCOME_RETRY
    if record is None:
        return _poison(storage, message)
    if record.get("status") != STATUS_PENDING:
        return _delete(storage, message, OUTCOME_DUPLICATE)
    facts = _facts_from(record)
    if facts is None:
        return _poison(storage, message)
    sha256, size = facts

    try:
        body = storage.get_report_body(report_id, size)
    except ReportUnavailableError:
        return _finish(
            storage, message, report_id, STATUS_FAILED, error_code=ERROR_REPORT_UNAVAILABLE
        )
    except StorageError:
        return OUTCOME_RETRY
    if len(body) != size or hashlib.sha256(body).hexdigest() != sha256:
        return _finish(
            storage, message, report_id, STATUS_FAILED, error_code=ERROR_CHECKSUM_MISMATCH
        )
    try:
        summary = summarize(parse_report(body))
    except ReportRejectedError as exc:
        return _finish(storage, message, report_id, STATUS_FAILED, error_code=exc.code)
    return _finish(storage, message, report_id, STATUS_PROCESSED, summary=summary)


def run(
    storage: WorkerStorage, stop: threading.Event, *, wait_seconds: int = LONG_POLL_SECONDS
) -> None:
    """Receive and process messages until `stop` is set."""
    while not stop.is_set():
        try:
            messages = storage.receive_messages(wait_seconds)
        except StorageError:
            stop.wait(ERROR_BACKOFF_SECONDS)
            continue
        for message in messages:
            process_message(storage, message)


def main() -> None:
    settings = WorkerSettings.from_env()
    storage = WorkerStorage.from_worker_settings(settings)
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda _signum, _frame: stop.set())
    run(storage, stop)


if __name__ == "__main__":
    main()
