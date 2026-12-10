import json

import pytest

from labops.findings import ReportRejectedError, parse_report, summarize

GOOD = {
    "scanner": "demo-scanner",
    "findings": [
        {"severity": "high", "title": "Open port"},
        {"severity": "low", "title": "Banner", "description": "Server banner exposed"},
        {"severity": "low", "title": "Old TLS", "extra": {"nested": [1, 2]}},
    ],
}


def code_of(data):
    with pytest.raises(ReportRejectedError) as exc:
        summarize(data)
    assert str(exc.value) == exc.value.code
    return exc.value.code


class TestParseReport:
    def test_a_valid_body_is_parsed(self):
        assert parse_report(json.dumps(GOOD).encode()) == GOOD

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b"", id="empty"),
            pytest.param(b"not json", id="not-json"),
            pytest.param(b"\xff\xfe", id="invalid-utf8"),
            pytest.param('{"scanner":"x","findings":[]}'.encode("utf-16"), id="utf16"),
            pytest.param(b"\xef\xbb\xbf" + b'{"scanner":"x","findings":[]}', id="bom"),
            pytest.param(b'{"scanner":"x","findings":[],"n":NaN}', id="nan"),
            pytest.param(b'{"scanner":"x","findings":[],"n":-Infinity}', id="infinity"),
            pytest.param(b'{"scanner":"x","findings":[]} trailing', id="trailing-text"),
            pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deeply-nested"),
        ],
    )
    def test_an_unparseable_body_is_invalid_report(self, body):
        with pytest.raises(ReportRejectedError) as exc:
            parse_report(body)
        assert exc.value.code == "INVALID_REPORT"


class TestSummarize:
    def test_counts_findings_by_severity_in_a_fixed_order(self):
        assert summarize(GOOD) == (
            '{"scanner":"demo-scanner","total":3,'
            '"by_severity":{"critical":0,"high":1,"medium":0,"low":2}}'
        )

    def test_a_report_with_no_findings_is_valid(self):
        assert summarize({"scanner": "s", "findings": []}) == (
            '{"scanner":"s","total":0,"by_severity":{"critical":0,"high":0,"medium":0,"low":0}}'
        )

    def test_every_severity_is_counted(self):
        findings = [{"severity": s, "title": "t"} for s in ("critical", "high", "medium", "low")]
        summary = json.loads(summarize({"scanner": "s", "findings": findings}))
        assert summary["by_severity"] == {"critical": 1, "high": 1, "medium": 1, "low": 1}

    def test_unknown_fields_are_ignored(self):
        data = {"scanner": "s", "extra": 1, "findings": [{"severity": "low", "title": "t", "x": 1}]}
        assert json.loads(summarize(data))["total"] == 1

    def test_a_non_ascii_scanner_name_stays_valid_json(self):
        summary = json.loads(summarize({"scanner": "caf\u00e9", "findings": []}))
        assert summary["scanner"] == "caf\u00e9"

    def test_boundaries_are_accepted(self):
        finding = {"severity": "low", "title": "t" * 200, "description": "d" * 2000}
        assert json.loads(summarize({"scanner": "s" * 64, "findings": [finding]}))["total"] == 1

    def test_one_thousand_findings_are_accepted(self):
        findings = [{"severity": "low", "title": "t"}] * 1000
        assert json.loads(summarize({"scanner": "s", "findings": findings}))["total"] == 1000


class TestInvalidEnvelope:
    @pytest.mark.parametrize(
        "data",
        [
            pytest.param([], id="array"),
            pytest.param("text", id="string"),
            pytest.param(None, id="null"),
            pytest.param(7, id="number"),
            pytest.param({"findings": []}, id="no-scanner"),
            pytest.param({"scanner": "s"}, id="no-findings"),
            pytest.param({"scanner": "", "findings": []}, id="empty-scanner"),
            pytest.param({"scanner": "s" * 65, "findings": []}, id="long-scanner"),
            pytest.param({"scanner": 1, "findings": []}, id="scanner-not-a-string"),
            pytest.param({"scanner": "s", "findings": {}}, id="findings-object"),
            pytest.param({"scanner": "s", "findings": "none"}, id="findings-string"),
        ],
    )
    def test_is_invalid_report(self, data):
        assert code_of(data) == "INVALID_REPORT"


class TestInvalidFindings:
    @pytest.mark.parametrize(
        "finding",
        [
            pytest.param({"severity": "urgent", "title": "t"}, id="unknown-severity"),
            pytest.param({"severity": "High", "title": "t"}, id="severity-case"),
            pytest.param({"severity": 3, "title": "t"}, id="severity-not-a-string"),
            pytest.param({"title": "t"}, id="no-severity"),
            pytest.param({"severity": "low"}, id="no-title"),
            pytest.param({"severity": "low", "title": ""}, id="empty-title"),
            pytest.param({"severity": "low", "title": "t" * 201}, id="long-title"),
            pytest.param({"severity": "low", "title": 5}, id="title-not-a-string"),
            pytest.param({"severity": "low", "title": "t", "description": "d" * 2001}, id="long-d"),
            pytest.param({"severity": "low", "title": "t", "description": 5}, id="d-not-a-string"),
            pytest.param("a string", id="finding-is-a-string"),
            pytest.param(["low", "t"], id="finding-is-a-list"),
            pytest.param(None, id="finding-is-null"),
        ],
    )
    def test_a_bad_finding_is_invalid_findings(self, finding):
        assert code_of({"scanner": "s", "findings": [finding]}) == "INVALID_FINDINGS"

    def test_one_bad_finding_among_good_ones_fails_the_report(self):
        findings = [{"severity": "low", "title": "t"}] * 5 + [{"severity": "nope", "title": "t"}]
        assert code_of({"scanner": "s", "findings": findings}) == "INVALID_FINDINGS"

    def test_more_than_one_thousand_findings_is_invalid_findings(self):
        findings = [{"severity": "low", "title": "t"}] * 1001
        assert code_of({"scanner": "s", "findings": findings}) == "INVALID_FINDINGS"

    def test_the_rejection_never_contains_report_text(self):
        marker = "MARKER-5d2e91"
        with pytest.raises(ReportRejectedError) as exc:
            summarize({"scanner": "s", "findings": [{"severity": marker, "title": marker}]})
        assert marker not in str(exc.value)
        assert marker not in repr(exc.value)
