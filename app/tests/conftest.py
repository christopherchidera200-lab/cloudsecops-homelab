import pytest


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
