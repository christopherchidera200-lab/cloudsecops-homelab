"""Data layer: S3 report bodies and DynamoDB job records.

Every client is built with the endpoint that the startup guard already checked, passed
explicitly so that no AWS_ENDPOINT_URL environment variable can redirect it. Nothing a
caller sends ever becomes part of an S3 key or a table key: report ids are generated
here and checked against a strict pattern before every use. Error messages carry the
operation and an error code only, never a request body or a record value.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from labops.config import Settings

STATUS_PENDING = "PENDING"
STATUS_PROCESSED = "PROCESSED"
STATUS_FAILED = "FAILED"
STATUSES = frozenset({STATUS_PENDING, STATUS_PROCESSED, STATUS_FAILED})

REPORT_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
# A valid id that uuid4 can never produce (its version bits are never all zero).
READINESS_ID = "0" * 32
STATUS_INDEX = "status-index"
MAX_LIST_LIMIT = 100
ERROR_CODE_PATTERN = re.compile(r"[A-Z_]{1,40}")

# Short timeouts and one retry (two attempts in total), so a stuck endpoint fails a
# request in seconds instead of hanging it.
_BASE_CONFIG = Config(
    connect_timeout=2,
    read_timeout=5,
    retries={"max_attempts": 1, "mode": "standard"},
)
# The emulator is reached by name (localhost, floci), so bucket names must stay in the
# path: virtual-hosted addressing would need DNS entries for "<bucket>.<host>".
_S3_CONFIG = _BASE_CONFIG.merge(Config(s3={"addressing_style": "path"}))


class StorageError(Exception):
    """A storage call failed. The message holds the operation and an error code only."""


class RecordExistsError(StorageError):
    """A record with this report id already exists."""


@dataclass(frozen=True)
class StoredReport:
    """What was written to S3 for one report."""

    s3_key: str
    sha256: str
    size_bytes: int


def new_report_id() -> str:
    """Return a fresh random report id: 32 lowercase hexadecimal characters."""
    return uuid.uuid4().hex


def is_valid_report_id(value: object) -> bool:
    """True only for a string of exactly 32 lowercase hexadecimal characters."""
    return isinstance(value, str) and REPORT_ID_PATTERN.fullmatch(value) is not None


def report_key(report_id: str) -> str:
    """Return the S3 key for a report id. Raises ValueError for an invalid id."""
    _require_id(report_id)
    return f"reports/{report_id}.json"


def utc_now() -> str:
    """Return the current UTC time as a fixed-width, sortable ISO-8601 string."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _require_id(report_id: str) -> None:
    if not is_valid_report_id(report_id):
        raise ValueError("invalid report id")


def _error_code(exc: Exception) -> str:
    if isinstance(exc, ClientError):
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        return code if re.fullmatch(r"[A-Za-z0-9_.]{1,64}", code) else "Unknown"
    return type(exc).__name__


def _fail(operation: str, exc: Exception) -> StorageError:
    return StorageError(f"{operation} failed: {_error_code(exc)}")


def _decode(item: dict[str, Any]) -> dict[str, Any]:
    """Turn a DynamoDB item into a plain dict. Only strings and whole numbers are used."""
    record: dict[str, Any] = {}
    for name, value in item.items():
        if "S" in value:
            record[name] = value["S"]
        elif "N" in value and re.fullmatch(r"[0-9]{1,18}", str(value["N"])):
            record[name] = int(value["N"])
        else:
            raise StorageError("dynamodb returned an unsupported attribute")
    return record


