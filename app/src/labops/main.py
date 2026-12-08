from fastapi import FastAPI
from fastapi.responses import JSONResponse

from labops.config import Settings
from labops.storage import Storage, StorageError


def create_app(settings: Settings | None = None, storage: Storage | None = None) -> FastAPI:
    """Create the FastAPI application.

    Args:
        settings: Optional Settings instance. If None, loads from environment.
            ConfigError propagates so the process exits before serving.
        storage: Optional Storage instance. If None, it is built from the settings
            (building the clients makes no network call).

    Returns:
        Configured FastAPI application.
    """
    if settings is None:
        settings = Settings.from_env()
    if storage is None:
        storage = Storage.from_settings(settings)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.storage = storage

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        # A plain def, so FastAPI runs the blocking call in its thread pool.
        try:
            storage.ping()
        except StorageError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ready"})

    return app
