import hashlib
import json
import os

import pytest
from fastapi.testclient import TestClient

from labops.config import Settings
from labops.main import create_app
from labops.storage import Storage, report_key

pytestmark = pytest.mark.integration

REPORT = json.dumps(
    {"scanner": "integration-test", "findings": [{"severity": "low", "title": "demo"}]}
).encode()


@pytest.fixture(scope="module")
def settings():
    if os.environ.get("LAB_ENV") != "1":
        pytest.skip("lab environment not loaded (LAB_ENV=1 is required)")
    if not any(name.startswith("LABOPS_") for name in os.environ):
        pytest.skip("no LABOPS_* variables are set")
    return Settings.from_env()


@pytest.fixture(scope="module")
def storage(settings):
    return Storage.from_settings(settings)


@pytest.fixture
def headers(settings):
    return {
        "X-API-Key": settings.api_key.get_secret_value(),
        "Content-Type": "application/json",
    }


@pytest.fixture
def cleanup(storage):
    """Collect report ids and delete their objects and records afterwards."""
    ids: list[str] = []
    yield ids
    for report_id in ids:
        storage.s3.delete_object(Bucket=storage.bucket, Key=report_key(report_id))
        storage.dynamodb.delete_item(TableName=storage.table, Key={"job_id": {"S": report_id}})


def test_submit_then_read_back_through_the_api(settings, storage, headers, cleanup):
    client = TestClient(create_app(settings, storage))

    response = client.post("/v1/reports", content=REPORT, headers=headers)

    assert response.status_code == 202
    report_id = response.json()["id"]
    cleanup.append(report_id)
    assert response.headers["location"] == f"/v1/reports/{report_id}"

    record = client.get(f"/v1/reports/{report_id}", headers=headers).json()
    assert record["status"] == "PENDING"
    assert record["size_bytes"] == len(REPORT)
    assert record["sha256"] == hashlib.sha256(REPORT).hexdigest()
    assert "s3_key" not in record

    stored = storage.s3.get_object(Bucket=storage.bucket, Key=report_key(report_id))
    assert stored["Body"].read() == REPORT

    listed = client.get("/v1/reports?status=PENDING&limit=5", headers=headers).json()
    assert listed["reports"][0]["id"] == report_id

    # The queue holds exactly one message for this report. The receipt handle is opaque:
    # it is only handed back to delete_message.
    received = storage.sqs.receive_message(
        QueueUrl=storage.queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=1
    )
    ours = [
        message
        for message in received.get("Messages", [])
        if json.loads(message["Body"]) == {"report_id": report_id}
    ]
    assert len(ours) == 1
    storage.sqs.delete_message(QueueUrl=storage.queue_url, ReceiptHandle=ours[0]["ReceiptHandle"])


def test_a_request_without_the_key_is_refused_by_the_running_app(settings, storage):
    client = TestClient(create_app(settings, storage))
    response = client.post(
        "/v1/reports", content=REPORT, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 401


def test_an_enqueue_failure_marks_the_record_failed(settings, storage, headers, cleanup):
    missing_queue = storage.queue_url.rsplit("/", 1)[0] + "/labops-missing-queue"
    broken = Storage(
        storage.s3,
        storage.dynamodb,
        storage.bucket,
        storage.table,
        sqs=storage.sqs,
        queue_url=missing_queue,
    )
    client = TestClient(create_app(settings, broken))

    response = client.post("/v1/reports", content=REPORT, headers=headers)

    assert response.status_code == 503
    assert response.json() == {"detail": "queue unavailable"}
    failed = storage.list_by_status("FAILED", limit=1)[0]
    cleanup.append(failed["job_id"])
    assert failed["error_code"] == "ENQUEUE_FAILED"
    assert failed["sha256"] == hashlib.sha256(REPORT).hexdigest()
    # The write-order gap: the report object stays in S3 although nothing was queued.
    stored = storage.s3.get_object(Bucket=storage.bucket, Key=report_key(failed["job_id"]))
    assert stored["Body"].read() == REPORT