class Storage:
    """S3 report bodies and DynamoDB job records for the labops application."""

    def __init__(
        self,
        s3: Any,
        dynamodb: Any,
        bucket: str,
        table: str,
        *,
        sqs: Any = None,
        queue_url: str = "",
    ) -> None:
        self.s3 = s3
        self.dynamodb = dynamodb
        self.bucket = bucket
        self.table = table
        self.sqs = sqs
        self.queue_url = queue_url

    @classmethod
    def from_settings(cls, settings: Settings) -> Storage:
        """Build both clients with the checked endpoint passed explicitly."""
        common = {
            "endpoint_url": settings.aws_endpoint_url,
            "region_name": settings.aws_region,
        }
        return cls(
            s3=boto3.client("s3", config=_S3_CONFIG, **common),
            dynamodb=boto3.client("dynamodb", config=_BASE_CONFIG, **common),
            bucket=settings.s3_bucket,
            table=settings.dynamodb_table,
            sqs=boto3.client("sqs", config=_BASE_CONFIG, **common),
            queue_url=settings.sqs_queue_url,
        )

    def put_report_body(self, report_id: str, body: bytes) -> StoredReport:
        """Store the raw report under a key built from the report id."""
        key = report_key(report_id)
        digest = hashlib.sha256(body).hexdigest()
        try:
            self.s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType="application/json",
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail("s3 put_object", exc) from None
        return StoredReport(s3_key=key, sha256=digest, size_bytes=len(body))

    def create_record(self, report_id: str, stored: StoredReport, now: str) -> None:
        """Create the PENDING record once. Raises RecordExistsError if the id is taken."""
        _require_id(report_id)
        item = {
            "job_id": {"S": report_id},
            "status": {"S": STATUS_PENDING},
            "created_at": {"S": now},
            "updated_at": {"S": now},
            "sha256": {"S": stored.sha256},
            "size_bytes": {"N": str(stored.size_bytes)},
            "s3_key": {"S": stored.s3_key},
        }
        try:
            self.dynamodb.put_item(
                TableName=self.table,
                Item=item,
                ConditionExpression="attribute_not_exists(job_id)",
            )
        except ClientError as exc:
            if _error_code(exc) == "ConditionalCheckFailedException":
                raise RecordExistsError("record already exists") from None
            raise _fail("dynamodb put_item", exc) from None
        except BotoCoreError as exc:
            raise _fail("dynamodb put_item", exc) from None

    def mark_failed(
        self,
        report_id: str,
        stored: StoredReport,
        created_at: str,
        now: str,
        error_code: str,
    ) -> None:
        """Rewrite a record as FAILED, but only while it is still PENDING.

        The API may put and get items but not update them, so this is a conditional
        PutItem that replaces the record it just created.
        """
        _require_id(report_id)
        if not ERROR_CODE_PATTERN.fullmatch(error_code):
            raise ValueError("invalid error code")
        item = {
            "job_id": {"S": report_id},
            "status": {"S": STATUS_FAILED},
            "created_at": {"S": created_at},
            "updated_at": {"S": now},
            "sha256": {"S": stored.sha256},
            "size_bytes": {"N": str(stored.size_bytes)},
            "s3_key": {"S": stored.s3_key},
            "error_code": {"S": error_code},
        }
        try:
            self.dynamodb.put_item(
                TableName=self.table,
                Item=item,
                ConditionExpression="attribute_exists(job_id) AND #s = :pending",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":pending": {"S": STATUS_PENDING}},
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail("dynamodb put_item", exc) from None

    def send_report_id(self, report_id: str) -> None:
        """Enqueue the report id for the worker. The message carries nothing else."""
        _require_id(report_id)
        if self.sqs is None:
            raise StorageError("sqs send_message failed: NotConfigured")
        body = json.dumps({"report_id": report_id}, separators=(",", ":"))
        try:
            self.sqs.send_message(QueueUrl=self.queue_url, MessageBody=body)
        except (BotoCoreError, ClientError) as exc:
            raise _fail("sqs send_message", exc) from None

    def get_record(self, report_id: str) -> dict[str, Any] | None:
        """Return the record as a plain dict, or None if there is no such report."""
        _require_id(report_id)
        try:
            response = self.dynamodb.get_item(
                TableName=self.table,
                Key={"job_id": {"S": report_id}},
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail("dynamodb get_item", exc) from None
        item = response.get("Item")
        return None if item is None else _decode(item)

    def list_by_status(self, status: str, limit: int = 25) -> list[dict[str, Any]]:
        """Return up to `limit` records with this status, newest first."""
        if status not in STATUSES:
            raise ValueError("unknown status")
        if not 1 <= limit <= MAX_LIST_LIMIT:
            raise ValueError("limit out of range")
        try:
            response = self.dynamodb.query(
                TableName=self.table,
                IndexName=STATUS_INDEX,
                KeyConditionExpression="#s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": {"S": status}},
                ScanIndexForward=False,
                Limit=limit,
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail("dynamodb query", exc) from None
        return [_decode(item) for item in response.get("Items", [])]

    def ping(self) -> None:
        """Readiness probe: one GetItem on an id that never exists. Needs only GetItem."""
        self.get_record(READINESS_ID)
