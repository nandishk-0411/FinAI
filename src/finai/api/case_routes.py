"""Owner case API, officer case API, masked viewer, copilot and KYC report endpoints.

Everything is read from stored records (see finai.ai.case_facts). Owners reach only their own
applications; officers reach only cases explicitly assigned to them (stricter than the shared
triage queue the older routes allow). Every payload passes the output gate.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from finai import uploads
from finai.ai import case_facts as cf
from finai.ai import case_views as views
from finai.ai import copilot as cp
from finai.ai import hooks, masked_view, report
from finai.ai.agentic_schema import ensure_schema
from finai.ai.case_status import officer_display_name
from finai.ai.llm import transport_from_env
from finai.applications import AppError, _opaque_id
from finai.gates import GateError, business_pans_of, output_gate


class ChatIn(BaseModel):
    message: str


class CopilotIn(BaseModel):
    message: str


def replace_document(
    svc, owner, app_id: str, old_doc_id: str, filename: str, content_type: str | None, data: bytes
) -> dict:
    """Replace ONE named document. The old version is kept as history; the hook re-runs the pipeline."""
    app = svc.get_for(owner, app_id)  # 404 for anyone else's application
    if app["owner_user_id"] != owner.id:
        raise AppError(403, "Only the application owner can replace documents.")
    rows = svc.db.run(
        "SELECT * FROM documents WHERE id=? AND application_id=?", (old_doc_id, app_id)
    )
    if not rows:
        raise AppError(404, "Unknown document.")
    old = dict(rows[0])
    if app["status"] == "decided":
        raise AppError(409, "This application has been decided; documents are locked.")
    try:
        name, mime = uploads.validate(filename, content_type, data, svc.cfg.direct_upload_max)
    except uploads.UploadError as e:
        raise AppError(e.status, e.message) from None
    ext = svc.db.run(
        "SELECT doc_type, status, result_json FROM document_extractions WHERE document_id=? "
        "AND superseded_at IS NULL ORDER BY created_at DESC LIMIT 1",
        (old_doc_id,),
    )
    snap = None
    if ext:
        j = json.loads(ext[0]["result_json"])
        snap = {
            "doc_type": ext[0]["doc_type"],
            "status": ext[0]["status"],
            "reasons": j.get("read", {}).get("reasons", []),
            "pages": len(j.get("read", {}).get("pages", [])),
            "fields": {
                f["name"]: cf.masked(f["observed"])
                for f in j.get("fields", [])
                if not f["suspected_injection"]
            },
        }
    new = svc._store(owner.id, app_id, _opaque_id("doc"), name, mime, data)  # may 409/413/422
    svc.db.run(
        "INSERT INTO document_replacements(id,application_id,old_document_id,new_document_id,old_filename,"
        "old_sha256,old_size_bytes,old_doc_type,old_uploaded_at,old_summary_json,reason,replaced_by,replaced_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "rep-" + uuid.uuid4().hex[:6] + "x" + uuid.uuid4().hex[:6],
            app_id,
            old_doc_id,
            new["id"],
            old["original_filename"],
            old["sha256"],
            old["size_bytes"],
            snap and snap["doc_type"],
            old["created_at"],
            json.dumps(snap),
            "owner_replacement",
            owner.id,
            datetime.now(UTC).isoformat(),
        ),
    )
    svc.delete_document(owner, old_doc_id)  # retires the old object; clears stale AI results
    svc._stage(app_id, new["id"], "saved", "Replacement stored privately and recorded.")
    hooks.on_document_replaced(app_id, new["id"], svc=svc)
    svc._touch(app_id)
    svc.audit.append(
        owner.id,
        owner.role,
        "document.replace",
        new["id"],
        {"application": app_id, "replaces": old_doc_id, "sha256": new["sha256"]},
    )
    return new


def register_cases(app: FastAPI, *, who, role, svc, audit, queue) -> None:
    ensure_schema(svc.db)
    owner_only = Depends(role("owner"))
    officer_only = Depends(role("officer"))
    app.state.case_transport = "env"  # tests may set a Transport or None

    def transport():
        t = app.state.case_transport
        return transport_from_env() if t == "env" else t

    def safe(payload):
        try:
            return output_gate(payload, business_pans_of(payload))
        except GateError:
            raise HTTPException(500, "Response withheld by the output gate.") from None

    def mine(u, app_id: str) -> dict:
        r = svc.get_for(u, app_id)  # 404 unless it is this owner's
        if r["owner_user_id"] != u.id:
            raise HTTPException(404, "Unknown application.")
        return r

    def assigned(u, app_id: str) -> dict:
        """Explicit assignment only. Unknown, unassigned and other officers' cases are all 404."""
        rows = svc.db.run("SELECT * FROM applications WHERE id=?", (app_id,))
        if not rows or not u.is_active or dict(rows[0])["assigned_officer_id"] != u.id:
            audit.append(u.id, u.role, "case.access_denied", app_id[:64], {})
            raise HTTPException(404, "Unknown case.")
        return dict(rows[0])

    # ---- owner -----------------------------------------------------------------------------
    @app.get("/api/owner/applications")
    def owner_list(u=owner_only):
        rows = svc.db.run(
            "SELECT id FROM applications WHERE owner_user_id=? ORDER BY created_at DESC", (u.id,)
        )
        return safe([views.owner_list_item(cf.load(svc, queue, r["id"])) for r in rows])

    @app.get("/api/owner/applications/{app_id}/overview")
    def owner_overview(app_id: str, u=owner_only):
        mine(u, app_id)
        facts = cf.load(svc, queue, app_id)
        t = transport()
        return safe(views.owner_overview(facts, t, svc.cfg.ai_external))

    @app.get("/api/owner/applications/{app_id}/summary")
    def owner_summary(app_id: str, u=owner_only):
        mine(u, app_id)
        return safe(report.final_summary(cf.load(svc, queue, app_id)))

    @app.post("/api/owner/applications/{app_id}/documents/{doc_id}/replace")
    def owner_replace(app_id: str, doc_id: str, file: Annotated[UploadFile, File()], u=owner_only):
        mine(u, app_id)
        data = file.file.read(svc.cfg.direct_upload_max + 1)
        new = replace_document(svc, u, app_id, doc_id, file.filename or "", file.content_type, data)
        report.refresh_after_change(svc, app_id, transport(), svc.cfg.ai_external)
        facts = cf.load(svc, queue, app_id)
        return safe(
            {
                "replaced_document_id": doc_id,
                "document_id": new["id"],
                "filename": new["original_filename"],
                "stage": facts["stage"].public(),
                "message": "Replacement received. We will read it now.",
            }
        )

    @app.get("/api/owner/applications/{app_id}/chat")
    def owner_chat_log(app_id: str, u=owner_only):
        mine(u, app_id)
        return safe(svc.messages(app_id, u))

    @app.post("/api/owner/applications/{app_id}/chat")
    def owner_chat(app_id: str, b: ChatIn, u=owner_only):
        mine(u, app_id)
        return safe(svc.chat(u, app_id, b.message, False))

    @app.get("/api/owner/applications/{app_id}/report")
    def owner_report(app_id: str, u=owner_only):
        mine(u, app_id)
        rep = report.ensure(svc, queue, app_id, transport(), svc.cfg.ai_external)
        return safe(rep["customer"])

    # ---- officer ---------------------------------------------------------------------------
    @app.get("/api/officer/inbox")
    def officer_inbox(u=officer_only):
        rows = svc.db.run(
            "SELECT id FROM applications WHERE assigned_officer_id=? ORDER BY updated_at DESC",
            (u.id,),
        )
        items = [views.inbox_item(cf.load(svc, queue, r["id"])) for r in rows]
        open_ = [i for i in items if not i["decided"]]
        waiting = svc.db.run(
            "SELECT COUNT(*) AS n FROM applications WHERE assigned_officer_id IS NULL AND status<>'draft'"
        )[0]["n"]
        team = svc.db.run(
            "SELECT COUNT(*) AS n FROM users WHERE role='officer' AND is_active=?", (True,)
        )[0]["n"]
        return safe(
            {
                "officer": {
                    "display_name": officer_display_name(u.full_name),
                    "staff_level": u.staff_level,
                    "branch": u.branch,
                },
                "workload": {
                    "assigned_total": len(items),
                    "open": len(open_),
                    "pending_review": sum(i["pending_review"] for i in items),
                    "exceptions": sum(1 for i in open_ if i["exceptions"]),
                    "awaiting_customer": sum(i["awaiting_customer"] for i in items),
                    "completed": len(items) - len(open_),
                    "unassigned_waiting_in_system": int(waiting),
                    "active_officers": int(team),
                },
                "pending_reviews": [i for i in open_ if i["pending_review"]],
                "exceptions": [i for i in open_ if i["exceptions"]],
                "cases": items,
            }
        )

    @app.get("/api/officer/cases/{app_id}/workspace")
    def officer_workspace(app_id: str, u=officer_only):
        assigned(u, app_id)
        return safe(views.workspace(cf.load(svc, queue, app_id), svc, app_id))

    @app.get("/api/officer/cases/{app_id}/documents/{doc_id}/masked")
    def masked_doc(app_id: str, doc_id: str, u=officer_only):
        """Server-generated redacted derivative only. The original is never returned here."""
        assigned(u, app_id)
        rows = svc.db.run(
            "SELECT * FROM documents WHERE id=? AND application_id=?", (doc_id, app_id)
        )
        if not rows:
            raise HTTPException(404, "Unknown document.")
        d = dict(rows[0])
        facts_ext = cf.load(svc, queue, app_id)["exts"].get(doc_id)
        try:
            data, media, rep = masked_view.cached_derivative(svc, app_id, d, facts_ext)
        except Exception:  # noqa: BLE001 - storage error, checksum mismatch, unreadable file
            raise HTTPException(404, "A masked view is not available for this document.") from None
        audit.append(
            u.id,
            u.role,
            "document.masked_view",
            doc_id,
            {"application": app_id, "bytes": len(data), "generator": rep.get("generator")},
        )
        return Response(
            data,
            media_type=media,
            headers={
                "Content-Disposition": f'inline; filename="masked-{doc_id}"',
                "Cache-Control": "no-store, private",
                "X-Content-Type-Options": "nosniff",
                "X-Masked-Derivative": "1",
                "X-Withheld-Pages": ",".join(map(str, rep.get("withheld_pages", []))),
                "Content-Security-Policy": "default-src 'none'; img-src 'self'; sandbox",
                "Cross-Origin-Resource-Policy": "same-origin",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.post("/api/officer/cases/{app_id}/copilot")
    def copilot(app_id: str, b: CopilotIn, u=officer_only):
        assigned(u, app_id)
        try:
            out = cp.ask(svc, queue, app_id, u, b.message, transport(), svc.cfg.ai_external)
        except cp.CopilotError as e:
            raise HTTPException(e.status, e.message) from None
        return safe(out)

    @app.get("/api/officer/cases/{app_id}/copilot")
    def copilot_history(app_id: str, u=officer_only):
        assigned(u, app_id)
        return safe({"application_id": app_id, "messages": cp.history_for(svc, app_id, u.id)})

    @app.get("/api/officer/cases/{app_id}/report")
    def officer_report(app_id: str, u=officer_only):
        assigned(u, app_id)
        return safe(report.ensure(svc, queue, app_id, transport(), svc.cfg.ai_external)["officer"])

    @app.post("/api/officer/cases/{app_id}/report/refresh")
    def officer_report_refresh(app_id: str, u=officer_only):
        assigned(u, app_id)
        rep = report.ensure(svc, queue, app_id, transport(), svc.cfg.ai_external, force=True)
        audit.append(u.id, u.role, "report.refresh", app_id, {"version": rep["version"]})
        return safe(rep["officer"])
