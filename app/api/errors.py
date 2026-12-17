"""RFC 7807 Problem Details error handling for the REST API."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.logging import get_logger, sanitize_text

logger = get_logger(__name__)


class ProblemException(Exception):
    def __init__(
        self,
        status_code: int,
        title: str,
        detail: str,
        code: str,
        *,
        type_uri: str = "about:blank",
        headers: dict[str, str] | None = None,
        extensions: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.code = code
        self.type_uri = type_uri
        self.headers = headers
        self.extensions = extensions


def problem_response(
    *,
    status_code: int,
    title: str,
    detail: str,
    code: str,
    type_uri: str = "about:blank",
    headers: dict[str, str] | None = None,
    extensions: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": type_uri,
        "title": title,
        "status": status_code,
        "detail": detail,
        "code": code,
    }
    if extensions:
        body.update(extensions)
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type="application/problem+json",
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemException)
    async def _problem_exception_handler(request: Request, exc: ProblemException) -> JSONResponse:
        return problem_response(
            status_code=exc.status_code,
            title=exc.title,
            detail=exc.detail,
            code=exc.code,
            type_uri=exc.type_uri,
            headers=exc.headers,
            extensions=exc.extensions,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {"loc": [str(part) for part in error.get("loc", [])], "msg": error.get("msg", "")}
            for error in exc.errors()
        ]
        return problem_response(
            status_code=422,
            title="Request validation error",
            detail="Request parameters or body failed validation.",
            code="invalid_request",
            extensions={"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        titles = {
            404: "Not found",
            405: "Method not allowed",
        }
        status_code = exc.status_code
        detail = str(exc.detail) if exc.detail else "HTTP error"
        return problem_response(
            status_code=status_code,
            title=titles.get(status_code, "HTTP error"),
            detail=detail,
            code=f"http_{status_code}",
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled API error",
            extra={
                "event": "api_unhandled_error",
                "path": str(request.url.path),
                "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
            },
        )
        return problem_response(
            status_code=500,
            title="Internal server error",
            detail="An unexpected error occurred while processing the request.",
            code="internal_error",
        )
