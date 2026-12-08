import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from labops.config import Settings
from labops.main import create_app
from labops.reports import MAX_BODY_BYTES
from labops.storage import StorageError, StoredReport, is_valid_report_id, report_key

REPORT_ID = "0123456789abcdef0123456789abcdef"
VALID_REPORT = json.dumps(
    {"scanner": "demo-scanner", "findings": [{"severity": "high", "title": "Open port"}]}
).encode()


class FakeStorage:
    """Records every call and fails on demand. It never touches a network."""

    def __init__(self):
        self.calls = []
        self.bodies = {}
        self.records = {}
        self.listing = []
        self.failing = set()

    def _step(self, name, *args):
        self.calls.append((name, *args))
        if name in self.failing:
            raise StorageError(f"fake {name} failed: SecretLookingDetail")

    def ping(self):
        pass

    def put_report_body(self, report_id, body):
        self._step("put", report_id)
        self.bodies[report_id] = body
        return StoredReport(
            s3_key=report_key(report_id),
            sha256=hashlib.sha256(body).hexdigest(),
            size_bytes=len(body),
        )

    def create_record(self, report_id, stored, now):
        self._step("create", report_id)
        self.records[report_id] = {
            "job_id": report_id,
            "status": "PENDING",
            "created_at": now,
            "updated_at": now,
            "sha256": stored.sha256,
            "size_bytes": stored.size_bytes,
            "s3_key": stored.s3_key,
        }

    def send_report_id(self, report_id):
        self._step("send", report_id)

    def mark_failed(self, report_id, stored, created_at, now, error_code):
        self._step("mark", report_id, error_code)
        self.records[report_id].update(status="FAILED", updated_at=now, error_code=error_code)

    def get_record(self, report_id):
        self._step("get", report_id)
        record = self.records.get(report_id)
        return None if record is None else dict(record)

    def list_by_status(self, status, limit):
        self._step("list", status, limit)
        return self.listing


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def api_key(valid_env):
    return valid_env["LABOPS_API_KEY"]


@pytest.fixture
def auth(api_key):
    return {"X-API-Key": api_key}


@pytest.fixture
def client(valid_env, storage):
    return TestClient(create_app(Settings.from_env(valid_env), storage=storage))


def post_report(client, auth, body=VALID_REPORT, content_type="application/json"):
    return client.post("/v1/reports", content=body, headers={**auth, "Content-Type": content_type})


def padded_report(size):
    """A valid report of exactly `size` bytes."""
    head = b'{"scanner":"s","findings":[],"pad":"'
    tail = b'"}'
    return head + b"a" * (size - len(head) - len(tail)) + tail


class TestAuthentication:
    ROUTES = [
        ("post", "/v1/reports"),
        ("get", f"/v1/reports/{REPORT_ID}"),
        ("get", "/v1/reports?status=PENDING"),
    ]

    @pytest.mark.parametrize(("method", "path"), ROUTES)
    def test_a_missing_key_is_refused(self, client, storage, method, path):
        response = client.request(method, path)
        assert response.status_code == 401
        assert response.json() == {"detail": "unauthorized"}
        assert storage.calls == []

    @pytest.mark.parametrize(("method", "path"), ROUTES)
    @pytest.mark.parametrize(
        "bad_key",
        [
            "wrong",
            "",
            "unit-test-key-" + "x" * 31,
            "unit-test-key-" + "x" * 32 + " ",
            "unit-test-key-" + "x" * 32 + "x",
            b"unit-test-key-\xe9" + b"x" * 31,
        ],
    )
    def test_a_wrong_key_is_refused_in_the_same_way(self, client, storage, method, path, bad_key):
        response = client.request(method, path, headers={"X-API-Key": bad_key})
        assert response.status_code == 401
        assert response.json() == {"detail": "unauthorized"}
        assert storage.calls == []

    def test_the_key_is_checked_before_the_content_type(self, client):
        response = client.post("/v1/reports", content=b"x", headers={"Content-Type": "text/plain"})
        assert response.status_code == 401

    def test_the_key_is_checked_before_the_query_is_validated(self, client):
        assert client.get("/v1/reports?status=bogus").status_code == 401

    def test_the_comparison_uses_compare_digest_on_bytes(self, client, auth, monkeypatch):
        calls = []
        real = hmac.compare_digest

        def spy(a, b):
            calls.append((type(a), type(b)))
            return real(a, b)

        monkeypatch.setattr("labops.auth.hmac.compare_digest", spy)
        assert client.get(f"/v1/reports/{REPORT_ID}", headers=auth).status_code == 404
        assert calls == [(bytes, bytes)]

    def test_the_key_never_appears_in_a_response(self, client, auth, api_key):
        wrong = client.get("/v1/reports?status=PENDING", headers={"X-API-Key": "wrong"})
        right = client.get("/v1/reports?status=PENDING", headers=auth)
        assert api_key not in wrong.text
        assert api_key not in right.text

    @pytest.mark.parametrize("path", ["/healthz", "/readyz"])
    def test_probe_endpoints_need_no_key(self, client, path):
        assert client.get(path).status_code == 200


