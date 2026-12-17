"""Static serving for the built React SPA and SPA deep-link fallback."""

from __future__ import annotations

import errno
import stat
from pathlib import Path

import anyio
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

RESERVED_PREFIXES = ("api/", "api", "health", "docs", "redoc", "openapi.json")
INDEX_HEADERS = {"Cache-Control": "no-cache, no-store, must-revalidate"}
ASSET_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}


class SPAStaticFiles(StaticFiles):
    """Serve built assets; fall back to index.html only for client-side routes.

    Missing hashed assets and unknown API paths never receive HTML.
    """

    def __init__(self, *, directory: str | Path, **kwargs) -> None:
        super().__init__(directory=str(directory), html=True, **kwargs)
        self.index_path = Path(directory) / "index.html"

    def _index_response(self) -> Response:
        if not self.index_path.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(
            self.index_path,
            media_type="text/html; charset=utf-8",
            headers=INDEX_HEADERS,
        )

    async def get_response(self, path: str, scope: Scope) -> Response:
        if scope["method"] not in ("GET", "HEAD"):
            raise HTTPException(status_code=405, headers={"Allow": "GET, HEAD"})
        normalized = path.lstrip("/")
        if normalized in ("", ".", "index.html"):
            return self._index_response()
        if any(
            normalized == prefix or normalized.startswith(prefix + "/")
            for prefix in RESERVED_PREFIXES
        ):
            raise HTTPException(status_code=404)
        if normalized.startswith("assets/") or "." in normalized.rsplit("/", 1)[-1]:
            try:
                full_path, stat_result = await anyio.to_thread.run_sync(
                    self.lookup_path, normalized
                )
            except PermissionError as exc:
                raise HTTPException(status_code=401) from exc
            except OSError as exc:
                if exc.errno == errno.ENAMETOOLONG:
                    raise HTTPException(status_code=404) from exc
                raise
            except ValueError as exc:
                raise HTTPException(status_code=404) from exc
            if stat_result is not None and stat.S_ISREG(stat_result.st_mode):
                headers = ASSET_HEADERS if normalized.startswith("assets/") else None
                return FileResponse(full_path, stat_result=stat_result, headers=headers)
            raise HTTPException(status_code=404)
        # Client-side route such as /devices/<id> or /commands/<id>: SPA shell.
        return self._index_response()


def mount_frontend(app: FastAPI, dist_dir: str | Path) -> bool:
    """Mount the SPA when a built dist directory is present."""
    directory = Path(dist_dir)
    if not directory.is_dir():
        return False
    if not (directory / "index.html").is_file():
        return False
    app.mount("/", SPAStaticFiles(directory=directory), name="frontend")
    return True
