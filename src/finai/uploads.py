"""Upload validation: extension, declared MIME, magic bytes, size, safe filename."""

import json
from pathlib import Path

from finai.storage import safe_filename

TYPES = {  # extension -> (allowed declared MIME types, magic-byte check)
    ".pdf": ({"application/pdf"}, lambda b: b.startswith(b"%PDF-")),
    ".png": ({"image/png"}, lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    ".jpg": ({"image/jpeg"}, lambda b: b.startswith(b"\xff\xd8\xff")),
    ".jpeg": ({"image/jpeg"}, lambda b: b.startswith(b"\xff\xd8\xff")),
    ".txt": ({"text/plain"}, lambda b: _utf8(b)),
    ".json": ({"application/json", "text/json"}, lambda b: _json(b)),
}
NEUTRAL = {"", "application/octet-stream"}  # browsers that do not know the type


class UploadError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _utf8(b: bytes) -> bool:
    try:
        b.decode("utf-8")
        return b"\x00" not in b
    except UnicodeDecodeError:
        return False


def _json(b: bytes) -> bool:
    try:
        json.loads(b.decode("utf-8"))
        return True
    except ValueError:
        return False


def mime_for(ext: str) -> str:
    return sorted(TYPES[ext][0])[0]


def check_type(filename: str, content_type: str | None, size: int, limit: int) -> tuple[str, str]:
    """Pre-flight (no bytes needed): returns (safe filename, canonical mime)."""
    name = safe_filename(filename)
    ext = Path(name).suffix.lower()
    if ext not in TYPES:
        raise UploadError(400, f"{name[:50]}: type not accepted (use PDF, PNG, JPG, TXT, JSON).")
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct not in NEUTRAL and ct not in TYPES[ext][0]:
        raise UploadError(415, f"{name[:50]}: declared type does not match the file extension.")
    if size <= 0:
        raise UploadError(400, f"{name[:50]} is empty.")
    if size > limit:
        raise UploadError(413, f"{name[:50]} is over {limit // (1024 * 1024)} MB.")
    return name, mime_for(ext)


def validate(filename: str, content_type: str | None, data: bytes, limit: int) -> tuple[str, str]:
    name, mime = check_type(filename, content_type, len(data), limit)
    if not TYPES[Path(name).suffix.lower()][1](data):
        raise UploadError(415, f"{name[:50]}: the file content does not match its type.")
    return name, mime
