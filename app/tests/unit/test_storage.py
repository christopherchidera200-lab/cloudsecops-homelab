import hashlib
import re

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber

from labops.config import Settings
from labops.storage import (
    MAX_LIST_LIMIT,
    READINESS_ID,
    RecordExistsError,
    Storage,
    StorageError,
    StoredReport,
    is_valid_report_id,
    new_report_id,
    report_key,
    utc_now,
)

BUCKET = "labops-artifacts"
TABLE = "labops-jobs"
REPORT_ID = "0123456789abcdef0123456789abcdef"
KEY = f"reports/{REPORT_ID}.json"
NOW = "2026-12-07T10:00:00.000Z"
BODY = b'{"scanner": "demo", "findings": []}'
DIGEST = hashlib.sha256(BODY).hexdigest()
STORED = StoredReport(s3_key=KEY, sha256=DIGEST, size_bytes=len(BODY))


@pytest.fixture
def parts():
    """A Storage wired to stubbed clients, plus the two stubbers."""
    common = {"endpoint_url": "http://127.0.0.1:4566", "region_name": "us-east-1"}
    s3 = boto3.client("s3", **common)
    dynamodb = boto3.client("dynamodb", **common)
    with Stubber(s3) as s3_stub, Stubber(dynamodb) as dynamodb_stub:
        yield Storage(s3, dynamodb, BUCKET, TABLE), s3_stub, dynamodb_stub
        s3_stub.assert_no_pending_responses()
        dynamodb_stub.assert_no_pending_responses()


class TestReportIds:
    def test_new_report_ids_are_valid_and_unique(self):
        ids = {new_report_id() for _ in range(50)}
        assert len(ids) == 50
        assert all(is_valid_report_id(i) for i in ids)

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "abc",
            REPORT_ID.upper(),
            REPORT_ID[:-1],
            REPORT_ID + "0",
            REPORT_ID + "\n",
            "../" + REPORT_ID[3:],
            "g" * 32,
            None,
            123,
        ],
    )
    def test_invalid_ids_are_refused(self, value):
        assert not is_valid_report_id(value)

    def test_report_key_shape(self):
        assert report_key(REPORT_ID) == KEY

    def test_report_key_refuses_an_invalid_id(self):
        with pytest.raises(ValueError):
            report_key("../../etc/passwd")

    def test_utc_now_is_fixed_width_and_sortable(self):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", utc_now())


class TestClientFactory:
    def test_clients_use_the_checked_endpoint_and_short_timeouts(self, valid_env):
        storage = Storage.from_settings(Settings.from_env(valid_env))
        for client in (storage.s3, storage.dynamodb):
            assert client.meta.endpoint_url == "http://127.0.0.1:4566"
            assert client.meta.region_name == "us-east-1"
            assert client.meta.config.connect_timeout == 2
            assert client.meta.config.read_timeout == 5
            assert client.meta.config.retries["total_max_attempts"] == 2
        assert storage.s3.meta.config.s3["addressing_style"] == "path"
        assert storage.bucket == "labops-artifacts"
        assert storage.table == "labops-jobs"

    def test_environment_endpoint_variables_cannot_redirect_a_client(self, valid_env, monkeypatch):
        for name in ("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_S3", "AWS_ENDPOINT_URL_DYNAMODB"):
            monkeypatch.setenv(name, "https://example.invalid")
        storage = Storage.from_settings(Settings.from_env(valid_env))
        assert storage.s3.meta.endpoint_url == "http://127.0.0.1:4566"
        assert storage.dynamodb.meta.endpoint_url == "http://127.0.0.1:4566"


class TestPutReportBody:
    def test_stores_the_body_under_a_generated_key(self, parts):
        storage, s3_stub, _ = parts
        s3_stub.add_response(
            "put_object",
            {},
            expected_params={
                "Bucket": BUCKET,
                "Key": KEY,
                "Body": BODY,
                "ContentType": "application/json",
            },
        )
        assert storage.put_report_body(REPORT_ID, BODY) == STORED

    def test_failure_names_the_operation_and_code_only(self, parts):
        storage, s3_stub, _ = parts
        s3_stub.add_client_error("put_object", service_error_code="AccessDenied")
        with pytest.raises(StorageError) as exc:
            storage.put_report_body(REPORT_ID, BODY)
        assert str(exc.value) == "s3 put_object failed: AccessDenied"
        assert "scanner" not in str(exc.value)

    def test_an_invalid_id_never_reaches_s3(self, parts):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.put_report_body("../escape", BODY)


