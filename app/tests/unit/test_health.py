import os

import pytest
from fastapi.testclient import TestClient

from labops.config import ConfigError, Settings
from labops.main import create_app


class TestHealthEndpoints:
    """Health and readiness endpoints."""

    @pytest.fixture
    def client(self, valid_env):
        settings = Settings.from_env(valid_env)
        return TestClient(create_app(settings))

    def test_healthz_returns_200_ok(self, client):
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    def test_readyz_returns_200_ready(self, client):
        response = client.get("/readyz")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}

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
