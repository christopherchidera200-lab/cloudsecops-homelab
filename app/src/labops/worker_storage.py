"""Worker-side storage calls: report bodies, record state changes and the queue.

WorkerStorage extends Storage, so the API's code is untouched. The queue client has a
longer read timeout because the worker long-polls. As everywhere in this package, error
messages carry the operation and an error code only, never a body or a record value.
"""

from dataclasses import dataclass
from typing import Any, Self

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from labops.config import EmulatorSettings
from labops.storage import (
    _BASE_CONFIG,
    _S3_CONFIG,
    ERROR_CODE_PATTERN,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_PROCESSED,
    Storage,
    StorageError,
    _error_code,
    _fail,
    _require_id,
    report_key,
)

# A long poll waits up to 20 s for a message, so the read timeout must be longer.
SQS_LONG_POLL_READ_TIMEOUT = 25
MAX_WAIT_SECONDS = 20
MAX_RECEIVE = 10
MAX_DEFER_SECONDS = 900
MAX_SUMMARY_CHARS = 2000
# Without s3:ListBucket a missing object and a forbidden one look alike, so both count
# as "the report is unavailable".
UNAVAILABLE_CODES = frozenset({"NoSuchKey", "AccessDenied"})


class ReportUnavailableError(StorageError):
    """The report object is missing or cannot be read."""


class RecordNotPendingError(StorageError):
    """The record is no longer PENDING, so nothing was changed."""


@dataclass(frozen=True)
class QueueMessage:
    """One message from the work queue. The receipt handle is opaque: never parse it."""

    body: str
    receipt_handle: str


class WorkerStorage(Storage):
    """Everything the worker needs from S3, DynamoDB and SQS."""

    @classmethod
    def from_worker_settings(cls, settings: EmulatorSettings) -> Self:
        """Build the clients with the checked endpoint passed explicitly."""
        common = {
            "endpoint_url": settings.aws_endpoint_url,
            "region_name": settings.aws_region,
        }
        queue_config = _BASE_CONFIG.merge(Config(read_timeout=SQS_LONG_POLL_READ_TIMEOUT))
        return cls(
            s3=boto3.client("s3", config=_S3_CONFIG, **common),
            dynamodb=boto3.client("dynamodb", config=_BASE_CONFIG, **common),
            bucket=settings.s3_bucket,
            table=settings.dynamodb_table,
            sqs=boto3.client("sqs", config=queue_config, **common),
            queue_url=settings.sqs_queue_url,
        )

    def _queue(self) -> Any:
        if self.sqs is None:
            raise StorageError("sqs call failed: NotConfigured")
        return self.sqs

    def get_report_body(self, report_id: str, max_bytes: int) -> bytes:
        """Read the report object, but never more than max_bytes + 1 bytes.

        The caller passes the size on record. One byte more than that means the object
        is not the one that was stored, and the checksum comparison will say so.
        """
        key = report_key(report_id)
        if max_bytes < 0:
            raise ValueError("max_bytes must not be negative")
        try:
            response = self.s3.get_object(Bucket=self.bucket, Key=key)
            return response["Body"].read(max_bytes + 1)
        except ClientError as exc:
            code = _error_code(exc)
            if code in UNAVAILABLE_CODES:
                raise ReportUnavailableError(f"s3 get_object failed: {code}") from None
            raise _fail("s3 get_object", exc) from None
        except BotoCoreError as exc:
            raise _fail("s3 get_object", exc) from None

    def finish_record(
        self,
        report_id: str,
        status: str,
        now: str,
        *,
        summary: str | None = None,
        error_code: str | None = None,
    ) -> None:
        """Move a record from PENDING to PROCESSED (with a summary) or FAILED (with a code).

        The write is conditional on the record still being PENDING, so a message that is
        delivered twice cannot overwrite a result.
        """
        _require_id(report_id)
        if status == STATUS_PROCESSED:
            if summary is None or error_code is not None or len(summary) > MAX_SUMMARY_CHARS:
                raise ValueError("a processed record needs a summary and no error code")
        elif status == STATUS_FAILED:
            if error_code is None or summary is not None:
                raise ValueError("a failed record needs an error code and no summary")
            if not ERROR_CODE_PATTERN.fullmatch(error_code):
                raise ValueError("invalid error code")
        else:
            raise ValueError("status must be PROCESSED or FAILED")
        names = {"#s": "status", "#u": "updated_at"}
        values: dict[str, Any] = {
            ":new": {"S": status},
            ":now": {"S": now},
            ":pending": {"S": STATUS_PENDING},
        }
        assignments = ["#s = :new", "#u = :now"]
        if summary is not None:
            names["#m"] = "summary"
            values[":m"] = {"S": summary}
            assignments.append("#m = :m")
        if error_code is not None:
            names["#e"] = "error_code"
            values[":e"] = {"S": error_code}
            assignments.append("#e = :e")
        try:
            self.dynamodb.update_item(
                TableName=self.table,
                Key={"job_id": {"S": report_id}},
                UpdateExpression="SET " + ", ".join(assignments),
                ConditionExpression="#s = :pending",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
        except ClientError as exc:
            if _error_code(exc) == "ConditionalCheckFailedException":
                raise RecordNotPendingError("record is no longer pending") from None
            raise _fail("dynamodb update_item", exc) from None
        except BotoCoreError as exc:
            raise _fail("dynamodb update_item", exc) from None

    def receive_messages(self, wait_seconds: int, max_messages: int = 1) -> list[QueueMessage]:
        """Long-poll the work queue for up to wait_seconds."""
        if not 0 <= wait_seconds <= MAX_WAIT_SECONDS:
            raise ValueError("wait_seconds out of range")
        if not 1 <= max_messages <= MAX_RECEIVE:
            raise ValueError("max_messages out of range")
        queue = self._queue()
        try:
            response = queue.receive_message(
                QueueUrl=self.queue_url,
                MaxNumberOfMessages=max_messages,
                WaitTimeSeconds=wait_seconds,
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail("sqs receive_message", exc) from None
        return [
            QueueMessage(body=message["Body"], receipt_handle=message["ReceiptHandle"])
            for message in response.get("Messages", [])
        ]

    def delete_message(self, receipt_handle: str) -> None:
        """Remove a message from the queue for good."""
        queue = self._queue()
        try:
            queue.delete_message(QueueUrl=self.queue_url, ReceiptHandle=receipt_handle)
        except (BotoCoreError, ClientError) as exc:
            raise _fail("sqs delete_message", exc) from None

    def defer_message(self, receipt_handle: str, seconds: int) -> None:
        """Hide a message for `seconds` more seconds, then let SQS deliver it again."""
        if not 0 <= seconds <= MAX_DEFER_SECONDS:
            raise ValueError("seconds out of range")
        queue = self._queue()
        try:
            queue.change_message_visibility(
                QueueUrl=self.queue_url,
                ReceiptHandle=receipt_handle,
                VisibilityTimeout=seconds,
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail("sqs change_message_visibility", exc) from None
