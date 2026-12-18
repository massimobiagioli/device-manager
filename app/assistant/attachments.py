"""Safe, bounded extraction of optional assistant attachments (in memory only)."""

from __future__ import annotations

import io
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.config import Settings

ALLOWED_UPLOAD_EXTENSIONS = {
    ".txt": "text",
    ".md": "text",
    ".pdf": "pdf",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
}
ALLOWED_CONTENT_TYPES = {
    "text": {
        "text/plain",
        "text/markdown",
        "text/x-markdown",
        "application/octet-stream",
        "",
    },
    "pdf": {"application/pdf", "application/octet-stream", ""},
    "image": {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/webp",
        "application/octet-stream",
        "",
    },
}
MAX_PDF_PAGES = 50
TRUNCATION_MARKER = "\n[Contenuto allegato troncato al limite consentito.]\n"


class AttachmentError(Exception):
    def __init__(self, status_code: int, title: str, detail: str, code: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.code = code


@dataclass(frozen=True)
class ExtractedAttachment:
    filename: str
    kind: str
    text: str
    truncated: bool = False


def _truncate(text: str, max_chars: int) -> tuple[str, bool]:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned, False
    return cleaned[:max_chars].rstrip() + TRUNCATION_MARKER, True


def _extract_pdf(data: bytes, filename: str, max_chars: int) -> tuple[str, bool]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise AttachmentError(
                422,
                "Allegato non valido",
                "Il PDF allegato è protetto da password e non può essere letto.",
                "attachment_invalid",
            )
        chunks: list[str] = []
        total = 0
        for index, page in enumerate(reader.pages):
            if index >= MAX_PDF_PAGES:
                break
            text = page.extract_text() or ""
            if not text.strip():
                continue
            remaining = max_chars - total
            if remaining <= 0:
                break
            chunks.append(text)
            total += len(text)
        extracted = "\n\n".join(chunks).strip()
    except AttachmentError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise AttachmentError(
            422,
            "Allegato non valido",
            "Impossibile leggere il PDF allegato: il file non è valido o è danneggiato.",
            "attachment_invalid",
        ) from exc
    if not extracted:
        raise AttachmentError(
            422,
            "Allegato non valido",
            "Il PDF allegato non contiene testo estraibile.",
            "attachment_invalid",
        )
    return _truncate(extracted, max_chars)


def _extract_image_ocr(data: bytes, max_chars: int) -> tuple[str, bool]:
    binary = shutil.which("tesseract")
    if not binary:
        raise AttachmentError(
            422,
            "OCR non disponibile",
            "OCR immagini non disponibile su questo server (manca tesseract). "
            "Carica un file di testo, Markdown o PDF.",
            "attachment_ocr_unavailable",
        )
    try:
        completed = subprocess.run(
            [binary, "stdin", "stdout", "--psm", "6"],
            input=data,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise AttachmentError(
            422,
            "OCR non riuscito",
            "Impossibile estrarre il testo dall'immagine allegata.",
            "attachment_ocr_failed",
        ) from exc
    if completed.returncode != 0:
        raise AttachmentError(
            422,
            "OCR non riuscito",
            "Impossibile leggere l'immagine allegata: formato non supportato o immagine "
            "illeggibile.",
            "attachment_invalid",
        )
    text = completed.stdout.decode("utf-8", errors="replace").strip()
    if not text:
        raise AttachmentError(
            422,
            "Allegato non valido",
            "Nessun testo riconosciuto nell'immagine allegata.",
            "attachment_invalid",
        )
    return _truncate(text, max_chars)


def extract_upload(
    upload: UploadFile,
    settings: Settings,
) -> ExtractedAttachment | None:
    filename = (upload.filename or "").strip()
    if not filename:
        return None
    safe_name = Path(filename.replace("\\", "/")).name[:180]
    suffix = Path(safe_name).suffix.lower()
    kind = ALLOWED_UPLOAD_EXTENSIONS.get(suffix)
    if kind is None:
        raise AttachmentError(
            422,
            "Tipo di allegato non ammesso",
            "Formato allegato non supportato. Sono ammessi: .txt, .md, .pdf, .png, .jpg, "
            ".jpeg, .webp.",
            "attachment_type_not_allowed",
        )
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES[kind]:
        raise AttachmentError(
            422,
            "Tipo di allegato non ammesso",
            "Il tipo MIME dichiarato per l'allegato non corrisponde a un formato ammesso.",
            "attachment_type_not_allowed",
        )

    max_bytes = settings.assistant_max_upload_bytes
    data = upload.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AttachmentError(
            413,
            "Allegato troppo grande",
            f"L'allegato supera la dimensione massima consentita ({max_bytes // 1024} KB).",
            "attachment_too_large",
        )
    if not data:
        raise AttachmentError(
            422,
            "Allegato non valido",
            "L'allegato è vuoto.",
            "attachment_invalid",
        )

    max_chars = settings.assistant_max_extracted_chars
    if kind == "text":
        try:
            decoded = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AttachmentError(
                422,
                "Allegato non valido",
                "Il file di testo allegato non è in UTF-8 valido.",
                "attachment_invalid",
            ) from exc
        if not decoded.strip():
            raise AttachmentError(
                422,
                "Allegato non valido",
                "Il file di testo allegato è vuoto.",
                "attachment_invalid",
            )
        text, truncated = _truncate(decoded, max_chars)
        return ExtractedAttachment(filename=safe_name, kind=kind, text=text, truncated=truncated)
    if kind == "pdf":
        text, truncated = _extract_pdf(data, safe_name, max_chars)
        return ExtractedAttachment(filename=safe_name, kind=kind, text=text, truncated=truncated)
    text, truncated = _extract_image_ocr(data, max_chars)
    return ExtractedAttachment(filename=safe_name, kind=kind, text=text, truncated=truncated)
