"""Persistence backends for Circuit Playbook snapshots.

MagicBox provides RustFS (S3-compatible object storage) at
``https://magicbox.local:9100`` (path-style, ``us-east-1``, ADR-0018). The
production/deployed configuration selects the ``s3`` backend so every Playbook
snapshot (manifest, kit, standalone HTML, PDF) is saved in MagicBox storage.
A local filesystem backend remains available for development and tests.
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.config import Settings


class PlaybookStoreError(Exception):
    """Storage backend failure (never contains credentials)."""


def _snapshot_segments(project_key: str, revision: int, content_hash: str) -> list[str]:
    return [project_key, f"{revision:04d}-{content_hash[:12]}"]


def _object_names(
    manifest: dict[str, Any], html_text: str, pdf_bytes: bytes
) -> dict[str, tuple[bytes, str]]:
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode(
        "utf-8"
    )
    kit_bytes = json.dumps(manifest["kit"], ensure_ascii=False, indent=2, sort_keys=True).encode(
        "utf-8"
    )
    return {
        "manifest.json": (manifest_bytes, "application/json"),
        "kit.json": (kit_bytes, "application/json"),
        "playbook.html": (html_text.encode("utf-8"), "text/html; charset=utf-8"),
        "playbook.pdf": (pdf_bytes, "application/pdf"),
    }


class LocalPlaybookStore:
    backend = "local"

    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def location(self, project_key: str, revision: int, content_hash: str) -> str:
        return str(self.root.joinpath(*_snapshot_segments(project_key, revision, content_hash)))

    def write_snapshot(
        self,
        *,
        project_key: str,
        revision: int,
        content_hash: str,
        manifest: dict[str, Any],
        html_text: str,
        pdf_bytes: bytes,
    ) -> str:
        snapshot_dir = Path(self.location(project_key, revision, content_hash))
        temp_dir = self.root / project_key / f".tmp-{uuid.uuid4().hex}"
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            temp_dir.mkdir(parents=True, exist_ok=False)
            objects = _object_names(manifest, html_text, pdf_bytes)
            for name, (payload, _content_type) in objects.items():
                (temp_dir / name).write_bytes(payload)
            if snapshot_dir.exists():
                shutil.rmtree(snapshot_dir)
            os.replace(temp_dir, snapshot_dir)
            return str(snapshot_dir)
        except OSError as exc:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise PlaybookStoreError("filesystem write failed") from exc

    def delete_snapshot(self, storage_path: str | None) -> None:
        if not storage_path:
            return
        try:
            root = self.root.resolve()
            path = Path(storage_path).resolve()
            if path.is_dir() and (path == root or root in path.parents):
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


class S3PlaybookStore:
    """RustFS / S3-compatible snapshot store (path-style, SigV4)."""

    backend = "s3"

    def __init__(
        self,
        *,
        endpoint_url: str,
        region: str,
        bucket: str,
        prefix: str,
        access_key: str,
        secret_key: str,
        ca_path: str = "",
        path_style: bool = True,
        auto_create_bucket: bool = True,
        client: Any | None = None,
    ) -> None:
        self.endpoint_url = endpoint_url.rstrip("/")
        self.region = region
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.access_key = access_key
        self.secret_key = secret_key
        self.ca_path = ca_path
        self.path_style = path_style
        self.auto_create_bucket = auto_create_bucket
        self._client = client

    def _build_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover - boto3 is a pinned dependency
            raise PlaybookStoreError("S3 client unavailable") from exc
        verify: bool | str = True
        if self.ca_path:
            if not Path(self.ca_path).is_file():
                raise PlaybookStoreError("S3 CA bundle missing")
            verify = self.ca_path
        try:
            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                region_name=self.region,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                verify=verify,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path" if self.path_style else "auto"},
                    connect_timeout=5,
                    read_timeout=30,
                    retries={"max_attempts": 2, "mode": "standard"},
                ),
            )
        except Exception as exc:
            raise PlaybookStoreError("S3 client configuration failed") from exc
        return self._client

    def _base_key(self, project_key: str, revision: int, content_hash: str) -> str:
        segments = _snapshot_segments(project_key, revision, content_hash)
        return "/".join([part for part in [self.prefix, *segments] if part])

    def location(self, project_key: str, revision: int, content_hash: str) -> str:
        return f"s3://{self.bucket}/{self._base_key(project_key, revision, content_hash)}"

    @staticmethod
    def _error_code(exc: Exception) -> str:
        response = getattr(exc, "response", None) or {}
        error = response.get("Error") or {}
        code = str(error.get("Code") or "")
        status = (response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
        if not code and status == 404:
            return "404"
        return code

    def _put_objects(self, base_key: str, objects: dict[str, tuple[bytes, str]]) -> None:
        client = self._build_client()
        for name in ("kit.json", "playbook.html", "playbook.pdf", "manifest.json"):
            payload, content_type = objects[name]
            client.put_object(
                Bucket=self.bucket,
                Key=f"{base_key}/{name}",
                Body=payload,
                ContentType=content_type,
            )

    def _create_bucket(self) -> None:
        client = self._build_client()
        kwargs: dict[str, Any] = {"Bucket": self.bucket}
        if self.region and self.region != "us-east-1":
            kwargs["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
        client.create_bucket(**kwargs)

    def write_snapshot(
        self,
        *,
        project_key: str,
        revision: int,
        content_hash: str,
        manifest: dict[str, Any],
        html_text: str,
        pdf_bytes: bytes,
    ) -> str:
        base_key = self._base_key(project_key, revision, content_hash)
        objects = _object_names(manifest, html_text, pdf_bytes)
        try:
            try:
                self._put_objects(base_key, objects)
            except Exception as exc:
                if self.auto_create_bucket and self._error_code(exc) in {
                    "NoSuchBucket",
                    "404",
                    "NotFound",
                }:
                    self._create_bucket()
                    self._put_objects(base_key, objects)
                else:
                    raise
        except Exception as exc:
            self.delete_snapshot(f"s3://{self.bucket}/{base_key}")
            raise PlaybookStoreError("object storage write failed") from exc
        return self.location(project_key, revision, content_hash)

    def delete_snapshot(self, storage_path: str | None) -> None:
        if not storage_path:
            return
        parsed = urlparse(storage_path)
        if parsed.scheme != "s3":
            return
        bucket = parsed.netloc
        key = parsed.path.lstrip("/").rstrip("/")
        if not bucket or not key:
            return
        try:
            client = self._build_client()
            for name in ("manifest.json", "kit.json", "playbook.html", "playbook.pdf"):
                try:
                    client.delete_object(Bucket=bucket, Key=f"{key}/{name}")
                except Exception:
                    continue
        except PlaybookStoreError:
            pass


def build_playbook_store(settings: Settings) -> LocalPlaybookStore | S3PlaybookStore:
    backend = (settings.playbook_storage_backend or "local").strip().lower()
    if backend == "local":
        return LocalPlaybookStore(settings.playbook_storage_dir)
    if backend != "s3":
        raise PlaybookStoreError("unsupported storage backend")
    if not settings.playbook_s3_bucket.strip():
        raise PlaybookStoreError("S3 bucket missing")
    access_key = settings.playbook_s3_access_key.strip()
    secret_key = settings.playbook_s3_secret_key.get_secret_value().strip()
    if not access_key or not secret_key:
        raise PlaybookStoreError("S3 credentials missing")
    parsed = urlparse(settings.playbook_s3_endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise PlaybookStoreError("S3 endpoint invalid")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise PlaybookStoreError("S3 endpoint must use HTTPS")
    return S3PlaybookStore(
        endpoint_url=settings.playbook_s3_endpoint,
        region=settings.playbook_s3_region,
        bucket=settings.playbook_s3_bucket.strip(),
        prefix=settings.playbook_s3_prefix,
        access_key=settings.playbook_s3_access_key.strip(),
        secret_key=settings.playbook_s3_secret_key.get_secret_value(),
        ca_path=settings.playbook_s3_ca_path,
        path_style=settings.playbook_s3_path_style,
        auto_create_bucket=settings.playbook_s3_auto_create_bucket,
    )
