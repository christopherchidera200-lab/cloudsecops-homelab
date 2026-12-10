import json
from contextlib import suppress
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from labops.auth import require_api_key
from labops.storage import (
    Storage,
    StorageError,
    is_valid_report_id,
    new_report_id,
    utc_now,
)

MAX_BODY_BYTES = 262_144
MAX_CONTENT_LENGTH_DIGITS = 12
PUBLIC_FIELDS = (
    "status",
    "created_at",
    "updated_at",
    "size_bytes",
    "sha256",
    "error_code",
)
LIST_FIELDS = ("status", "created_at", "size_bytes")

# Every route here needs the API key. The key check runs before anything else.
router = APIRouter(dependencies=[Depends(require_api_key)])


class ReportEnvelope(BaseModel):
    """The cheap checks made at the edge. The worker validates the findings in detail."""

    model_config = ConfigDict(strict=True, extra="allow")

    scanner: str = Field(min_length=1, max_length=64)
    findings: list[Any]


def _summary_value(stored: Any) -> Any:
    """The worker stores the summary as a JSON object inside a string.

    It is returned as an object. Anything that is not such a string is returned as stored.
    """
    if isinstance(stored, str):
        try:
            parsed = json.loads(stored)
        except ValueError, RecursionError:
            return stored
        if isinstance(parsed, dict):
            return parsed
    return stored


def _require_json_content_type(request: Request) -> None:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(status_code=415, detail="unsupported media type")


async def _read_body(request: Request) -> bytes:
    """Read the body in pieces and stop as soon as it passes the size limit."""
    declared = request.headers.get("content-length")
    if declared is not None:
        if not (
            declared.isascii() and declared.isdigit() and len(declared) <= MAX_CONTENT_LENGTH_DIGITS
        ):
            raise HTTPException(status_code=400, detail="invalid request")
        if int(declared) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="payload too large")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="payload too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _reject_constant(_name: str) -> None:
    raise ValueError("NaN and Infinity are not valid JSON")


def _validate_report(body: bytes) -> None:
    """Strict UTF-8, strict JSON, and a top-level object with the envelope fields."""
    try:
        data = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
        ReportEnvelope.model_validate(data)
    except ValueError, RecursionError:
        # ValueError covers bad UTF-8, bad JSON and Pydantic's ValidationError.
        raise HTTPException(status_code=400, detail="invalid report") from None


def _accept(storage: Storage, body: bytes) -> str:
    """Write order: S3, then DynamoDB, then SQS. Runs in a worker thread."""
    report_id = new_report_id()
    try:
        stored = storage.put_report_body(report_id, body)
        created_at = utc_now()
        storage.create_record(report_id, stored, created_at)
    except StorageError:
        raise HTTPException(status_code=503, detail="storage unavailable") from None
    try:
        storage.send_report_id(report_id)
    except StorageError:
        with suppress(StorageError):
            storage.mark_failed(report_id, stored, created_at, utc_now(), "ENQUEUE_FAILED")
        raise HTTPException(status_code=503, detail="queue unavailable") from None
    return report_id


@router.post("/v1/reports")
async def submit_report(request: Request) -> JSONResponse:
    _require_json_content_type(request)
    body = await _read_body(request)
    _validate_report(body)
    report_id = await run_in_threadpool(_accept, request.app.state.storage, body)
    return JSONResponse(
        {"id": report_id, "status": "PENDING"},
        status_code=202,
        headers={"Location": f"/v1/reports/{report_id}"},
    )


@router.get("/v1/reports/{report_id}")
def get_report(report_id: str, request: Request) -> dict[str, Any]:
    if not is_valid_report_id(report_id):
        raise HTTPException(status_code=404, detail="not found")
    try:
        record = request.app.state.storage.get_record(report_id)
    except StorageError:
        raise HTTPException(status_code=503, detail="storage unavailable") from None
    if record is None:
        raise HTTPException(status_code=404, detail="not found")
    view: dict[str, Any] = {"id": report_id}
    view.update({name: record[name] for name in PUBLIC_FIELDS if name in record})
    if "summary" in record:
        view["summary"] = _summary_value(record["summary"])
    return view


@router.get("/v1/reports")
def list_reports(
    request: Request,
    status: str = Query(pattern="^(PENDING|PROCESSED|FAILED)$"),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, list[dict[str, Any]]]:
    try:
        records = request.app.state.storage.list_by_status(status, limit)
    except StorageError:
        raise HTTPException(status_code=503, detail="storage unavailable") from None
    reports = []
    for record in records:
        item: dict[str, Any] = {"id": record.get("job_id")}
        item.update({name: record[name] for name in LIST_FIELDS if name in record})
        reports.append(item)
    return {"reports": reports}
