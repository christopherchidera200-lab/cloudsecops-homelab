import json

import pytest
from fastapi.testclient import TestClient

from labops.config import Settings
from labops.main import create_app

REPORT_ID = "0123456789abcdef0123456789abcdef"
SUMMARY = {
    "scanner": "demo",
    "total": 2,
    "by_severity": {"critical": 0, "high": 1, "medium": 0, "low": 1},
}


class FakeStorage:
    def __init__(self, record):
        self.record = record

    def ping(self):
        pass

    def get_record(self, report_id):
        return dict(self.record)


def get_view(valid_env, **extra):
    record = {
        "job_id": REPORT_ID,
        "status": "PROCESSED",
        "created_at": "2026-12-09T10:00:00.000Z",
        "updated_at": "2026-12-09T10:00:05.000Z",
        "sha256": "ab" * 32,
        "size_bytes": 80,
        "s3_key": f"reports/{REPORT_ID}.json",
        **extra,
    }
    client = TestClient(create_app(Settings.from_env(valid_env), storage=FakeStorage(record)))
    headers = {"X-API-Key": valid_env["LABOPS_API_KEY"]}
    return client.get(f"/v1/reports/{REPORT_ID}", headers=headers).json()


class TestSummaryInTheReportView:
    def test_a_stored_json_object_is_returned_as_an_object(self, valid_env):
        view = get_view(valid_env, summary=json.dumps(SUMMARY, separators=(",", ":")))
        assert view["summary"] == SUMMARY
        assert view["status"] == "PROCESSED"
        assert "s3_key" not in view

    def test_a_report_without_a_summary_has_none(self, valid_env):
        assert "summary" not in get_view(valid_env)

    @pytest.mark.parametrize("stored", ["3 findings", "[1, 2]", '"text"', "42", "{broken"])
    def test_anything_that_is_not_a_json_object_is_returned_as_stored(self, valid_env, stored):
        assert get_view(valid_env, summary=stored)["summary"] == stored

    def test_a_deeply_nested_string_does_not_break_the_view(self, valid_env):
        stored = "[" * 100_000 + "]" * 100_000
        assert get_view(valid_env, summary=stored)["summary"] == stored

    def test_the_error_code_of_a_failed_report_is_returned(self, valid_env):
        view = get_view(valid_env, status="FAILED", error_code="INVALID_FINDINGS")
        assert view["status"] == "FAILED"
        assert view["error_code"] == "INVALID_FINDINGS"
