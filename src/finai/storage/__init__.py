"""Document storage seam. `STORAGE_BACKEND=local` (default) or `supabase` (private bucket)."""

import re
from pathlib import Path
from typing import Protocol

from finai.config import Settings

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class StorageError(Exception):
    pass


def safe_filename(name: str) -> str:
    """Strip any path, keep [A-Za-z0-9._-], never start with a dot."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", Path((name or "").replace("\\", "/")).name).lstrip(".")
    stem, dot, ext = base.rpartition(".")
    return f"{stem[:90]}.{ext[:10]}" if dot and stem else (base[:100] or "file")


def check_id(v: str) -> str:
    if not _ID.match(v or ""):
        raise StorageError("Invalid storage id.")
    return v


class DocumentStorage(Protocol):
    backend: str

    def put(self, owner_user_id: str, packet_id: str, filename: str, data: bytes) -> str:
        """Store bytes and return the storage key."""

    def get(self, owner_user_id: str, packet_id: str, filename: str) -> bytes: ...

    def delete(self, owner_user_id: str, packet_id: str, filename: str) -> None:
        """Remove one object; a missing object is not an error."""

    def signed_url(
        self, owner_user_id: str, packet_id: str, filename: str, expires_in: int = 300
    ) -> str | None:
        """Short-lived direct URL, or None when the backend has none (local)."""

    def materialize(
        self, owner_user_id: str, packet_id: str, filenames: list[str], cache: Path
    ) -> Path:
        """A folder holding the packet's files, for the citation snippet reader."""


def make_storage(cfg: Settings) -> DocumentStorage:
    if cfg.storage_backend == "local":
        from finai.storage.local import LocalStorage

        return LocalStorage(cfg.uploads_dir)
    if cfg.storage_backend == "supabase":
        from finai.storage.supabase import SupabaseStorage

        return SupabaseStorage(cfg.supabase_url, cfg.supabase_key, cfg.supabase_bucket)
    raise StorageError("STORAGE_BACKEND must be 'local' or 'supabase'.")
