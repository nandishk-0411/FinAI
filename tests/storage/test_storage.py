import httpx
import pytest

from finai.config import Settings
from finai.storage import StorageError, make_storage, safe_filename
from finai.storage.local import LocalStorage
from finai.storage.supabase import SupabaseStorage


@pytest.mark.parametrize(
    "raw,want",
    [
        ("scan (1).pdf", "scan_1_.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\x\\a b.json", "a_b.json"),
        (".hidden.txt", "hidden.txt"),
        ("", "file"),
        ("नमस्ते.png", "_.png"),
    ],
)
def test_safe_filename(raw, want):
    assert safe_filename(raw) == want


def test_local_roundtrip_and_traversal(tmp_path):
    s = LocalStorage(tmp_path / "up")
    assert s.put("u1", "PKT-aaaa1111", "a.txt", b"hi") == "u1/PKT-aaaa1111/a.txt"
    assert s.get("u1", "PKT-aaaa1111", "a.txt") == b"hi"
    assert (
        s.materialize("u1", "PKT-aaaa1111", ["a.txt"], tmp_path)
        == tmp_path / "up" / "u1" / "PKT-aaaa1111"
    )
    for bad in (
        ("..", "PKT-aaaa1111", "a.txt"),
        ("u1", "../x", "a.txt"),
        ("u1", "PKT-aaaa1111", "../a.txt"),
    ):
        with pytest.raises(StorageError):
            s.put(*bad, b"x")
    with pytest.raises(StorageError):
        s.get("u1", "PKT-aaaa1111", "missing.txt")


def fake_supabase(calls, fail=False):
    def handler(req: httpx.Request):
        calls.append((req.method, req.url.path, dict(req.headers), req.content))
        if fail:
            return httpx.Response(500)
        if "/object/sign/" in req.url.path:
            return httpx.Response(
                200, json={"signedURL": "/object/sign/documents/u1/p/a.txt?token=T"}
            )
        if req.method == "GET":
            return httpx.Response(200, content=b"cloud-bytes")
        return httpx.Response(200, json={"Key": "ok"})

    return SupabaseStorage(
        "https://x.supabase.co",
        "SRK",
        "documents",
        httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_supabase_private_bucket_paths_and_auth():
    calls = []
    s = fake_supabase(calls)
    assert s.put("u1", "PKT-aaaa1111", "a.txt", b"hi") == "documents/u1/PKT-aaaa1111/a.txt"
    m, path, hdr, body = calls[-1]
    assert (m, path) == (
        "POST",
        "/storage/v1/object/documents/u1/PKT-aaaa1111/a.txt",
    ) and body == b"hi"
    assert hdr["authorization"] == "Bearer SRK" and hdr["x-upsert"] == "false"
    assert s.get("u1", "PKT-aaaa1111", "a.txt") == b"cloud-bytes"
    assert (
        calls[-1][1] == "/storage/v1/object/authenticated/documents/u1/PKT-aaaa1111/a.txt"
    )  # never /public/
    assert s.signed_url("u1", "p", "a.txt").endswith(
        "/storage/v1/object/sign/documents/u1/p/a.txt?token=T"
    )
    assert all("/public/" not in c[1] for c in calls)


def test_supabase_errors_and_config(tmp_path):
    with pytest.raises(StorageError):
        fake_supabase([], fail=True).get("u1", "p", "a.txt")
    with pytest.raises(StorageError):
        SupabaseStorage("", "", "documents")
    with pytest.raises(StorageError):
        make_storage(Settings(storage_backend="nope"))
    assert make_storage(Settings(storage_backend="local", uploads_dir=tmp_path)).backend == "local"
    got = make_storage(
        Settings(storage_backend="supabase", supabase_url="https://x.supabase.co", supabase_key="k")
    )
    assert got.backend == "supabase"
    d = fake_supabase([]).materialize("u1", "p", ["a.txt"], tmp_path)
    assert (d / "a.txt").read_bytes() == b"cloud-bytes"
