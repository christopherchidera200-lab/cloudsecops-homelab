import hashlib
import json
import os
import signal
import threading

import pytest

from labops import worker
from labops.config import ConfigError
from labops.reports import MAX_BODY_BYTES
from labops.storage import StorageError
from labops.worker import (
    OUTCOME_DUPLICATE,
    OUTCOME_FAILED,
    OUTCOME_POISON,
    OUTCOME_PROCESSED,
    OUTCOME_RETRY,
    process_message,
    run,
)
from labops.worker_storage import QueueMessage, RecordNotPendingError, ReportUnavailableError

REPORT_ID = "0123456789abcdef0123456789abcdef"
GOOD_REPORT = json.dumps(
    {
        "scanner": "demo",
        "findings": [
            {"severity": "high", "title": "Open port"},
            {"severity": "low", "title": "Banner"},
        ],
    }
).encode()
GOOD_SUMMARY = (
    '{"scanner":"demo","total":2,"by_severity":{"critical":0,"high":1,"medium":0,"low":1}}'
)


def message(body=None, handle="rh-1"):
    if body is None:
        body = json.dumps({"report_id": REPORT_ID})
    return QueueMessage(body=body, receipt_handle=handle)


def pending_record(body=GOOD_REPORT, **overrides):
    record = {
        "job_id": REPORT_ID,
        "status": "PENDING",
        "sha256": hashlib.sha256(body).hexdigest(),
        "size_bytes": len(body),
        "created_at": "2026-12-09T10:00:00.000Z",
    }
    record.update(overrides)
    return record


class FakeStorage:
    """Records every call and fails on demand. It never touches a network."""

    def __init__(self, record=None, body=GOOD_REPORT):
        self.record = record
        self.body = body
        self.calls = []
        self.failing = set()
        self.batches = []

    def _step(self, name, *args):
        self.calls.append((name, *args))
        if name in self.failing:
            raise StorageError(f"fake {name} failed: SecretLookingDetail")

    def names(self):
        return [call[0] for call in self.calls]

    def get_record(self, report_id):
        self._step("get_record", report_id)
        return None if self.record is None else dict(self.record)

    def get_report_body(self, report_id, max_bytes):
        self._step("get_body", report_id, max_bytes)
        if isinstance(self.body, Exception):
            raise self.body
        return self.body

    def finish_record(self, report_id, status, now, *, summary=None, error_code=None):
        self._step("finish", report_id, status, summary, error_code)
        if "finish_not_pending" in self.failing:
            raise RecordNotPendingError("record is no longer pending")

    def delete_message(self, receipt_handle):
        self._step("delete", receipt_handle)

    def defer_message(self, receipt_handle, seconds):
        self._step("defer", receipt_handle, seconds)

    def receive_messages(self, wait_seconds, max_messages=1):
        self._step("receive", wait_seconds)
        return self.batches.pop(0) if self.batches else []


class TestPoisonMessages:
    @pytest.mark.parametrize(
        "body",
        [
            pytest.param("not json", id="not-json"),
            pytest.param("", id="empty"),
            pytest.param("[]", id="array"),
            pytest.param("{}", id="empty-object"),
            pytest.param('{"report_id": 5}', id="id-not-a-string"),
            pytest.param('{"report_id": "short"}', id="id-too-short"),
            pytest.param(json.dumps({"report_id": REPORT_ID.upper()}), id="id-uppercase"),
            pytest.param(json.dumps({"report_id": "../" + REPORT_ID[3:]}), id="id-traversal"),
            pytest.param(json.dumps({"report_id": REPORT_ID, "extra": 1}), id="extra-key"),
            pytest.param(json.dumps({"id": REPORT_ID}), id="wrong-key"),
            pytest.param("[" * 100_000 + "]" * 100_000, id="deeply-nested"),
        ],
    )
    def test_an_unusable_message_is_left_for_the_dead_letter_queue(self, body):
        storage = FakeStorage(record=pending_record())
        assert process_message(storage, message(body)) == OUTCOME_POISON
        assert storage.calls == [("defer", "rh-1", 1)]

    def test_a_message_for_a_record_that_does_not_exist_is_poison(self):
        storage = FakeStorage(record=None)
        assert process_message(storage, message()) == OUTCOME_POISON
        assert storage.names() == ["get_record", "defer"]

    @pytest.mark.parametrize(
        "overrides",
        [
            {"sha256": None},
            {"sha256": "ab" * 31},
            {"sha256": "AB" * 32},
            {"size_bytes": None},
            {"size_bytes": "40"},
            {"size_bytes": -1},
            {"size_bytes": True},
            {"size_bytes": MAX_BODY_BYTES + 1},
        ],
    )
    def test_a_record_the_api_could_not_have_written_is_poison(self, overrides):
        storage = FakeStorage(record=pending_record(**overrides))
        assert process_message(storage, message()) == OUTCOME_POISON
        assert storage.names() == ["get_record", "defer"]

    def test_a_failure_to_defer_still_counts_as_poison(self):
        storage = FakeStorage(record=None)
        storage.failing.add("defer")
        assert process_message(storage, message()) == OUTCOME_POISON


