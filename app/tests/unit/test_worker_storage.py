import io

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber

from labops.config import WorkerSettings
from labops.storage import Storage, StorageError
from labops.worker_storage import (
    QueueMessage,
    RecordNotPendingError,
    ReportUnavailableError,
    WorkerStorage,
)

BUCKET = "labops-artifacts"
TABLE = "labops-jobs"
QUEUE_URL = "http://localhost:4566/000000000000/labops-jobs"
REPORT_ID = "0123456789abcdef0123456789abcdef"
KEY = f"reports/{REPORT_ID}.json"
NOW = "2026-12-09T10:00:05.000Z"
SUMMARY = '{"scanner":"s","total":0,"by_severity":{"critical":0,"high":0,"medium":0,"low":0}}'


def stream(data):
    return StreamingBody(io.BytesIO(data), len(data))


@pytest.fixture
def parts():
    """A WorkerStorage wired to stubbed S3, DynamoDB and SQS clients."""
    common = {"endpoint_url": "http://127.0.0.1:4566", "region_name": "us-east-1"}
    s3 = boto3.client("s3", **common)
    dynamodb = boto3.client("dynamodb", **common)
    sqs = boto3.client("sqs", **common)
    with Stubber(s3) as s3_stub, Stubber(dynamodb) as dynamodb_stub, Stubber(sqs) as sqs_stub:
        storage = WorkerStorage(s3, dynamodb, BUCKET, TABLE, sqs=sqs, queue_url=QUEUE_URL)
        yield storage, s3_stub, dynamodb_stub, sqs_stub
        for stub in (s3_stub, dynamodb_stub, sqs_stub):
            stub.assert_no_pending_responses()


@pytest.fixture
def worker_env(valid_env):
    env = dict(valid_env)
    del env["LABOPS_API_KEY"]
    return env


class TestClientFactory:
    def test_the_clients_use_the_checked_endpoint(self, worker_env):
        storage = WorkerStorage.from_worker_settings(WorkerSettings.from_env(worker_env))
        assert isinstance(storage, WorkerStorage)
        assert isinstance(storage, Storage)
        for client in (storage.s3, storage.dynamodb, storage.sqs):
            assert client.meta.endpoint_url == "http://127.0.0.1:4566"
            assert client.meta.region_name == "us-east-1"
        assert storage.bucket == "labops-artifacts"
        assert storage.table == "labops-jobs"
        assert storage.queue_url == "http://localhost:4566/000000000000/labops-jobs"

    def test_only_the_queue_client_waits_long_for_a_reply(self, worker_env):
        storage = WorkerStorage.from_worker_settings(WorkerSettings.from_env(worker_env))
        assert storage.sqs.meta.config.read_timeout == 25
        assert storage.sqs.meta.config.connect_timeout == 2
        assert storage.s3.meta.config.read_timeout == 5
        assert storage.dynamodb.meta.config.read_timeout == 5
        assert storage.s3.meta.config.s3["addressing_style"] == "path"

    def test_environment_variables_cannot_redirect_a_client(self, worker_env, monkeypatch):
        for name in (
            "AWS_ENDPOINT_URL",
            "AWS_ENDPOINT_URL_S3",
            "AWS_ENDPOINT_URL_DYNAMODB",
            "AWS_ENDPOINT_URL_SQS",
        ):
            monkeypatch.setenv(name, "https://example.invalid")
        storage = WorkerStorage.from_worker_settings(WorkerSettings.from_env(worker_env))
        for client in (storage.s3, storage.dynamodb, storage.sqs):
            assert client.meta.endpoint_url == "http://127.0.0.1:4566"


