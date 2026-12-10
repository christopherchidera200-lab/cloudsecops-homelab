"""Detailed report validation and the summary the worker stores.

The API checks only the envelope (a JSON object with a scanner and a findings list). The
worker checks the findings themselves, so a report that passes the edge but is malformed
fails here and the failure is recorded. Every rejection carries a fixed error code and
never any part of the report.
"""

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

SEVERITIES = ("critical", "high", "medium", "low")
MAX_FINDINGS = 1000

ERROR_INVALID_REPORT = "INVALID_REPORT"
ERROR_INVALID_FINDINGS = "INVALID_FINDINGS"


class ReportRejectedError(Exception):
    """The report cannot be processed. The message is the fixed error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Envelope(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")

    scanner: str = Field(min_length=1, max_length=64)
    findings: list[Any]


class _Finding(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    severity: Literal["low", "medium", "high", "critical"]
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


_FINDINGS = TypeAdapter(Annotated[list[_Finding], Field(max_length=MAX_FINDINGS)])


def _reject_constant(_name: str) -> None:
    raise ValueError("NaN and Infinity are not valid JSON")


def parse_report(body: bytes) -> Any:
    """Strict UTF-8 and strict JSON. Raises ReportRejectedError(INVALID_REPORT)."""
    try:
        return json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except ValueError, RecursionError:
        raise ReportRejectedError(ERROR_INVALID_REPORT) from None


def summarize(data: Any) -> str:
    """Validate the parsed report and return its summary as a compact JSON string."""
    try:
        envelope = _Envelope.model_validate(data)
    except ValidationError:
        raise ReportRejectedError(ERROR_INVALID_REPORT) from None
    try:
        findings = _FINDINGS.validate_python(envelope.findings)
    except ValidationError:
        raise ReportRejectedError(ERROR_INVALID_FINDINGS) from None
    counts = dict.fromkeys(SEVERITIES, 0)
    for finding in findings:
        counts[finding.severity] += 1
    summary = {"scanner": envelope.scanner, "total": len(findings), "by_severity": counts}
    return json.dumps(summary, separators=(",", ":"))