class TestDuplicateDeliveries:
    @pytest.mark.parametrize("status", ["PROCESSED", "FAILED"])
    def test_a_finished_record_is_left_alone_and_the_message_deleted(self, status):
        storage = FakeStorage(record=pending_record(status=status))
        assert process_message(storage, message()) == OUTCOME_DUPLICATE
        assert storage.names() == ["get_record", "delete"]

    def test_a_record_finished_by_someone_else_meanwhile_is_a_duplicate_too(self):
        storage = FakeStorage(record=pending_record())
        storage.failing.add("finish_not_pending")
        assert process_message(storage, message()) == OUTCOME_DUPLICATE
        assert storage.names()[-1] == "delete"


class TestTransientFailures:
    def test_a_record_read_failure_leaves_the_message_alone(self):
        storage = FakeStorage(record=pending_record())
        storage.failing.add("get_record")
        assert process_message(storage, message()) == OUTCOME_RETRY
        assert storage.names() == ["get_record"]

    def test_a_report_read_failure_leaves_the_message_alone(self):
        storage = FakeStorage(record=pending_record(), body=StorageError("s3 get_object failed: X"))
        assert process_message(storage, message()) == OUTCOME_RETRY
        assert storage.names() == ["get_record", "get_body"]

    def test_a_result_that_cannot_be_written_leaves_the_message_alone(self):
        storage = FakeStorage(record=pending_record())
        storage.failing.add("finish")
        assert process_message(storage, message()) == OUTCOME_RETRY
        assert "delete" not in storage.names()


class TestFailedReports:
    def failed_with(self, storage, code):
        assert process_message(storage, message()) == OUTCOME_FAILED
        assert storage.calls[-2] == ("finish", REPORT_ID, "FAILED", None, code)
        assert storage.calls[-1] == ("delete", "rh-1")

    def test_an_unavailable_report(self):
        storage = FakeStorage(
            record=pending_record(), body=ReportUnavailableError("s3 get_object failed: NoSuchKey")
        )
        self.failed_with(storage, "REPORT_UNAVAILABLE")

    def test_a_report_that_does_not_match_its_checksum(self):
        storage = FakeStorage(record=pending_record(), body=GOOD_REPORT.replace(b"demo", b"evil"))
        self.failed_with(storage, "CHECKSUM_MISMATCH")

    def test_a_report_longer_than_its_recorded_size(self):
        record = pending_record(size_bytes=len(GOOD_REPORT) - 1)
        storage = FakeStorage(record=record, body=GOOD_REPORT)
        self.failed_with(storage, "CHECKSUM_MISMATCH")

    def test_only_as_many_bytes_as_recorded_are_requested(self):
        storage = FakeStorage(record=pending_record())
        process_message(storage, message())
        assert ("get_body", REPORT_ID, len(GOOD_REPORT)) in storage.calls

    @pytest.mark.parametrize(
        ("body", "code"),
        [
            pytest.param(b"not json at all", "INVALID_REPORT", id="not-json"),
            pytest.param(b'{"scanner":"x"}', "INVALID_REPORT", id="no-findings"),
            pytest.param(b'{"scanner":"x","findings":{}}', "INVALID_REPORT", id="findings-object"),
            pytest.param(
                b'{"scanner":"x","findings":[{"severity":"urgent","title":"t"}]}',
                "INVALID_FINDINGS",
                id="bad-severity",
            ),
            pytest.param(
                b'{"scanner":"x","findings":[{"severity":"low"}]}',
                "INVALID_FINDINGS",
                id="no-title",
            ),
        ],
    )
    def test_a_report_that_fails_validation(self, body, code):
        storage = FakeStorage(record=pending_record(body=body), body=body)
        self.failed_with(storage, code)

    def test_the_error_code_never_contains_report_text(self):
        marker = b"MARKER-77ab"
        body = b'{"scanner":"x","findings":[{"severity":"' + marker + b'","title":"t"}]}'
        storage = FakeStorage(record=pending_record(body=body), body=body)
        process_message(storage, message())
        assert all(marker.decode() not in str(call) for call in storage.calls)