class TestGetReportBody:
    def test_returns_the_object_bytes(self, parts):
        storage, s3_stub, _, _ = parts
        s3_stub.add_response(
            "get_object",
            {"Body": stream(b'{"a":1}')},
            expected_params={"Bucket": BUCKET, "Key": KEY},
        )
        assert storage.get_report_body(REPORT_ID, 7) == b'{"a":1}'

    def test_never_reads_more_than_one_byte_past_the_recorded_size(self, parts):
        storage, s3_stub, _, _ = parts
        s3_stub.add_response("get_object", {"Body": stream(b"0123456789")})
        assert storage.get_report_body(REPORT_ID, 4) == b"01234"

    @pytest.mark.parametrize("code", ["NoSuchKey", "AccessDenied"])
    def test_a_missing_or_forbidden_object_is_unavailable(self, parts, code):
        storage, s3_stub, _, _ = parts
        s3_stub.add_client_error("get_object", service_error_code=code)
        with pytest.raises(ReportUnavailableError) as exc:
            storage.get_report_body(REPORT_ID, 10)
        assert str(exc.value) == f"s3 get_object failed: {code}"

    def test_any_other_failure_is_a_plain_storage_error(self, parts):
        storage, s3_stub, _, _ = parts
        s3_stub.add_client_error("get_object", service_error_code="InternalError")
        with pytest.raises(StorageError) as exc:
            storage.get_report_body(REPORT_ID, 10)
        assert not isinstance(exc.value, ReportUnavailableError)
        assert str(exc.value) == "s3 get_object failed: InternalError"

    def test_an_invalid_id_never_reaches_s3(self, parts):
        storage, _, _, _ = parts
        with pytest.raises(ValueError):
            storage.get_report_body("../escape", 10)

    def test_a_negative_limit_is_refused(self, parts):
        storage, _, _, _ = parts
        with pytest.raises(ValueError):
            storage.get_report_body(REPORT_ID, -1)


class TestFinishRecord:
    def test_marks_a_record_processed_with_its_summary(self, parts):
        storage, _, dynamodb_stub, _ = parts
        dynamodb_stub.add_response(
            "update_item",
            {},
            expected_params={
                "TableName": TABLE,
                "Key": {"job_id": {"S": REPORT_ID}},
                "UpdateExpression": "SET #s = :new, #u = :now, #m = :m",
                "ConditionExpression": "#s = :pending",
                "ExpressionAttributeNames": {
                    "#s": "status",
                    "#u": "updated_at",
                    "#m": "summary",
                },
                "ExpressionAttributeValues": {
                    ":new": {"S": "PROCESSED"},
                    ":now": {"S": NOW},
                    ":pending": {"S": "PENDING"},
                    ":m": {"S": SUMMARY},
                },
            },
        )
        storage.finish_record(REPORT_ID, "PROCESSED", NOW, summary=SUMMARY)

    def test_marks_a_record_failed_with_its_error_code(self, parts):
        storage, _, dynamodb_stub, _ = parts
        dynamodb_stub.add_response(
            "update_item",
            {},
            expected_params={
                "TableName": TABLE,
                "Key": {"job_id": {"S": REPORT_ID}},
                "UpdateExpression": "SET #s = :new, #u = :now, #e = :e",
                "ConditionExpression": "#s = :pending",
                "ExpressionAttributeNames": {
                    "#s": "status",
                    "#u": "updated_at",
                    "#e": "error_code",
                },
                "ExpressionAttributeValues": {
                    ":new": {"S": "FAILED"},
                    ":now": {"S": NOW},
                    ":pending": {"S": "PENDING"},
                    ":e": {"S": "INVALID_FINDINGS"},
                },
            },
        )
        storage.finish_record(REPORT_ID, "FAILED", NOW, error_code="INVALID_FINDINGS")

    def test_a_record_that_is_no_longer_pending_is_reported_and_left_alone(self, parts):
        storage, _, dynamodb_stub, _ = parts
        dynamodb_stub.add_client_error(
            "update_item", service_error_code="ConditionalCheckFailedException"
        )
        with pytest.raises(RecordNotPendingError):
            storage.finish_record(REPORT_ID, "PROCESSED", NOW, summary=SUMMARY)

    def test_another_failure_is_a_plain_storage_error(self, parts):
        storage, _, dynamodb_stub, _ = parts
        dynamodb_stub.add_client_error("update_item", service_error_code="ValidationException")
        with pytest.raises(StorageError) as exc:
            storage.finish_record(REPORT_ID, "PROCESSED", NOW, summary=SUMMARY)
        assert not isinstance(exc.value, RecordNotPendingError)
        assert str(exc.value) == "dynamodb update_item failed: ValidationException"

    @pytest.mark.parametrize(
        ("status", "kwargs"),
        [
            ("PROCESSED", {}),
            ("PROCESSED", {"summary": SUMMARY, "error_code": "INVALID_REPORT"}),
            ("PROCESSED", {"summary": "x" * 2001}),
            ("FAILED", {}),
            ("FAILED", {"error_code": "INVALID_REPORT", "summary": SUMMARY}),
            ("FAILED", {"error_code": "invalid_report"}),
            ("FAILED", {"error_code": "NOT A CODE"}),
            ("FAILED", {"error_code": "A" * 41}),
            ("PENDING", {"summary": SUMMARY}),
            ("DONE", {"summary": SUMMARY}),
        ],
    )
    def test_an_inconsistent_request_never_reaches_dynamodb(self, parts, status, kwargs):
        storage, _, _, _ = parts
        with pytest.raises(ValueError):
            storage.finish_record(REPORT_ID, status, NOW, **kwargs)

    def test_an_invalid_id_never_reaches_dynamodb(self, parts):
        storage, _, _, _ = parts
        with pytest.raises(ValueError):
            storage.finish_record("not-an-id", "PROCESSED", NOW, summary=SUMMARY)


