"""Private Supabase Storage bucket: documents/<owner_user_id>/<packet_id>/<safe_filename>.

Uses the service-role key, so it must only ever run server-side. The bucket must be created as
private; the browser never gets a bucket URL, only bytes proxied by the API after an owner check.
"""

from pathlib import Path
from urllib.parse import quote

import httpx

from finai.storage import StorageError, check_id, safe_filename


class SupabaseStorage:
    backend = "supabase"

    def __init__(self, url: str, key: str, bucket: str, client: httpx.Client | None = None):
        if not (url and key and bucket):
            raise StorageError(
                "STORAGE_BACKEND=supabase needs SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and "
                "SUPABASE_STORAGE_BUCKET."
            )
        self.base, self.bucket = url.rstrip("/") + "/storage/v1", bucket
        self.http = client or httpx.Client(timeout=30)
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}"}

    def _key(self, owner: str, packet: str, name: str) -> str:
        if name != safe_filename(name):
            raise StorageError("Invalid filename.")
        return "/".join(quote(p, safe="") for p in (check_id(owner), check_id(packet), name))

    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            extra = kw.pop("headers", {})
            r = self.http.request(method, self.base + path, headers={**self.headers, **extra}, **kw)
        except httpx.HTTPError:
            raise StorageError("Document storage is unreachable.") from None
        if r.status_code >= 400:
            raise StorageError(f"Document storage refused the request ({r.status_code}).")
        return r

    def put(self, owner_user_id, packet_id, filename, data):
        k = self._key(owner_user_id, packet_id, filename)
        self._call(
            "POST",
            f"/object/{self.bucket}/{k}",
            content=data,
            headers={
                **self.headers,
                "x-upsert": "false",
                "Content-Type": "application/octet-stream",
            },
        )
        return f"{self.bucket}/{owner_user_id}/{packet_id}/{filename}"

    def get(self, owner_user_id, packet_id, filename):
        k = self._key(owner_user_id, packet_id, filename)
        return self._call("GET", f"/object/authenticated/{self.bucket}/{k}").content

    def delete(self, owner_user_id, packet_id, filename):
        k = self._key(owner_user_id, packet_id, filename)
        try:
            self._call("DELETE", f"/object/{self.bucket}/{k}")
        except StorageError:
            pass  # already gone

    def signed_upload(self, owner_user_id, packet_id, filename):
        """One-time URL the browser PUTs a file to (for files above the direct-upload cap)."""
        k = self._key(owner_user_id, packet_id, filename)
        r = self._call("POST", f"/object/upload/sign/{self.bucket}/{k}")
        return self.base + r.json()["url"]

    def usage(self):
        return {"backend": "supabase", "bucket": self.bucket}

    def signed_url(self, owner_user_id, packet_id, filename, expires_in=300):
        k = self._key(owner_user_id, packet_id, filename)
        r = self._call("POST", f"/object/sign/{self.bucket}/{k}", json={"expiresIn": expires_in})
        return self.base + r.json()["signedURL"]

    def materialize(self, owner_user_id, packet_id, filenames, cache):
        d = Path(cache) / check_id(owner_user_id) / check_id(packet_id)
        d.mkdir(parents=True, exist_ok=True)
        for n in filenames:
            if not (d / n).exists():
                (d / n).write_bytes(self.get(owner_user_id, packet_id, n))
        return d
