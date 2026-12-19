from pathlib import Path

from finai.storage import StorageError, check_id, safe_filename


class LocalStorage:
    """<root>/<owner_user_id>/<packet_id>/<filename>. Keep root outside web/ and out of git."""

    backend = "local"

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def _dir(self, owner: str, packet: str) -> Path:
        return self.root / check_id(owner) / check_id(packet)

    def _path(self, owner: str, packet: str, name: str) -> Path:
        if name != safe_filename(name):
            raise StorageError("Invalid filename.")
        return self._dir(owner, packet) / name

    def put(self, owner_user_id, packet_id, filename, data):
        p = self._path(owner_user_id, packet_id, filename)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return f"{owner_user_id}/{packet_id}/{filename}"

    def get(self, owner_user_id, packet_id, filename):
        p = self._path(owner_user_id, packet_id, filename)
        if not p.is_file():
            raise StorageError("Document not found.")
        return p.read_bytes()

    def delete(self, owner_user_id, packet_id, filename):
        self._path(owner_user_id, packet_id, filename).unlink(missing_ok=True)

    def signed_upload(self, owner_user_id, packet_id, filename):
        return None  # no direct-to-bucket path locally: uploads go through the API

    def usage(self):
        files = [p for p in self.root.rglob("*") if p.is_file()] if self.root.exists() else []
        return {
            "backend": "local",
            "objects": len(files),
            "bytes": sum(p.stat().st_size for p in files),
        }

    def signed_url(self, owner_user_id, packet_id, filename, expires_in=300):
        return None

    def materialize(self, owner_user_id, packet_id, filenames, cache):
        return self._dir(owner_user_id, packet_id)
