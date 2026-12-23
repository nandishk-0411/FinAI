"""Replacing ONE document of a case without redoing the rest.

What happens, in one transaction (the old file is never deleted):
 - the old `documents` row is marked superseded and a `document_versions` lineage row records both
   versions (old status `superseded`, new `current`);
 - its stored extraction is marked `superseded`, so it no longer feeds any check;
 - case-level results (checks, investigation, briefing) are marked `stale_replaced`, not deleted:
   they depend on every document, so they must be recomputed, but unaffected documents keep their
   completed extractions (idempotent by sha256 + pipeline version);
 - exactly one new job is queued, for the new file. When it finishes, the worker reuses the other
   documents' extractions and recomputes only the case-level stages;
 - the owner and the assigned officer get notification rows; the owner gets an automatic status
   message; the supervisor run restarts so the case report hook is refreshed.
"""

from __future__ import annotations

from datetime import UTC, datetime

from finai import uploads
from finai.applications import AppError, _opaque_id
from finai.ids import opaque_id
from finai.storage import StorageError


def _now() -> str:
    return datetime.now(UTC).isoformat()


def replace_document(
    svc,
    owner,
    app_id: str,
    old_doc_id: str,
    filename: str,
    content_type: str | None,
    data: bytes,
    *,
    stored_id: str | None = None,
) -> dict:
    app = svc.get_for(owner, app_id)
    if app["owner_user_id"] != owner.id:
        raise AppError(403, "Only the application owner can replace documents.")
    if app["status"] == "decided":
        raise AppError(409, "This application has been decided; documents are locked.")
    old = svc.doc_row(old_doc_id)
    if old["application_id"] != app_id or old["owner_user_id"] != owner.id:
        raise AppError(404, "Unknown document.")
    if old.get("superseded_at"):
        raise AppError(409, "That document was already replaced; replace the current version.")
    limit = svc.cfg.signed_upload_max if stored_id else svc.cfg.direct_upload_max
    try:
        name, mime = uploads.validate(filename, content_type, data, limit)
    except uploads.UploadError as e:
        raise AppError(e.status, e.message) from None
    import hashlib

    sha = hashlib.sha256(data).hexdigest()
    new_id = stored_id or _opaque_id("doc")
    key = f"{new_id}_{name}"
    try:
        path = (
            f"{svc.cfg.supabase_bucket}/{owner.id}/{app_id}/{key}"
            if stored_id
            else svc.storage.put(owner.id, app_id, key, data)
        )
    except StorageError as e:
        raise AppError(503, str(e)) from None
    now = _now()
    try:
        with svc.db.tx(f"docs:{app_id}"):
            if any(d["sha256"] == sha for d in svc.documents(app_id)):
                raise AppError(409, "That exact file is already in this application.")
            svc.db.run(
                "INSERT INTO documents(id,application_id,owner_user_id,original_filename,storage_path,mime_type,"
                "size_bytes,sha256,created_at,stage,stage_at,replaces_document_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    new_id,
                    app_id,
                    owner.id,
                    name,
                    path,
                    mime,
                    len(data),
                    sha,
                    now,
                    "saved",
                    now,
                    old_doc_id,
                ),
            )
            svc.db.run("UPDATE documents SET superseded_at=? WHERE id=?", (now, old_doc_id))
            v = svc.db.run(
                "SELECT logical_id, version FROM document_versions WHERE document_id=?",
                (old_doc_id,),
            )
            logical, ver = (v[0]["logical_id"], v[0]["version"]) if v else (old_doc_id, 1)
            if not v:
                svc.db.run(
                    "INSERT INTO document_versions(id,application_id,logical_id,document_id,version,sha256,"
                    "filename,status,superseded_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (opaque_id("dv"), app_id, logical, old_doc_id, 1, old["sha256"],
                     old["original_filename"], "superseded", new_id, old["created_at"]),
                )  # fmt: skip
            else:
                svc.db.run(
                    "UPDATE document_versions SET status='superseded', superseded_by=? WHERE document_id=?",
                    (new_id, old_doc_id),
                )
            svc.db.run(
                "INSERT INTO document_versions(id,application_id,logical_id,document_id,version,sha256,filename,"
                "status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    opaque_id("dv"),
                    app_id,
                    logical,
                    new_id,
                    ver + 1,
                    sha,
                    name,
                    "current",
                    now,
                ),
            )
            svc.db.run(
                "UPDATE document_extractions SET superseded_at=? WHERE document_id=? AND superseded_at IS NULL",
                (now, old_doc_id),
            )
            svc.db.run(
                "UPDATE ai_case_results SET status='stale_replaced', updated_at=? WHERE application_id=?",
                (now, app_id),
            )
            svc.db.run(  # explanations of the replaced file's findings are no longer current
                "UPDATE agent_runs SET investigator_json=NULL WHERE application_id=?", (app_id,)
            )
            svc._stage(app_id, old_doc_id, "superseded", "Replaced by a newer version.")
            svc._stage(app_id, new_id, "saved", "Replacement stored privately and recorded.")
            svc._touch(app_id, "draft")
    except BaseException:
        svc.storage.delete(owner.id, app_id, key)
        raise
    doc = {"id": new_id, "original_filename": name, "sha256": sha, "mime_type": mime}
    svc._ai_enqueue(doc)  # one job, for the new file only; also (re)starts the supervisor run
    ag = getattr(svc, "agentic", None)
    if ag is not None:
        from finai.ai.communication import notify

        ag.comms().status_update(app_id, "replacement_received", doc_id=new_id)
        notify(
            svc.db,
            owner.id,
            app_id,
            "replacement_received",
            "We received your replacement document.",
        )
        notify(
            svc.db,
            app["assigned_officer_id"],
            app_id,
            "document_replaced",
            f"The owner replaced a document on case {app_id}; affected checks are re-running.",
        )
        ag.on_upload(app_id, "replacement")
    svc.audit.append(
        owner.id,
        owner.role,
        "document.replace",
        new_id,
        {"application": app_id, "replaces": old_doc_id, "version": ver + 1, "sha256": sha},
    )
    return {
        "id": new_id,
        "replaces": old_doc_id,
        "version": ver + 1,
        "original_filename": name,
        "stage": "queued",
    }


def versions(svc, app_id: str) -> list[dict]:
    return [
        dict(r)
        for r in svc.db.run(
            "SELECT logical_id, document_id, version, filename, sha256, status, superseded_by, created_at "
            "FROM document_versions WHERE application_id=? ORDER BY logical_id, version",
            (app_id,),
        )
    ]
