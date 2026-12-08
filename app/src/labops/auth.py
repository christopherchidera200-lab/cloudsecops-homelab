import hmac

from fastapi import Header, HTTPException, Request


def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None),
) -> None:
    """Refuse the request unless X-API-Key matches the configured key.

    Both values are compared as bytes with hmac.compare_digest, so the comparison takes
    the same time wherever they differ and a non-ASCII header cannot raise an error.
    A missing key and a wrong key get exactly the same answer.
    """
    expected = request.app.state.settings.api_key.get_secret_value().encode("utf-8")
    provided = (x_api_key or "").encode("utf-8")
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="unauthorized")