class TestCreateRecord:
    def test_creates_a_pending_record_once(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response(
            "put_item",
            {},
            expected_params={
                "TableName": TABLE,
                "Item": {
                    "job_id": {"S": REPORT_ID},
                    "status": {"S": "PENDING"},
                    "created_at": {"S": NOW},
                    "updated_at": {"S": NOW},
                    "sha256": {"S": DIGEST},
                    "size_bytes": {"N": str(len(BODY))},
                    "s3_key": {"S": KEY},
                },
                "ConditionExpression": "attribute_not_exists(job_id)",
            },
        )
        storage.create_record(REPORT_ID, STORED, NOW)

    def test_an_existing_id_raises_record_exists(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_client_error(
            "put_item", service_error_code="ConditionalCheckFailedException"
        )
        with pytest.raises(RecordExistsError):
            storage.create_record(REPORT_ID, STORED, NOW)

    def test_another_failure_is_a_plain_storage_error(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_client_error("put_item", service_error_code="ValidationException")
        with pytest.raises(StorageError) as exc:
            storage.create_record(REPORT_ID, STORED, NOW)
        assert not isinstance(exc.value, RecordExistsError)
        assert str(exc.value) == "dynamodb put_item failed: ValidationException"

    def test_an_invalid_id_never_reaches_dynamodb(self, parts):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.create_record("not-an-id", STORED, NOW)


class TestGetRecord:
    def test_returns_a_plain_dict(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response(
            "get_item",
            {
                "Item": {
                    "job_id": {"S": REPORT_ID},
                    "status": {"S": "PENDING"},
                    "size_bytes": {"N": "35"},
                }
            },
            expected_params={"TableName": TABLE, "Key": {"job_id": {"S": REPORT_ID}}},
        )
        assert storage.get_record(REPORT_ID) == {
            "job_id": REPORT_ID,
            "status": "PENDING",
            "size_bytes": 35,
        }

    def test_returns_none_when_there_is_no_such_report(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response("get_item", {})
        assert storage.get_record(REPORT_ID) is None

    def test_refuses_an_attribute_type_it_does_not_use(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response("get_item", {"Item": {"flag": {"BOOL": True}}})
        with pytest.raises(StorageError):
            storage.get_record(REPORT_ID)

    def test_refuses_a_fractional_number(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response("get_item", {"Item": {"size_bytes": {"N": "1.5"}}})
        with pytest.raises(StorageError):
            storage.get_record(REPORT_ID)

    def test_failure_names_the_operation_and_code_only(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_client_error("get_item", service_error_code="ResourceNotFoundException")
        with pytest.raises(StorageError) as exc:
            storage.get_record(REPORT_ID)
        assert str(exc.value) == "dynamodb get_item failed: ResourceNotFoundException"

    def test_an_invalid_id_never_reaches_dynamodb(self, parts):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.get_record("abc")


class TestListByStatus:
    def test_queries_the_index_newest_first(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response(
            "query",
            {"Items": [{"job_id": {"S": "b"}}, {"job_id": {"S": "a"}}]},
            expected_params={
                "TableName": TABLE,
                "IndexName": "status-index",
                "KeyConditionExpression": "#s = :s",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": {":s": {"S": "PENDING"}},
                "ScanIndexForward": False,
                "Limit": 25,
            },
        )
        assert storage.list_by_status("PENDING") == [{"job_id": "b"}, {"job_id": "a"}]

    @pytest.mark.parametrize("status", ["", "pending", "PENDING OR 1=1", "DONE", "PENDING\n"])
    def test_unknown_statuses_are_refused(self, parts, status):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.list_by_status(status)

    @pytest.mark.parametrize("limit", [0, -1, MAX_LIST_LIMIT + 1])
    def test_limits_out_of_range_are_refused(self, parts, limit):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.list_by_status("PENDING", limit)

    def test_failure_names_the_operation_and_code_only(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_client_error("query", service_error_code="ValidationException")
        with pytest.raises(StorageError) as exc:
            storage.list_by_status("FAILED")
        assert str(exc.value) == "dynamodb query failed: ValidationException"


class TestPing:
    def test_reads_the_readiness_id_and_nothing_else(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_response(
            "get_item",
            {},
            expected_params={"TableName": TABLE, "Key": {"job_id": {"S": READINESS_ID}}},
        )
        storage.ping()

    def test_a_service_error_becomes_a_storage_error(self, parts):
        storage, _, dynamodb_stub = parts
        dynamodb_stub.add_client_error("get_item", service_error_code="ResourceNotFoundException")
        with pytest.raises(StorageError):
            storage.ping()

    def test_an_unreachable_endpoint_becomes_a_storage_error(self, parts, monkeypatch):
        storage, _, _ = parts

        def unreachable(**_kwargs):
            raise EndpointConnectionError(endpoint_url="http://127.0.0.1:4566")

        monkeypatch.setattr(storage.dynamodb, "get_item", unreachable)
        with pytest.raises(StorageError) as exc:
            storage.ping()
        assert str(exc.value) == "dynamodb get_item failed: EndpointConnectionError"
