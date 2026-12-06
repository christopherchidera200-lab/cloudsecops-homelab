import pytest
from pydantic import SecretStr, ValidationError

from labops.config import ConfigError, Settings


class TestValidConfig:
    """Valid configurations should load without error."""

    def test_valid_config_loads(self, valid_env):
        settings = Settings.from_env(valid_env)
        assert settings.aws_endpoint_url == "http://127.0.0.1:4566"
        assert settings.aws_region == "us-east-1"
        assert settings.s3_bucket == "labops-artifacts"
        assert settings.dynamodb_table == "labops-jobs"
        assert settings.sqs_queue_url == "http://localhost:4566/000000000000/labops-jobs"
        assert settings.api_key.get_secret_value() == "unit-test-key-" + "x" * 32


class TestAcceptedEndpoints:
    """Accepted endpoint forms are stored in canonical form."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("http://127.0.0.1:4566", "http://127.0.0.1:4566"),
            ("http://localhost:4566", "http://localhost:4566"),
            ("http://floci:4566", "http://floci:4566"),
            ("http://LOCALHOST:4566", "http://localhost:4566"),
            ("http://127.0.0.1:4566/", "http://127.0.0.1:4566"),
        ],
    )
    def test_accepted_endpoint_forms(self, valid_env, raw, expected):
        env = dict(valid_env)
        env["LABOPS_AWS_ENDPOINT_URL"] = raw
        assert Settings.from_env(env).aws_endpoint_url == expected


class TestRefusedEndpoints:
    """Every refused endpoint raises ConfigError that never echoes the value."""

    @pytest.mark.parametrize(
        "endpoint",
        [
            "",
            "https://127.0.0.1:4566",
            "http://127.0.0.1:4567",
            "http://127.0.0.1",
            "http://sqs.us-east-1.amazonaws.com:4566",
            "http://localhost.evil.example:4566",
            "http://127.0.0.1.example.com:4566",
            "http://169.254.169.254:4566",
            "http://user:pass@127.0.0.1:4566",
            "http://:@127.0.0.1:4566",
            "http://@127.0.0.1:4566",
            "http://127.0.0.1:4566/some/path",
            "http://127.0.0.1:4566//",
            "http://127.0.0.1:4566?query=1",
            "http://127.0.0.1:4566?",
            "http://127.0.0.1:4566#frag",
            "http://127.0.0.1:4566#",
            "http://[::1]:4566",
            "http://:4566",
            "garbage",
            "http://127.0.0.1:4566\n",
            " http://127.0.0.1:4566",
            "http://127.0.0.1:4566 ",
            "http://127.0.0.1:45\n66",
            "http://127.0.0.1:04566",
            "http://127.0.0.\t1:4566",
        ],
    )
    def test_refused_endpoint(self, valid_env, endpoint):
        env = dict(valid_env)
        env["LABOPS_AWS_ENDPOINT_URL"] = endpoint
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        error_msg = str(exc.value)
        assert "LABOPS_AWS_ENDPOINT_URL" in error_msg
        if endpoint.strip():
            assert endpoint not in error_msg
        if "user:pass" in endpoint:
            assert "pass" not in error_msg.lower()


class TestAcceptedQueueUrls:
    @pytest.mark.parametrize(
        "queue_url",
        [
            "http://localhost:4566/000000000000/labops-jobs",
            "http://127.0.0.1:4566/000000000000/labops-jobs",
            "http://floci:4566/000000000000/labops-jobs",
        ],
    )
    def test_accepted_queue_url(self, valid_env, queue_url):
        env = dict(valid_env)
        env["LABOPS_SQS_QUEUE_URL"] = queue_url
        assert Settings.from_env(env).sqs_queue_url == queue_url


class TestRefusedQueueUrls:
    @pytest.mark.parametrize(
        "queue_url",
        [
            "https://localhost:4566/000000000000/labops-jobs",
            "http://sqs.us-east-1.amazonaws.com:4566/000000000000/labops-jobs",
            "http://localhost.evil.example:4566/000000000000/labops-jobs",
            "http://localhost:4567/000000000000/labops-jobs",
            "http://localhost:04566/000000000000/labops-jobs",
            "http://LOCALHOST:4566/000000000000/labops-jobs",
            "http://user:pass@localhost:4566/000000000000/labops-jobs",
            "http://:@localhost:4566/000000000000/labops-jobs",
            "http://localhost:4566/000000000000/labops-jobs?query=1",
            "http://localhost:4566/000000000000/labops-jobs?",
            "http://localhost:4566/000000000000/labops-jobs#frag",
            "http://localhost:4566/000000000000/labops-jobs ",
            "http://localhost:4566/000000000000/labops-jobs\n",
            "http://localhost:4566/00000000000/labops-jobs",
            "http://localhost:4566/000000000000/labops.jobs",
            "http://localhost:4566/000000000000/",
            "http://localhost:4566",
            "",
        ],
    )
    def test_refused_queue_url(self, valid_env, queue_url):
        env = dict(valid_env)
        env["LABOPS_SQS_QUEUE_URL"] = queue_url
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        error_msg = str(exc.value)
        assert "LABOPS_SQS_QUEUE_URL" in error_msg
        if queue_url.strip():
            assert queue_url not in error_msg


class TestRefusedRegionBucketTable:
    @pytest.mark.parametrize(
        ("env_name", "bad_value"),
        [
            ("LABOPS_AWS_REGION", "US-EAST-1"),
            ("LABOPS_AWS_REGION", "us east-1"),
            ("LABOPS_AWS_REGION", "us\x00east-1"),
            ("LABOPS_AWS_REGION", "us-east-1\n"),
            ("LABOPS_S3_BUCKET", "ab"),
            ("LABOPS_S3_BUCKET", "my bucket"),
            ("LABOPS_S3_BUCKET", "MyBucket"),
            ("LABOPS_S3_BUCKET", "labops-artifacts\n"),
            ("LABOPS_DYNAMODB_TABLE", "ab"),
            ("LABOPS_DYNAMODB_TABLE", "my table"),
            ("LABOPS_DYNAMODB_TABLE", "labops-jobs\n"),
        ],
    )
    def test_refused_value(self, valid_env, env_name, bad_value):
        env = dict(valid_env)
        env[env_name] = bad_value
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        assert env_name in str(exc.value)


class TestApiKeyValidation:
    @pytest.mark.parametrize("key", ["k" * 32, "k" * 256])
    def test_accepted_key_lengths(self, valid_env, key):
        env = dict(valid_env)
        env["LABOPS_API_KEY"] = key
        assert Settings.from_env(env).api_key.get_secret_value() == key

    @pytest.mark.parametrize(
        "key",
        [
            "short",
            "k" * 31,
            "k" * 257,
            "k" * 20 + " " + "k" * 20,
            "k" * 40 + "\n",
            "k" * 20 + "é" + "k" * 20,
        ],
    )
    def test_refused_key(self, valid_env, key):
        env = dict(valid_env)
        env["LABOPS_API_KEY"] = key
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        error_msg = str(exc.value)
        assert "LABOPS_API_KEY" in error_msg
        assert key not in error_msg


class TestMissingVariables:
    def test_all_missing_reported_once_each(self):
        with pytest.raises(ConfigError) as exc:
            Settings.from_env({})
        error = str(exc.value)
        for var in [
            "LABOPS_AWS_ENDPOINT_URL",
            "LABOPS_AWS_REGION",
            "LABOPS_S3_BUCKET",
            "LABOPS_DYNAMODB_TABLE",
            "LABOPS_SQS_QUEUE_URL",
            "LABOPS_API_KEY",
        ]:
            assert error.count(var) == 1
        assert error.count("missing or empty") == 6

    def test_empty_value_counts_as_missing(self, valid_env):
        env = dict(valid_env)
        env["LABOPS_S3_BUCKET"] = ""
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        assert "LABOPS_S3_BUCKET: missing or empty" in str(exc.value)


class TestConfigErrorChaining:
    def test_no_chained_exception(self, valid_env):
        env = dict(valid_env)
        env["LABOPS_AWS_ENDPOINT_URL"] = "https://127.0.0.1:4566"
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        assert exc.value.__cause__ is None
        assert exc.value.__suppress_context__ is True


class TestSecretsNotLeaked:
    def test_key_not_in_config_error(self, valid_env):
        env = dict(valid_env)
        env["LABOPS_AWS_ENDPOINT_URL"] = "https://127.0.0.1:4566"
        with pytest.raises(ConfigError) as exc:
            Settings.from_env(env)
        error = str(exc.value)
        assert "unit-test-key" not in error
        assert "xxxxxxxx" not in error

    def test_key_not_in_repr(self, valid_env):
        repr_str = repr(Settings.from_env(valid_env))
        assert "unit-test-key" not in repr_str
        assert "xxxxxxxx" not in repr_str
        assert "SecretStr" in repr_str


class TestDirectModelValidation:
    """Direct construction enforces the rules without from_env."""

    def test_invalid_endpoint_raises_validation_error(self):
        with pytest.raises(ValidationError):
            Settings(
                aws_endpoint_url="https://127.0.0.1:4566",
                aws_region="us-east-1",
                s3_bucket="labops-artifacts",
                dynamodb_table="labops-jobs",
                sqs_queue_url="http://localhost:4566/000000000000/labops-jobs",
                api_key=SecretStr("unit-test-key-" + "x" * 32),
            )

    def test_real_aws_queue_url_raises_validation_error(self):
        with pytest.raises(ValidationError):
            Settings(
                aws_endpoint_url="http://127.0.0.1:4566",
                aws_region="us-east-1",
                s3_bucket="labops-artifacts",
                dynamodb_table="labops-jobs",
                sqs_queue_url="https://sqs.us-east-1.amazonaws.com/000000000000/labops-jobs",
                api_key=SecretStr("unit-test-key-" + "x" * 32),
            )

    def test_weak_key_raises_validation_error(self):
        with pytest.raises(ValidationError):
            Settings(
                aws_endpoint_url="http://127.0.0.1:4566",
                aws_region="us-east-1",
                s3_bucket="labops-artifacts",
                dynamodb_table="labops-jobs",
                sqs_queue_url="http://localhost:4566/000000000000/labops-jobs",
                api_key=SecretStr("short"),
            )


class TestImmutability:
    def test_settings_is_immutable(self, valid_env):
        settings = Settings.from_env(valid_env)
        with pytest.raises(ValidationError):
            settings.aws_region = "eu-west-1"
