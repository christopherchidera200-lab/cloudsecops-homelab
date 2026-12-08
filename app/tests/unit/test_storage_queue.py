import boto3
import pytest
from botocore.stub import Stubber

from labops.config import Settings
from labops.storage import Storage, StorageError, StoredReport

BUCKET = "labops-artifacts"
TABLE = "labops-jobs"
QUEUE_URL = "http://localhost:4566/000000000000/labops-jobs"
REPORT_ID = "0123456789abcdef0123456789abcdef"
KEY = f"reports/{REPORT_ID}.json"
CREATED = "2026-12-08T10:00:00.000Z"
LATER = "2026-12-08T10:00:01.000Z"
DIGEST = "ab" * 32
STORED = StoredReport(s3_key=KEY, sha256=DIGEST, size_bytes=35)


def make_clients():
    common = {"endpoint_url": "http://127.0.0.1:4566", "region_name": "us-east-1"}
    return (
        boto3.client("s3", **common),
        boto3.client("dynamodb", **common),
        boto3.client("sqs", **common),
    )


@pytest.fixture
def parts():
    """A Storage wired to stubbed DynamoDB and SQS clients, plus their stubbers."""
    s3, dynamodb, sqs = make_clients()
    with Stubber(dynamodb) as dynamodb_stub, Stubber(sqs) as sqs_stub:
        storage = Storage(s3, dynamodb, BUCKET, TABLE, sqs=sqs, queue_url=QUEUE_URL)
        yield storage, dynamodb_stub, sqs_stub
        dynamodb_stub.assert_no_pending_responses()
        sqs_stub.assert_no_pending_responses()


class TestQueueClient:
    def test_the_queue_client_uses_the_checked_endpoint_and_short_timeouts(self, valid_env):
        storage = Storage.from_settings(Settings.from_env(valid_env))
        client = storage.sqs
        assert client.meta.endpoint_url == "http://127.0.0.1:4566"
        assert client.meta.region_name == "us-east-1"
        assert client.meta.config.connect_timeout == 2
        assert client.meta.config.read_timeout == 5
        assert client.meta.config.retries["total_max_attempts"] == 2
        assert storage.queue_url == "http://localhost:4566/000000000000/labops-jobs"

    def test_environment_variables_cannot_redirect_the_queue_client(self, valid_env, monkeypatch):
        for name in ("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_SQS"):
            monkeypatch.setenv(name, "https://example.invalid")
        storage = Storage.from_settings(Settings.from_env(valid_env))
        assert storage.sqs.meta.endpoint_url == "http://127.0.0.1:4566"


class TestSendReportId:
    def test_sends_the_id_and_nothing_else(self, parts):
        storage, _, sqs_stub = parts
        sqs_stub.add_response(
            "send_message",
            {"MessageId": "00000000-0000-0000-0000-000000000000"},
            expected_params={
                "QueueUrl": QUEUE_URL,
                "MessageBody": '{"report_id":"' + REPORT_ID + '"}',
            },
        )
        storage.send_report_id(REPORT_ID)

    def test_failure_names_the_operation_and_code_only(self, parts):
        storage, _, sqs_stub = parts
        sqs_stub.add_client_error(
            "send_message", service_error_code="AWS.SimpleQueueService.NonExistentQueue"
        )
        with pytest.raises(StorageError) as exc:
            storage.send_report_id(REPORT_ID)
        assert str(exc.value) == (
            "sqs send_message failed: AWS.SimpleQueueService.NonExistentQueue"
        )

    def test_an_invalid_id_never_reaches_the_queue(self, parts):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.send_report_id("../escape")

    def test_a_storage_without_a_queue_client_fails_cleanly(self):
        s3, dynamodb, _ = make_clients()
        storage = Storage(s3, dynamodb, BUCKET, TABLE)
        with pytest.raises(StorageError) as exc:
            storage.send_report_id(REPORT_ID)
        assert str(exc.value) == "sqs send_message failed: NotConfigured"


class TestMarkFailed:
    def test_rewrites_the_record_only_while_it_is_pending(self, parts):
        storage, dynamodb_stub, _ = parts
        dynamodb_stub.add_response(
            "put_item",
            {},
            expected_params={
                "TableName": TABLE,
                "Item": {
                    "job_id": {"S": REPORT_ID},
                    "status": {"S": "FAILED"},
                    "created_at": {"S": CREATED},
                    "updated_at": {"S": LATER},
                    "sha256": {"S": DIGEST},
                    "size_bytes": {"N": "35"},
                    "s3_key": {"S": KEY},
                    "error_code": {"S": "ENQUEUE_FAILED"},
                },
                "ConditionExpression": "attribute_exists(job_id) AND #s = :pending",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": {":pending": {"S": "PENDING"}},
            },
        )
        storage.mark_failed(REPORT_ID, STORED, CREATED, LATER, "ENQUEUE_FAILED")

    def test_a_record_that_is_no_longer_pending_is_left_alone(self, parts):
        storage, dynamodb_stub, _ = parts
        dynamodb_stub.add_client_error(
            "put_item", service_error_code="ConditionalCheckFailedException"
        )
        with pytest.raises(StorageError) as exc:
            storage.mark_failed(REPORT_ID, STORED, CREATED, LATER, "ENQUEUE_FAILED")
        assert str(exc.value) == "dynamodb put_item failed: ConditionalCheckFailedException"

    @pytest.mark.parametrize(
        "error_code",
        ["", "enqueue_failed", "ENQUEUE FAILED", "ENQUEUE-FAILED", "A" * 41, "ENQUEUE\n"],
    )
    def test_an_invalid_error_code_never_reaches_dynamodb(self, parts, error_code):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.mark_failed(REPORT_ID, STORED, CREATED, LATER, error_code)

    def test_an_invalid_id_never_reaches_dynamodb(self, parts):
        storage, _, _ = parts
        with pytest.raises(ValueError):
            storage.mark_failed("not-an-id", STORED, CREATED, LATER, "ENQUEUE_FAILED")
