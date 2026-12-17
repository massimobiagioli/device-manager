"""Defense-in-depth HTTP security middleware for the web console and API."""

from __future__ import annotations

import base64
import binascii
import hmac
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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
_PUBLIC_HEALTH_PATHS = {"/health", "/health/live", "/health/ready"}
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_SAFE_FETCH_SITES = {"same-origin", "none"}


def _basic_credentials(header: str) -> tuple[str, str] | None:
    """Decode an HTTP Basic credentials header without logging its value."""
    if not header.lower().startswith("basic "):
        return None
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
    except binascii.Error, UnicodeDecodeError, ValueError:
        return None
    username, separator, password = decoded.partition(":")
    if not separator:
        return None
    return username, password


def _apply_headers(response: Any, path: str) -> None:
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if path not in _DOC_PATHS:
        response.headers.setdefault("Content-Security-Policy", _CSP)


def _origin_matches_request(origin: str, request: Request) -> bool:
    """Check Origin against Host / gateway-forwarded host (same-origin only)."""
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    origin_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    candidates = [
        request.headers.get("host", ""),
        request.headers.get("x-forwarded-host", ""),
    ]
    for candidate in candidates:
        host_value = candidate.split(",")[0].strip()
        if not host_value:
            continue
        host_parsed = urlsplit(f"//{host_value}")
        if not host_parsed.hostname:
            continue
        if host_parsed.hostname.lower() != parsed.hostname.lower():
            continue
        host_port = host_parsed.port or (443 if parsed.scheme == "https" else 80)
        if host_port == origin_port:
            return True
    return False


def _csrf_problem(detail: str, code: str, path: str) -> JSONResponse:
    response = problem_response(
        status_code=403,
        title="Request rejected",
        detail=detail,
        code=code,
    )
    _apply_headers(response, path)
    return response


def _payload_too_large(max_bytes: int, path: str) -> JSONResponse:
    response = problem_response(
        status_code=413,
        title="Payload too large",
        detail=f"Request body exceeds the maximum allowed size of {max_bytes} bytes.",
        code="payload_too_large",
    )
    _apply_headers(response, path)
    return response


class RequestBodyLimitMiddleware:
    """Enforce the write-body limit for both declared and chunked requests.

    Buffers at most ``max_bytes`` bytes in memory before handing the replayable
    body to the application, so a missing/spoofed Content-Length cannot bypass
    the limit.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max(0, int(max_bytes))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or scope.get("method") not in _UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        raw_length = headers.get("content-length")
        if raw_length is not None:
            try:
                declared = int(raw_length)
            except ValueError:
                declared = -1
            if declared > self.max_bytes:
                response = _payload_too_large(self.max_bytes, str(scope.get("path", "")))
                await response(scope, receive, send)
                return

        body = bytearray()
        more_body = True
        while more_body:
            message: Message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_bytes:
                response = _payload_too_large(self.max_bytes, str(scope.get("path", "")))
                await response(scope, receive, send)
                return
            body.extend(chunk)
            more_body = bool(message.get("more_body", False))

        delivered = False

        async def replay_receive() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)


def install_security_middleware(app: FastAPI, settings: Settings) -> None:
    """Add auth, CSRF checks, body limits and security headers."""
    # Added first so the auth/headers BaseHTTP middleware below wraps it and
    # unauthenticated requests get 401 before body inspection.
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=settings.max_request_body_bytes)

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        if settings.api_auth_enabled and request.url.path not in _PUBLIC_HEALTH_PATHS:
            credentials = _basic_credentials(request.headers.get("authorization", ""))
            expected_user = settings.api_auth_username
            expected_password = settings.api_auth_password.get_secret_value()
            valid = (
                credentials is not None
                and hmac.compare_digest(
                    credentials[0].encode("utf-8"), expected_user.encode("utf-8")
                )
                and hmac.compare_digest(
                    credentials[1].encode("utf-8"), expected_password.encode("utf-8")
                )
            )
            if not valid:
                response = problem_response(
                    status_code=401,
                    title="Authentication required",
                    detail="Valid operator credentials are required.",
                    code="unauthorized",
                    headers={"WWW-Authenticate": 'Basic realm="Device Manager"'},
                )
                _apply_headers(response, request.url.path)
                return response
            request.state.authenticated_operator = credentials[0]

        if settings.csrf_protection_enabled and request.method in _UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and not _origin_matches_request(origin, request):
                return _csrf_problem(
                    "Origin is not allowed for state-changing requests.",
                    "cross_origin_rejected",
                    request.url.path,
                )
            fetch_site = request.headers.get("sec-fetch-site")
            if fetch_site and fetch_site.lower() not in _SAFE_FETCH_SITES:
                return _csrf_problem(
                    "Cross-site requests are not allowed for state-changing operations.",
                    "cross_origin_rejected",
                    request.url.path,
                )
            token = request.headers.get(settings.csrf_header_name)
            if token != settings.csrf_header_value:
                return _csrf_problem(
                    f"Missing or invalid {settings.csrf_header_name} header.",
                    "csrf_validation_failed",
                    request.url.path,
                )

        if request.method in _UNSAFE_METHODS:
            raw_length = request.headers.get("content-length")
            if raw_length is not None:
                try:
                    content_length = int(raw_length)
                except ValueError:
                    content_length = 0
                if content_length > settings.max_request_body_bytes:
                    response = _payload_too_large(settings.max_request_body_bytes, request.url.path)
                    return response

        response = await call_next(request)
        _apply_headers(response, request.url.path)
        return response
