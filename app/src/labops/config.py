import os
import re
import string
from collections.abc import Mapping
from typing import ClassVar, Self
from urllib.parse import SplitResult, urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator

# Environment variable name for each field the API and the worker share.
SHARED_ENV_VARS = {
    "aws_endpoint_url": "LABOPS_AWS_ENDPOINT_URL",
    "aws_region": "LABOPS_AWS_REGION",
    "s3_bucket": "LABOPS_S3_BUCKET",
    "dynamodb_table": "LABOPS_DYNAMODB_TABLE",
    "sqs_queue_url": "LABOPS_SQS_QUEUE_URL",
}
# The API also needs its key. The worker never receives it.
ENV_VAR_MAP = {**SHARED_ENV_VARS, "api_key": "LABOPS_API_KEY"}

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "floci"})
REQUIRED_PORT = 4566
SQS_PATH_PATTERN = re.compile(r"/[0-9]{12}/[A-Za-z0-9_-]{1,80}")


class ConfigError(Exception):
    """Raised when configuration is invalid."""


def _reject_unsafe_characters(value: str) -> None:
    """Refuse whitespace, control characters and non-ASCII before any parsing."""
    if any(c.isspace() or c not in string.printable for c in value):
        raise ValueError("must not contain whitespace or non-printable characters")


def _parse_emulator_url(value: str) -> SplitResult:
    """Parse a URL and apply the checks shared by every emulator URL.

    The name "floci" is trusted only because of the Docker network
    (architecture decision D13). Every message is fixed text: no value ever
    appears in a message.
    """
    _reject_unsafe_characters(value)
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError("invalid URL") from None

    if parsed.scheme != "http":
        raise ValueError("scheme must be http")
    if "@" in parsed.netloc:
        raise ValueError("must not contain credentials")
    if parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("hostname not allowed")
    if port != REQUIRED_PORT:
        raise ValueError("port must be 4566")
    if parsed.query:
        raise ValueError("must not contain query")
    if parsed.fragment:
        raise ValueError("must not contain fragment")
    return parsed


class EmulatorSettings(BaseModel):
    """The settings the API and the worker share: where Floci is and what to use in it.

    Only from_env is used by the applications. Constructing a settings class directly
    may produce Pydantic error text that includes input values, so do not log it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    env_vars: ClassVar[dict[str, str]] = SHARED_ENV_VARS

    aws_endpoint_url: str = Field(min_length=1)
    aws_region: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    s3_bucket: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    dynamodb_table: str = Field(pattern=r"^[A-Za-z0-9_.-]{3,255}$")
    sqs_queue_url: str = Field(min_length=1, max_length=512)

    @field_validator("aws_endpoint_url", mode="after")
    @classmethod
    def _validate_endpoint(cls, v: str) -> str:
        """Accept only http://<allowed host>:4566 and return its canonical form."""
        parsed = _parse_emulator_url(v)
        if parsed.path not in ("", "/"):
            raise ValueError("path must be empty or /")
        canonical = f"http://{parsed.hostname}:{REQUIRED_PORT}"
        if v.rstrip("/").lower() != canonical:
            raise ValueError("URL does not match canonical form")
        return canonical

    @field_validator("sqs_queue_url", mode="after")
    @classmethod
    def _validate_queue_url(cls, v: str) -> str:
        """Accept only http://<allowed host>:4566/<12 digits>/<queue name>, exactly."""
        parsed = _parse_emulator_url(v)
        if not SQS_PATH_PATTERN.fullmatch(parsed.path):
            raise ValueError("path must look like /<12 digits>/<queue name>")
        canonical = f"http://{parsed.hostname}:{REQUIRED_PORT}{parsed.path}"
        if v != canonical:
            raise ValueError("URL does not match canonical form")
        return v

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Self:
        """Load the settings from environment variables.

        Args:
            environ: Mapping of environment variables. Defaults to os.environ.

        Returns:
            Settings instance.

        Raises:
            ConfigError: Names each environment variable and a fixed reason.
                Never includes a value. The original error is not chained.
        """
        if environ is None:
            environ = os.environ

        values = {}
        errors = []
        for field_name, env_name in cls.env_vars.items():
            raw = environ.get(env_name)
            if raw is None or raw == "":
                errors.append(f"{env_name}: missing or empty")
            else:
                values[field_name] = raw

        try:
            settings = cls(**values)
        except ValidationError as e:
            for err in e.errors():
                if err.get("type") == "missing":
                    continue
                loc = err.get("loc", ())
                if loc:
                    env_name = cls.env_vars.get(str(loc[0]), str(loc[0]))
                    errors.append(f"{env_name}: {err.get('msg', 'invalid')}")
            if not errors:
                errors.append("configuration: invalid")
            errors.sort()
            raise ConfigError("; ".join(errors)) from None

        return settings


class Settings(EmulatorSettings):
    """The API's settings: the shared ones plus the API key."""

    env_vars: ClassVar[dict[str, str]] = ENV_VAR_MAP

    api_key: SecretStr

    @field_validator("api_key", mode="after")
    @classmethod
    def _validate_api_key(cls, v: SecretStr) -> SecretStr:
        """Accept 32 to 256 printable ASCII characters with no whitespace."""
        key = v.get_secret_value()
        if not 32 <= len(key) <= 256:
            raise ValueError("length must be 32-256")
        if any(c.isspace() for c in key):
            raise ValueError("must not contain whitespace")
        if not all(c in string.printable for c in key):
            raise ValueError("must be printable ASCII only")
        return v


class WorkerSettings(EmulatorSettings):
    """The worker's settings: the shared ones only. The worker never holds the API key."""
