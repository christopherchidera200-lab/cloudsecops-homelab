import os

import pytest
from fastapi.testclient import TestClient

from labops.config import ConfigError, Settings
from labops.main import create_app
from labops.storage import Storage, StorageError


class FakeStorage:
    """Stands in for Storage so these tests never touch a network."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.pings = 0

    def ping(self) -> None:
        self.pings += 1
        if self.fail:
            raise StorageError("dynamodb get_item failed: SecretLookingDetail")


class TestHealthEndpoints:
    """Health and readiness endpoints."""

    @pytest.fixture
    def storage(self):
        return FakeStorage()

    @pytest.fixture
    def client(self, valid_env, storage):
        settings = Settings.from_env(valid_env)
        return TestClient(create_app(settings, storage=storage))

    def test_healthz_returns_200_ok(self, client, storage):
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert storage.pings == 0

    def test_readyz_returns_200_ready(self, client, storage):
        response = client.get("/readyz")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
        assert storage.pings == 1

    @pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/unknown"])
    def test_disabled_and_unknown_paths_return_404(self, client, path):
        assert client.get(path).status_code == 404

    def test_post_healthz_returns_405(self, client):
        assert client.post("/healthz").status_code == 405

    def test_response_bodies_do_not_contain_endpoint_or_key(self, client):
        for path in ("/healthz", "/readyz"):
            body = client.get(path).text
            assert "4566" not in body
            assert "unit-test-key" not in body

    def test_create_app_with_empty_env_raises_config_error(self, monkeypatch):
        for key in list(os.environ):
            if key.startswith("LABOPS_"):
                monkeypatch.delenv(key, raising=False)
        with pytest.raises(ConfigError):
            create_app()


class TestReadinessWhenStorageFails:
    @pytest.fixture
    def client(self, valid_env):
        settings = Settings.from_env(valid_env)
        return TestClient(create_app(settings, storage=FakeStorage(fail=True)))

    def test_readyz_returns_503_with_a_fixed_body(self, client):
        response = client.get("/readyz")
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable"}

    def test_readyz_does_not_leak_the_error_detail(self, client):
        assert "SecretLookingDetail" not in client.get("/readyz").text

    def test_healthz_stays_ok_when_storage_fails(self, client):
        assert client.get("/healthz").status_code == 200


class TestDefaultStorage:
    def test_create_app_builds_storage_from_settings_without_network(self, valid_env):
        app = create_app(Settings.from_env(valid_env))
        assert isinstance(app.state.storage, Storage)
