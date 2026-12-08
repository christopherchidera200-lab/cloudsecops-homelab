from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from labops.config import Settings
from labops.reports import router
from labops.storage import Storage, StorageError


async def _invalid_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    """FastAPI's default error body repeats the rejected input. This one never does."""
    return JSONResponse({"detail": "invalid request"}, status_code=422)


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
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.include_router(router)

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
