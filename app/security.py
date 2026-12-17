"""Defense-in-depth HTTP security middleware for the web console and API."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import problem_response
from app.config import Settings

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
_DOC_PATHS = {"/docs", "/redoc", "/openapi.json"}


def _apply_headers(response: JSONResponse, path: str) -> None:
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if path not in _DOC_PATHS:
        response.headers.setdefault("Content-Security-Policy", _CSP)


def install_security_middleware(app: FastAPI, settings: Settings) -> None:
    """Add security headers and reject oversized write request bodies."""

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH"}:
            raw_length = request.headers.get("content-length")
            if raw_length is not None:
                try:
                    content_length = int(raw_length)
                except ValueError:
                    content_length = 0
                if content_length > settings.max_request_body_bytes:
                    response = problem_response(
                        status_code=413,
                        title="Payload too large",
                        detail=(
                            "Request body exceeds the maximum allowed size of "
                            f"{settings.max_request_body_bytes} bytes."
                        ),
                        code="payload_too_large",
                    )
                    _apply_headers(response, request.url.path)
                    return response

        response = await call_next(request)
        _apply_headers(response, request.url.path)
        return response
