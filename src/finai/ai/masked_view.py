"""Server-generated redacted derivatives for the officer portal.

Officers normally see ONLY these. The output is image-only and built default-deny from a blank page
(`finai.ai.redact_derivative`). Originals are never returned by this module's endpoint.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from finai.ids import opaque_id
from finai.redaction import is_figure, safe_text

IMAGE_EXT = {".png", ".jpg", ".jpeg"}
GENERATOR = "allowlist-6"  # a new id, so copies cached by the older detector are never served again


def make_derivative(name: str, data: bytes, *, forbidden: tuple[str, ...] = ()):
    """(bytes, media_type, report). There is no weaker fallback: if the redactor cannot run, the
    caller shows nothing."""
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf" or suffix in IMAGE_EXT:
        from finai.ai.redact_derivative import make_redacted_derivative

        out, media, rep = make_redacted_derivative(name, data, forbidden=forbidden)
    else:  # text and JSON: the same default-deny rule, never the original bytes
        out = safe_text(data.decode("utf-8", "ignore")).encode()
        media, rep = "text/plain; charset=utf-8", {"status": "ok", "pages": 1, "boxes": {}}
    withheld = rep.get("residual_pages", [])
    return out, media, {**rep, "withheld_pages": withheld, "generator": GENERATOR}


def cached_derivative(
    svc, app_id: str, doc: dict, facts_ext: dict | None
) -> tuple[bytes, str, dict]:
    """The redacted derivative of one document version, generated once and kept in the database."""
    rows = svc.db.run(
        "SELECT * FROM derivative_cache WHERE document_id=? AND document_sha256=? AND generator=?",
        (doc["id"], doc["sha256"], GENERATOR),
    )
    if rows:
        r = rows[0]
        return (
            bytes(r["data"]),
            r["media_type"],
            json.loads(r["report_json"] or "{}") | {"cached": True},
        )
    data = svc.file_bytes(doc)
    if hashlib.sha256(data).hexdigest() != doc["sha256"]:
        raise ValueError("checksum mismatch")
    forbidden = tuple(
        f["observed"]
        for f in (facts_ext or {}).get("fields", [])
        if f.get("observed") and not is_figure(f["name"], f["observed"])
    )
    out, media, rep = make_derivative(doc["original_filename"], data, forbidden=forbidden)
    svc.db.run(
        "INSERT INTO derivative_cache(id,application_id,document_id,document_sha256,generator,media_type,data,report_json,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id,document_sha256,generator) DO NOTHING",
        (
            opaque_id("drv"),
            app_id,
            doc["id"],
            doc["sha256"],
            GENERATOR,
            media,
            out,
            json.dumps(rep),
            datetime.now(UTC).isoformat(),
        ),
    )
    return out, media, rep
