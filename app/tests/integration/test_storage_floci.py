import hashlib
import os

import pytest

from labops.config import Settings
from labops.storage import (
    STATUS_PENDING,
    RecordExistsError,
    Storage,
    new_report_id,
    report_key,
    utc_now,
)

pytestmark = pytest.mark.integration

BODY = b'{"scanner": "integration-test", "findings": []}'


@pytest.fixture(scope="module")
def storage():
    if os.environ.get("LAB_ENV") != "1":
        pytest.skip("lab environment not loaded (LAB_ENV=1 is required)")
    if not any(name.startswith("LABOPS_") for name in os.environ):
        pytest.skip("no LABOPS_* variables are set")
    # Partly set or invalid variables are not skipped: from_env raises and the test errors.
    return Storage.from_settings(Settings.from_env())


@pytest.fixture
def report_ids(storage):
    """Collect the ids a test creates and delete their objects and records afterwards."""
    ids: list[str] = []
    yield ids
    for report_id in ids:
        storage.s3.delete_object(Bucket=storage.bucket, Key=report_key(report_id))
        storage.dynamodb.delete_item(TableName=storage.table, Key={"job_id": {"S": report_id}})


def test_ping_succeeds_against_the_emulator(storage):
    storage.ping()


def test_report_round_trip(storage, report_ids):
    report_id = new_report_id()
    report_ids.append(report_id)
    now = utc_now()

    stored = storage.put_report_body(report_id, BODY)
    storage.create_record(report_id, stored, now)

    assert storage.get_record(report_id) == {
        "job_id": report_id,
        "status": STATUS_PENDING,
        "created_at": now,
        "updated_at": now,
        "sha256": stored.sha256,
        "size_bytes": len(BODY),
        "s3_key": report_key(report_id),
    }
    body = storage.s3.get_object(Bucket=storage.bucket, Key=stored.s3_key)["Body"].read()
    assert body == BODY
    assert hashlib.sha256(body).hexdigest() == stored.sha256


def test_a_second_record_with_the_same_id_is_refused_and_the_first_is_kept(storage, report_ids):
    report_id = new_report_id()
    report_ids.append(report_id)
    stored = storage.put_report_body(report_id, BODY)
    storage.create_record(report_id, stored, "2026-12-07T10:00:00.000Z")

    with pytest.raises(RecordExistsError):
        storage.create_record(report_id, stored, "2026-12-07T11:00:00.000Z")

    assert storage.get_record(report_id)["created_at"] == "2026-12-07T10:00:00.000Z"


def test_a_missing_report_reads_as_none(storage):
    assert storage.get_record(new_report_id()) is None


def test_status_query_returns_newest_first(storage, report_ids):
    older, newer = new_report_id(), new_report_id()
    report_ids.extend([older, newer])
    for report_id, created_at in (
        (older, "2999-01-01T00:00:00.001Z"),
        (newer, "2999-01-01T00:00:00.002Z"),
    ):
        stored = storage.put_report_body(report_id, BODY)
        storage.create_record(report_id, stored, created_at)

    listed = storage.list_by_status(STATUS_PENDING, limit=2)

    assert [record["job_id"] for record in listed] == [newer, older]