class TestProcessedReports:
    def test_a_good_report_is_processed_and_its_message_deleted(self):
        storage = FakeStorage(record=pending_record())
        assert process_message(storage, message()) == OUTCOME_PROCESSED
        assert storage.calls == [
            ("get_record", REPORT_ID),
            ("get_body", REPORT_ID, len(GOOD_REPORT)),
            ("finish", REPORT_ID, "PROCESSED", GOOD_SUMMARY, None),
            ("delete", "rh-1"),
        ]

    def test_a_failure_to_delete_does_not_change_the_outcome(self):
        storage = FakeStorage(record=pending_record())
        storage.failing.add("delete")
        assert process_message(storage, message()) == OUTCOME_PROCESSED

    def test_a_report_with_no_findings_is_processed(self):
        body = b'{"scanner":"empty","findings":[]}'
        storage = FakeStorage(record=pending_record(body=body), body=body)
        assert process_message(storage, message()) == OUTCOME_PROCESSED


class TestRunLoop:
    def test_processes_each_message_and_stops_when_asked(self):
        stop = threading.Event()
        storage = FakeStorage(record=pending_record())
        storage.batches = [[message(handle="a"), message(handle="b")]]
        original = storage.receive_messages

        def receive(wait_seconds, max_messages=1):
            result = original(wait_seconds, max_messages)
            if not result:
                stop.set()
            return result

        storage.receive_messages = receive
        run(storage, stop, wait_seconds=1)
        assert storage.names().count("delete") == 2
        assert storage.names().count("receive") == 2

    def test_does_not_start_when_already_stopped(self):
        stop = threading.Event()
        stop.set()
        storage = FakeStorage()
        run(storage, stop)
        assert storage.calls == []

    def test_a_receive_failure_backs_off_instead_of_crashing(self):
        stop = threading.Event()
        storage = FakeStorage()
        storage.failing.add("receive")

        def receive(wait_seconds, max_messages=1):
            stop.set()  # so that the backoff wait returns at once
            raise StorageError("sqs receive_message failed: X")

        storage.receive_messages = receive
        run(storage, stop)
        assert stop.is_set()

    def test_the_wait_time_is_passed_to_the_queue(self):
        stop = threading.Event()
        storage = FakeStorage()
        original = storage.receive_messages

        def receive(wait_seconds, max_messages=1):
            stop.set()
            return original(wait_seconds, max_messages)

        storage.receive_messages = receive
        run(storage, stop, wait_seconds=7)
        assert storage.calls == [("receive", 7)]


class TestEntryPoint:
    def test_the_report_size_limit_matches_the_api(self):
        assert worker.MAX_REPORT_BYTES == MAX_BODY_BYTES

    def test_main_builds_the_worker_without_an_api_key_and_stops_on_sigterm(
        self, valid_env, monkeypatch
    ):
        for name, value in valid_env.items():
            if name == "LABOPS_API_KEY":
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        handlers = {}
        captured = {}
        monkeypatch.setattr(
            signal, "signal", lambda signum, handler: handlers.update({signum: handler})
        )
        monkeypatch.setattr(
            worker, "run", lambda storage, stop: captured.update(storage=storage, stop=stop)
        )

        worker.main()

        assert isinstance(captured["storage"], worker.WorkerStorage)
        assert set(handlers) == {signal.SIGTERM, signal.SIGINT}
        assert not captured["stop"].is_set()
        handlers[signal.SIGTERM](signal.SIGTERM, None)
        assert captured["stop"].is_set()

    def test_main_refuses_to_start_with_an_invalid_configuration(self, monkeypatch):
        for name in list(os.environ):
            if name.startswith("LABOPS_"):
                monkeypatch.delenv(name)
        monkeypatch.setenv("LABOPS_AWS_ENDPOINT_URL", "https://s3.amazonaws.com")
        with pytest.raises(ConfigError) as exc:
            worker.main()
        assert "amazonaws" not in str(exc.value)
