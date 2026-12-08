import os

import pytest


@pytest.fixture(autouse=True)
def isolate_aws_environment(request, monkeypatch):
    """Keep unit tests away from real credentials, profiles and the metadata service.

    Tests marked "integration" run in the lab shell and keep its dummy credentials.
    """
    if request.node.get_closest_marker("integration"):
        return
    for name in list(os.environ):
        if name.startswith("AWS_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")


@pytest.fixture
def valid_env() -> dict[str, str]:
    """Return a NEW valid environment dict each call."""
    return {
        "LABOPS_AWS_ENDPOINT_URL": "http://127.0.0.1:4566",
        "LABOPS_AWS_REGION": "us-east-1",
        "LABOPS_S3_BUCKET": "labops-artifacts",
        "LABOPS_DYNAMODB_TABLE": "labops-jobs",
        "LABOPS_SQS_QUEUE_URL": "http://localhost:4566/000000000000/labops-jobs",
        "LABOPS_API_KEY": "unit-test-key-" + "x" * 32,
    }
