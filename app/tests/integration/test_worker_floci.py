import json
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from labops.config import Settings, WorkerSettings
from labops.main import create_app
from labops.storage import Storage, report_key
from labops.worker import OUTCOME_DUPLICATE, OUTCOME_POISON, OUTCOME_PROCESSED, process_message
from labops.worker_storage import WorkerStorage

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def settings():
    if os.environ.get("LAB_ENV") != "1":
        pytest.skip("lab environment not loaded (LAB_ENV=1 is required)")
    if not any(name.startswith("LABOPS_") for name in os.environ):
        pytest.skip("no LABOPS_* variables are set")
    return Settings.from_env()


@pytest.fixture(scope="module")
def api_storage(settings):
    return Storage.from_settings(settings)


@pytest.fixture(scope="module")
def worker_storage(settings):
    # Depends on settings so that it skips, like every other fixture here, when the lab
    # environment is not loaded.
    return WorkerStorage.from_worker_settings(WorkerSettings.from_env())


@pytest.fixture
def client(settings, api_storage):
    return TestClient(create_app(settings, api_storage))


@pytest.fixture
def headers(settings):
    return {
        "X-API-Key": settings.api_key.get_secret_value(),
        "Content-Type": "application/json",
    }


@pytest.fixture
def cleanup(api_storage):
    """Collect report ids and delete their objects and records afterwards."""
    ids: list[str] = []
    yield ids
    for report_id in ids:
        api_storage.s3.delete_object(Bucket=api_storage.bucket, Key=report_key(report_id))
        api_storage.dynamodb.delete_item(
            TableName=api_storage.table, Key={"job_id": {"S": report_id}}
        )


def submit(client, headers, report):
    body = report if isinstance(report, bytes) else json.dumps(report).encode()
    response = client.post("/v1/reports", content=body, headers=headers)
    assert response.status_code == 202
    return response.json()["id"]


def work(worker_storage, rounds=10):
    """Process whatever is on the queue until it is empty. Returns the outcomes."""
    outcomes = []
    for _ in range(rounds):
        messages = worker_storage.receive_messages(1, max_messages=10)
        if not messages:
            break
        outcomes.extend(process_message(worker_storage, message) for message in messages)
    return outcomes


def view_of(client, headers, report_id):
    return client.get(f"/v1/reports/{report_id}", headers=headers).json()


def test_a_good_report_is_processed(client, headers, worker_storage, cleanup):
    report_id = submit(
        client,
        headers,
        {
            "scanner": "integration",
            "findings": [
                {"severity": "high", "title": "a"},
                {"severity": "low", "title": "b"},
                {"severity": "low", "title": "c"},
            ],
        },
    )
    cleanup.append(report_id)

    assert work(worker_storage) == [OUTCOME_PROCESSED]

    view = view_of(client, headers, report_id)
    assert view["status"] == "PROCESSED"
    assert view["summary"] == {
        "scanner": "integration",
        "total": 3,
        "by_severity": {"critical": 0, "high": 1, "medium": 0, "low": 2},
    }
    assert "error_code" not in view
    assert work(worker_storage) == []


def test_a_malformed_report_ends_failed(client, headers, worker_storage, cleanup):
    report_id = submit(
        client, headers, {"scanner": "x", "findings": [{"severity": "urgent", "title": "t"}]}
    )
    cleanup.append(report_id)

    assert work(worker_storage) == ["failed"]

    view = view_of(client, headers, report_id)
    assert view["status"] == "FAILED"
    assert view["error_code"] == "INVALID_FINDINGS"
    assert "summary" not in view
    assert work(worker_storage) == []


def test_a_redelivered_message_changes_nothing(
    client, headers, api_storage, worker_storage, cleanup
):
    report_id = submit(client, headers, {"scanner": "x", "findings": []})
    cleanup.append(report_id)
    assert work(worker_storage) == [OUTCOME_PROCESSED]
    before = view_of(client, headers, report_id)

    api_storage.send_report_id(report_id)

    assert work(worker_storage) == [OUTCOME_DUPLICATE]
    assert view_of(client, headers, report_id) == before


def test_a_tampered_report_fails_its_checksum(
    client, headers, api_storage, worker_storage, cleanup
):
    report_id = submit(client, headers, {"scanner": "x", "findings": []})
    cleanup.append(report_id)
    api_storage.s3.put_object(
        Bucket=api_storage.bucket,
        Key=report_key(report_id),
        Body=b'{"scanner":"evil","findings":[]}',
    )

    assert work(worker_storage) == ["failed"]

    assert view_of(client, headers, report_id)["error_code"] == "CHECKSUM_MISMATCH"


def test_a_missing_report_object_fails_as_unavailable(
    client, headers, api_storage, worker_storage, cleanup
):
    report_id = submit(client, headers, {"scanner": "x", "findings": []})
    cleanup.append(report_id)
    api_storage.s3.delete_object(Bucket=api_storage.bucket, Key=report_key(report_id))

    assert work(worker_storage) == ["failed"]

    assert view_of(client, headers, report_id)["error_code"] == "REPORT_UNAVAILABLE"


def test_a_poison_message_ends_in_the_dead_letter_queue(worker_storage):
    body = json.dumps({"poison": uuid.uuid4().hex})
    worker_storage.sqs.send_message(QueueUrl=worker_storage.queue_url, MessageBody=body)
    dlq_url = worker_storage.queue_url + "-dlq"

    outcomes = []
    in_dlq = None
    deadline = time.monotonic() + 40
    while in_dlq is None and time.monotonic() < deadline:
        for message in worker_storage.receive_messages(1, max_messages=10):
            outcomes.append(process_message(worker_storage, message))
        received = worker_storage.sqs.receive_message(
            QueueUrl=dlq_url, MaxNumberOfMessages=10, WaitTimeSeconds=1
        )
        for message in received.get("Messages", []):
            if message["Body"] == body:
                in_dlq = message

    assert in_dlq is not None
    worker_storage.sqs.delete_message(QueueUrl=dlq_url, ReceiptHandle=in_dlq["ReceiptHandle"])
    # The exact number of receives is not asserted (see fidelity register F5 and F13).
    assert 1 <= len(outcomes) <= 4
    assert set(outcomes) == {OUTCOME_POISON}