class TestSubmitReport:
    def test_accepts_a_valid_report(self, client, auth, storage):
        response = post_report(client, auth)
        assert response.status_code == 202
        body = response.json()
        assert set(body) == {"id", "status"}
        assert body["status"] == "PENDING"
        assert is_valid_report_id(body["id"])
        assert response.headers["location"] == f"/v1/reports/{body['id']}"
        assert storage.calls == [("put", body["id"]), ("create", body["id"]), ("send", body["id"])]
        assert storage.records[body["id"]]["status"] == "PENDING"

    def test_the_raw_body_is_stored_unchanged(self, client, auth, storage):
        raw = b'{ "scanner" : "caf\xc3\xa9",\n  "findings" : [ ] }'
        response = post_report(client, auth, body=raw)
        assert response.status_code == 202
        assert storage.bodies[response.json()["id"]] == raw

    @pytest.mark.parametrize(
        "content_type",
        ["application/json", "application/json; charset=utf-8", "Application/JSON"],
    )
    def test_json_content_types_are_accepted(self, client, auth, content_type):
        assert post_report(client, auth, content_type=content_type).status_code == 202

    @pytest.mark.parametrize(
        "content_type",
        [
            "text/plain",
            "application/x-www-form-urlencoded",
            "application/jsonp",
            "multipart/form-data",
        ],
    )
    def test_other_content_types_are_refused(self, client, auth, storage, content_type):
        response = post_report(client, auth, content_type=content_type)
        assert response.status_code == 415
        assert response.json() == {"detail": "unsupported media type"}
        assert storage.calls == []

    def test_a_missing_content_type_is_refused(self, client, auth, storage):
        response = client.post("/v1/reports", content=VALID_REPORT, headers=auth)
        assert response.status_code == 415
        assert storage.calls == []

    def test_a_body_of_exactly_the_limit_is_accepted(self, client, auth):
        body = padded_report(MAX_BODY_BYTES)
        assert len(body) == MAX_BODY_BYTES
        assert post_report(client, auth, body=body).status_code == 202

    def test_a_body_over_the_limit_is_refused_before_anything_is_stored(
        self, client, auth, storage
    ):
        response = post_report(client, auth, body=padded_report(MAX_BODY_BYTES + 1))
        assert response.status_code == 413
        assert response.json() == {"detail": "payload too large"}
        assert storage.calls == []

    def test_a_chunked_body_over_the_limit_is_refused(self, client, auth, storage):
        def chunks():
            for _ in range(5):
                yield b"a" * (MAX_BODY_BYTES // 4)

        response = client.post(
            "/v1/reports", content=chunks(), headers={**auth, "Content-Type": "application/json"}
        )
        assert response.status_code == 413
        assert storage.calls == []

    @pytest.mark.parametrize("declared", ["abc", "-1", "1e3", "1 2", "9" * 30])
    def test_an_invalid_declared_length_is_refused(self, client, auth, storage, declared):
        response = client.post(
            "/v1/reports",
            content=VALID_REPORT,
            headers={**auth, "Content-Type": "application/json", "Content-Length": declared},
        )
        assert response.status_code == 400
        assert response.json() == {"detail": "invalid request"}
        assert storage.calls == []

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b"", id="empty"),
            pytest.param(b"not json", id="not-json"),
            pytest.param(b"[]", id="array"),
            pytest.param(b'"text"', id="string"),
            pytest.param(b"null", id="null"),
            pytest.param(b"123", id="number"),
            pytest.param(b'{"scanner":"x"}', id="no-findings"),
            pytest.param(b'{"findings":[]}', id="no-scanner"),
            pytest.param(b'{"scanner":"","findings":[]}', id="empty-scanner"),
            pytest.param(b'{"scanner":"' + b"a" * 65 + b'","findings":[]}', id="long-scanner"),
            pytest.param(b'{"scanner":1,"findings":[]}', id="scanner-not-a-string"),
            pytest.param(b'{"scanner":"x","findings":{}}', id="findings-object"),
            pytest.param(b'{"scanner":"x","findings":"none"}', id="findings-string"),
            pytest.param(b'{"scanner":"x","findings":[],"n":NaN}', id="nan"),
            pytest.param(b'{"scanner":"x","findings":[],"n":Infinity}', id="infinity"),
            pytest.param(b"\xff\xfe", id="invalid-utf8"),
            pytest.param('{"scanner":"x","findings":[]}'.encode("utf-16"), id="utf16"),
            pytest.param(b"\xef\xbb\xbf" + VALID_REPORT, id="utf8-bom"),
            pytest.param(b'{"scanner":"x","findings":[]} trailing', id="trailing-text"),
            pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deeply-nested"),
        ],
    )
    def test_an_invalid_report_is_refused_and_nothing_is_stored(self, client, auth, storage, body):
        response = post_report(client, auth, body=body)
        assert response.status_code == 400
        assert response.json() == {"detail": "invalid report"}
        assert storage.calls == []

    def test_a_rejected_body_is_never_echoed(self, client, auth):
        marker = "MARKER-8f3a1c"
        response = post_report(client, auth, body=f'{{"scanner": 7, "x": "{marker}"}}'.encode())
        assert response.status_code == 400
        assert marker not in response.text

    def test_a_storage_failure_stops_before_the_record_and_the_queue(self, client, auth, storage):
        storage.failing.add("put")
        response = post_report(client, auth)
        assert response.status_code == 503
        assert response.json() == {"detail": "storage unavailable"}
        assert [call[0] for call in storage.calls] == ["put"]
        assert "SecretLookingDetail" not in response.text

    def test_a_record_failure_stops_before_the_queue(self, client, auth, storage):
        storage.failing.add("create")
        response = post_report(client, auth)
        assert response.status_code == 503
        assert response.json() == {"detail": "storage unavailable"}
        assert [call[0] for call in storage.calls] == ["put", "create"]

    def test_an_enqueue_failure_marks_the_record_failed(self, client, auth, storage):
        storage.failing.add("send")
        response = post_report(client, auth)
        assert response.status_code == 503
        assert response.json() == {"detail": "queue unavailable"}
        report_id = storage.calls[0][1]
        assert storage.calls[-1] == ("mark", report_id, "ENQUEUE_FAILED")
        assert storage.records[report_id]["status"] == "FAILED"
        assert storage.records[report_id]["error_code"] == "ENQUEUE_FAILED"
        assert "SecretLookingDetail" not in response.text

    def test_an_enqueue_failure_is_still_a_503_when_marking_also_fails(self, client, auth, storage):
        storage.failing.update({"send", "mark"})
        response = post_report(client, auth)
        assert response.status_code == 503
        assert response.json() == {"detail": "queue unavailable"}

    def test_other_methods_are_not_allowed(self, client, auth):
        assert client.put("/v1/reports", headers=auth).status_code == 405
        assert client.delete(f"/v1/reports/{REPORT_ID}", headers=auth).status_code == 405