class TestQueue:
    def test_receives_messages_as_plain_values(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_response(
            "receive_message",
            {
                "Messages": [
                    {"MessageId": "m1", "ReceiptHandle": "rh-1", "Body": '{"report_id":"x"}'}
                ]
            },
            expected_params={
                "QueueUrl": QUEUE_URL,
                "MaxNumberOfMessages": 1,
                "WaitTimeSeconds": 20,
            },
        )
        assert storage.receive_messages(20) == [
            QueueMessage(body='{"report_id":"x"}', receipt_handle="rh-1")
        ]

    def test_an_empty_queue_gives_an_empty_list(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_response("receive_message", {})
        assert storage.receive_messages(1, max_messages=5) == []

    def test_a_receive_failure_names_the_operation_and_code_only(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_client_error("receive_message", service_error_code="ServiceUnavailable")
        with pytest.raises(StorageError) as exc:
            storage.receive_messages(1)
        assert str(exc.value) == "sqs receive_message failed: ServiceUnavailable"

    @pytest.mark.parametrize(("wait", "count"), [(-1, 1), (21, 1), (1, 0), (1, 11)])
    def test_out_of_range_receive_arguments_are_refused(self, parts, wait, count):
        storage, _, _, _ = parts
        with pytest.raises(ValueError):
            storage.receive_messages(wait, max_messages=count)

    def test_deletes_a_message_by_receipt_handle(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_response(
            "delete_message",
            {},
            expected_params={"QueueUrl": QUEUE_URL, "ReceiptHandle": "rh-1"},
        )
        storage.delete_message("rh-1")

    def test_a_delete_failure_names_the_operation_and_code_only(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_client_error("delete_message", service_error_code="ReceiptHandleIsInvalid")
        with pytest.raises(StorageError) as exc:
            storage.delete_message("rh-1")
        assert str(exc.value) == "sqs delete_message failed: ReceiptHandleIsInvalid"

    def test_defers_a_message(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_response(
            "change_message_visibility",
            {},
            expected_params={
                "QueueUrl": QUEUE_URL,
                "ReceiptHandle": "rh-1",
                "VisibilityTimeout": 1,
            },
        )
        storage.defer_message("rh-1", 1)

    @pytest.mark.parametrize("seconds", [-1, 901])
    def test_an_out_of_range_delay_is_refused(self, parts, seconds):
        storage, _, _, _ = parts
        with pytest.raises(ValueError):
            storage.defer_message("rh-1", seconds)

    def test_a_defer_failure_names_the_operation_and_code_only(self, parts):
        storage, _, _, sqs_stub = parts
        sqs_stub.add_client_error(
            "change_message_visibility", service_error_code="MessageNotInflight"
        )
        with pytest.raises(StorageError) as exc:
            storage.defer_message("rh-1", 1)
        assert str(exc.value) == "sqs change_message_visibility failed: MessageNotInflight"

    def test_a_storage_without_a_queue_client_fails_cleanly(self):
        common = {"endpoint_url": "http://127.0.0.1:4566", "region_name": "us-east-1"}
        storage = WorkerStorage(
            boto3.client("s3", **common), boto3.client("dynamodb", **common), BUCKET, TABLE
        )
        for call in (
            lambda: storage.receive_messages(1),
            lambda: storage.delete_message("rh-1"),
            lambda: storage.defer_message("rh-1", 1),
        ):
            with pytest.raises(StorageError) as exc:
                call()
            assert str(exc.value) == "sqs call failed: NotConfigured"
