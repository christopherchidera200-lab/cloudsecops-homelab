import pytest
from pydantic import ValidationError

from labops.config import ConfigError, Settings, WorkerSettings

WORKER_VARS = [
    "LABOPS_AWS_ENDPOINT_URL",
    "LABOPS_AWS_REGION",
    "LABOPS_S3_BUCKET",
    "LABOPS_DYNAMODB_TABLE",
    "LABOPS_SQS_QUEUE_URL",
]


@pytest.fixture
def worker_env(valid_env):
    """The five shared variables only: the worker is never given the API key."""
    env = dict(valid_env)
    del env["LABOPS_API_KEY"]
    return env


class TestWorkerSettings:
    def test_loads_without_an_api_key(self, worker_env):
        settings = WorkerSettings.from_env(worker_env)
        assert settings.aws_endpoint_url == "http://127.0.0.1:4566"
        assert settings.aws_region == "us-east-1"
        assert settings.s3_bucket == "labops-artifacts"
        assert settings.dynamodb_table == "labops-jobs"
        assert settings.sqs_queue_url == "http://localhost:4566/000000000000/labops-jobs"

    def test_has_no_api_key_field(self, worker_env):
        settings = WorkerSettings.from_env(worker_env)
        assert not hasattr(settings, "api_key")
        assert set(settings.model_dump()) == {
            "aws_endpoint_url",
            "aws_region",
            "s3_bucket",
            "dynamodb_table",
            "sqs_queue_url",
        }

    def test_ignores_an_api_key_that_happens_to_be_in_the_environment(self, valid_env):
        settings = WorkerSettings.from_env(valid_env)
        assert not hasattr(settings, "api_key")
        assert "unit-test-key" not in repr(settings)

    def test_cannot_be_constructed_with_an_api_key(self, worker_env):
        kwargs = {
            "aws_endpoint_url": worker_env["LABOPS_AWS_ENDPOINT_URL"],
            "aws_region": worker_env["LABOPS_AWS_REGION"],
            "s3_bucket": worker_env["LABOPS_S3_BUCKET"],
            "dynamodb_table": worker_env["LABOPS_DYNAMODB_TABLE"],
            "sqs_queue_url": worker_env["LABOPS_SQS_QUEUE_URL"],
        }
        with pytest.raises(ValidationError):
            WorkerSettings(**kwargs, api_key="x" * 40)

    def test_is_immutable(self, worker_env):
        settings = WorkerSettings.from_env(worker_env)
        with pytest.raises(ValidationError):
            settings.aws_region = "eu-west-1"

    def test_all_missing_variables_are_reported_once_each_and_never_the_key(self):
        with pytest.raises(ConfigError) as exc:
            WorkerSettings.from_env({})
        error = str(exc.value)
        for var in WORKER_VARS:
            assert error.count(var) == 1
        assert error.count("missing or empty") == 5
        assert "LABOPS_API_KEY" not in error


class TestSharedRulesStillApply:
    @pytest.mark.parametrize(
        ("env_name", "bad_value"),
        [
            ("LABOPS_AWS_ENDPOINT_URL", "https://s3.amazonaws.com"),
            ("LABOPS_AWS_ENDPOINT_URL", "http://127.0.0.1:4567"),
            ("LABOPS_AWS_ENDPOINT_URL", "http://localhost.evil.example:4566"),
            ("LABOPS_AWS_ENDPOINT_URL", "http://user:pass@127.0.0.1:4566"),
            ("LABOPS_SQS_QUEUE_URL", "https://sqs.us-east-1.amazonaws.com/000000000000/q"),
            ("LABOPS_SQS_QUEUE_URL", "http://localhost:4566/000000000000/"),
            ("LABOPS_AWS_REGION", "US-EAST-1"),
            ("LABOPS_S3_BUCKET", "MyBucket"),
            ("LABOPS_DYNAMODB_TABLE", "my table"),
        ],
    )
    def test_the_worker_refuses_what_the_api_refuses(self, worker_env, env_name, bad_value):
        env = dict(worker_env)
        env[env_name] = bad_value
        with pytest.raises(ConfigError) as exc:
            WorkerSettings.from_env(env)
        assert env_name in str(exc.value)
        assert bad_value not in str(exc.value)

    def test_the_endpoint_is_stored_in_canonical_form(self, worker_env):
        env = dict(worker_env)
        env["LABOPS_AWS_ENDPOINT_URL"] = "http://LOCALHOST:4566/"
        assert WorkerSettings.from_env(env).aws_endpoint_url == "http://localhost:4566"


class TestApiSettingsAreUnchanged:
    def test_the_api_still_requires_its_key(self, worker_env):
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(worker_env)
        assert "LABOPS_API_KEY: missing or empty" in str(exc.value)

    def test_the_api_settings_are_the_shared_ones_plus_the_key(self, valid_env):
        settings = Settings.from_env(valid_env)
        assert set(settings.model_dump()) == {
            "aws_endpoint_url",
            "aws_region",
            "s3_bucket",
            "dynamodb_table",
            "sqs_queue_url",
            "api_key",
        }