class TestGetReport:
    @pytest.fixture
    def record(self, storage):
        storage.records[REPORT_ID] = {
            "job_id": REPORT_ID,
            "status": "PENDING",
            "created_at": "2026-12-08T10:00:00.000Z",
            "updated_at": "2026-12-08T10:00:00.000Z",
            "sha256": "ab" * 32,
            "size_bytes": 35,
            "s3_key": f"reports/{REPORT_ID}.json",
        }
        return storage.records[REPORT_ID]

    def test_returns_the_public_view_only(self, client, auth, record):
        response = client.get(f"/v1/reports/{REPORT_ID}", headers=auth)
        assert response.status_code == 200
        assert response.json() == {
            "id": REPORT_ID,
            "status": "PENDING",
            "created_at": "2026-12-08T10:00:00.000Z",
            "updated_at": "2026-12-08T10:00:00.000Z",
            "size_bytes": 35,
            "sha256": "ab" * 32,
        }
        assert "s3_key" not in response.text

    def test_includes_summary_and_error_code_when_present(self, client, auth, record):
        record.update(summary="3 findings", error_code="INVALID_FINDINGS")
        body = client.get(f"/v1/reports/{REPORT_ID}", headers=auth).json()
        assert body["summary"] == "3 findings"
        assert body["error_code"] == "INVALID_FINDINGS"

    def test_an_unknown_id_is_a_404(self, client, auth):
        response = client.get(f"/v1/reports/{REPORT_ID}", headers=auth)
        assert response.status_code == 404
        assert response.json() == {"detail": "not found"}

    @pytest.mark.parametrize("report_id", ["abc", REPORT_ID.upper(), REPORT_ID + "0", "g" * 32])
    def test_a_malformed_id_is_a_404_and_never_reaches_storage(
        self, client, auth, storage, report_id
    ):
        response = client.get(f"/v1/reports/{report_id}", headers=auth)
        assert response.status_code == 404
        assert storage.calls == []

    def test_a_storage_failure_is_a_503(self, client, auth, storage):
        storage.failing.add("get")
        response = client.get(f"/v1/reports/{REPORT_ID}", headers=auth)
        assert response.status_code == 503
        assert response.json() == {"detail": "storage unavailable"}
        assert "SecretLookingDetail" not in response.text


class TestListReports:
    def test_returns_a_short_view_in_storage_order(self, client, auth, storage):
        storage.listing = [
            {
                "job_id": "b" * 32,
                "status": "PENDING",
                "created_at": "2026-12-08T10:00:02.000Z",
                "size_bytes": 20,
                "s3_key": "reports/secret.json",
                "sha256": "cd" * 32,
            },
            {
                "job_id": "a" * 32,
                "status": "PENDING",
                "created_at": "2026-12-08T10:00:01.000Z",
                "size_bytes": 10,
            },
        ]
        response = client.get("/v1/reports?status=PENDING", headers=auth)
        assert response.status_code == 200
        assert response.json() == {
            "reports": [
                {
                    "id": "b" * 32,
                    "status": "PENDING",
                    "created_at": "2026-12-08T10:00:02.000Z",
                    "size_bytes": 20,
                },
                {
                    "id": "a" * 32,
                    "status": "PENDING",
                    "created_at": "2026-12-08T10:00:01.000Z",
                    "size_bytes": 10,
                },
            ]
        }
        assert storage.calls == [("list", "PENDING", 25)]

    def test_passes_the_requested_limit(self, client, auth, storage):
        client.get("/v1/reports?status=FAILED&limit=5", headers=auth)
        assert storage.calls == [("list", "FAILED", 5)]

    @pytest.mark.parametrize(
        "query",
        [
            "",
            "status=",
            "status=pending",
            "status=DONE",
            "status=PENDING%0A",
            "status=PENDING&limit=0",
            "status=PENDING&limit=101",
            "status=PENDING&limit=abc",
            "status=%3Cscript%3Ealert(1)%3C%2Fscript%3E",
        ],
    )
    def test_an_invalid_query_is_a_422_with_a_fixed_body(self, client, auth, storage, query):
        response = client.get(f"/v1/reports?{query}", headers=auth)
        assert response.status_code == 422
        assert response.json() == {"detail": "invalid request"}
        assert storage.calls == []

    def test_a_storage_failure_is_a_503(self, client, auth, storage):
        storage.failing.add("list")
        response = client.get("/v1/reports?status=PENDING", headers=auth)
        assert response.status_code == 503
        assert response.json() == {"detail": "storage unavailable"}


class TestUnknownPaths:
    def test_an_unknown_v1_path_is_a_404_with_the_default_body(self, client, auth):
        response = client.get("/v1/unknown", headers=auth)
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}
