"""Owner case API, officer case API, masked viewer, copilot and KYC report endpoints.

Everything is read from stored records (see finai.ai.case_facts). Owners reach only their own
applications; officers reach only cases explicitly assigned to them (stricter than the shared
triage queue the older routes allow). Every payload passes the output gate.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from finai import uploads
from finai.ai import case_facts as cf
from finai.ai import case_views as views
from finai.ai import copilot as cp
from finai.ai import decision_gate, hooks, masked_view, report, report_page
from finai.ai.case_status import officer_display_name
from finai.ai.jobs import held_cases
from finai.ai.llm import transport_from_env
from finai.ai.views_schema import ensure_schema
from finai.applications import AppError
from finai.gates import GateError, business_pans_of, mask_identifiers, output_gate
from finai.ids import opaque_id
from finai.storage import StorageError


class ChatIn(BaseModel):
    message: str


class CopilotIn(BaseModel):
    message: str


REQUEST_REASON_MIN, REQUEST_REASON_MAX = 10, 300


class ReplacementRequestIn(BaseModel):
    reason: str | None = None


class UploadedIn(BaseModel):
    doc_id: str
    filename: str


def replace_uploaded(svc, owner, app_id: str, old_doc_id: str, doc_id: str, filename: str) -> dict:
    """Replace with a file the browser already sent straight to private storage: the hosting platform
    refuses request bodies over about 4 MB, and a clearer phone photo is often larger."""
    if svc.get_for(owner, app_id)["owner_user_id"] != owner.id or not re.fullmatch(
        r"doc-[0-9a-f]{6}x[0-9a-f]{6}x[0-9a-f]{6}", doc_id or ""
    ):
        raise AppError(403, "Not allowed.")
    if svc.db.run("SELECT 1 FROM documents WHERE id=?", (doc_id,)):
        raise AppError(409, "That file is already part of an application.")
    try:
        name, mime = uploads.check_type(filename, None, 1, 1)
        data = svc.storage.get(owner.id, app_id, f"{doc_id}_{name}")
    except uploads.UploadError as e:
        raise AppError(e.status, e.message) from None
    except StorageError:
        raise AppError(404, "No uploaded object found for that id.") from None
    try:
        return replace_document(svc, owner, app_id, old_doc_id, name, mime, data, stored_id=doc_id)
    except BaseException:  # never keep an object that did not become a document
        svc.storage.delete(owner.id, app_id, f"{doc_id}_{name}")
        raise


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
    limit = svc.cfg.signed_upload_max if stored_id else svc.cfg.direct_upload_max
    try:
        name, mime = uploads.validate(filename, content_type, data, limit)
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
    # One replacement flow: the supervisor's replacement service stores the new version, supersedes the
    # old one, re-queues only the affected work and notifies. This route adds the owner-facing history.
    from finai.ai import replacement as _replacement

    res = _replacement.replace_document(
        svc, owner, app_id, old_doc_id, filename, content_type, data, stored_id=stored_id
    )
    new = {**svc.doc_row(res["id"]), **res}
    svc.db.run(
        "INSERT INTO document_replacements(id,application_id,old_document_id,new_document_id,old_filename,"
        "old_sha256,old_size_bytes,old_doc_type,old_uploaded_at,old_summary_json,reason,replaced_by,replaced_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            opaque_id("rep"),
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
    hooks.on_document_replaced(app_id, new["id"], svc=svc)
    return new


def register_cases(app: FastAPI, *, who, role, svc, audit, queue, user_limit) -> None:
    ai_cap = [Depends(user_limit("user_ai"))]  # one person cannot use up the model for everybody
    ensure_schema(svc.db)
    owner_only = Depends(role("owner"))
    officer_only = Depends(role("officer"))
    app.state.case_transport = "env"  # tests may set a Transport or None

    def transport(app_id: str):
        if app_id in held_cases():
            return None  # blocked by the owner: no model hears about it
        t = app.state.case_transport
        return transport_from_env() if t == "env" else t

    def safe(payload):
        try:
            return mask_identifiers(output_gate(payload, business_pans_of(payload)))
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
        return safe(views.owner_overview(facts))  # no model call to show a page

    @app.get("/api/owner/applications/{app_id}/summary")
    def owner_summary(app_id: str, u=owner_only):
        mine(u, app_id)
        return safe(report.final_summary(cf.load(svc, queue, app_id)))

    @app.post("/api/owner/applications/{app_id}/documents/{doc_id}/replace")
    def owner_replace(app_id: str, doc_id: str, file: Annotated[UploadFile, File()], u=owner_only):
        mine(u, app_id)
        data = file.file.read(svc.cfg.direct_upload_max + 1)
        new = replace_document(svc, u, app_id, doc_id, file.filename or "", file.content_type, data)
        return replaced(app_id, doc_id, new)

    @app.post("/api/owner/applications/{app_id}/documents/{doc_id}/replace-uploaded")
    def owner_replace_uploaded(app_id: str, doc_id: str, b: UploadedIn, u=owner_only):
        """For files over 4 MB, after the browser has PUT them to the signed upload address."""
        mine(u, app_id)
        new = replace_uploaded(svc, u, app_id, doc_id, b.doc_id, b.filename)
        return replaced(app_id, doc_id, new)

    def replaced(app_id: str, doc_id: str, new: dict) -> dict:
        report.refresh_after_change(svc, app_id)  # no model call inside an upload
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

    @app.post("/api/owner/applications/{app_id}/chat", dependencies=ai_cap)
    def owner_chat(app_id: str, b: ChatIn, u=owner_only):
        mine(u, app_id)
        return safe(svc.chat(u, app_id, b.message, False))

    @app.get("/api/owner/applications/{app_id}/report")
    def owner_report(app_id: str, u=owner_only):
        mine(u, app_id)
        rep = report.ensure(svc, queue, app_id)  # reading a page never waits for a model
        return safe(rep["customer"])

    def as_file(app_id: str, html: str, u) -> Response:
        audit.append(u.id, u.role, "report.download", app_id, {"bytes": len(html)})
        return Response(
            html,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="kycbot-report-{app_id}.html"',
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/owner/applications/{app_id}/report/download")
    def owner_report_file(app_id: str, u=owner_only):
        mine(u, app_id)
        rep = safe(report.ensure(svc, queue, app_id)["customer"])
        return as_file(app_id, report_page.customer(rep), u)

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
        return safe(
            views.workspace(cf.load(svc, queue, app_id), svc, app_id)
            | {"approval": decision_gate.review(svc, queue, app_id).dump()}
        )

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
        if facts_ext is None:  # an earlier version: its own reading still says what to hide
            old = svc.db.run(
                "SELECT result_json FROM document_extractions WHERE document_id=? "
                "AND application_id=? ORDER BY created_at DESC LIMIT 1",
                (doc_id, app_id),
            )
            facts_ext = json.loads(old[0]["result_json"]) if old else None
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

    @app.post("/api/officer/cases/{app_id}/documents/{doc_id}/request-replacement")
    def request_replacement(app_id: str, doc_id: str, b: ReplacementRequestIn, u=officer_only):
        """The assigned officer asks the owner to replace ONE document, with an owner-safe reason.
        Idempotent per (document, normalised reason): a repeat returns `duplicate: true` and sends,
        notifies and audits nothing more."""
        case = assigned(u, app_id)
        reason = " ".join((b.reason or "").split())
        if not REQUEST_REASON_MIN <= len(reason) <= REQUEST_REASON_MAX:
            raise HTTPException(
                422,
                f"A reason of {REQUEST_REASON_MIN} to {REQUEST_REASON_MAX} characters is required.",
            )
        if case["status"] == "decided":
            raise HTTPException(409, "This application has been decided; documents are locked.")
        doc = next((d for d in svc.documents(app_id) if d["id"] == doc_id), None)
        if doc is None:
            gone = svc.db.run(
                "SELECT 1 FROM documents WHERE id=? AND application_id=?", (doc_id, app_id)
            )
            if gone:  # a superseded version: ask about the current one instead
                raise HTTPException(409, "That document was already replaced.")
            raise HTTPException(404, "Unknown document.")
        key = f"officer_request:{doc_id}:{hashlib.sha256(reason.lower().encode()).hexdigest()[:12]}"
        from finai.ai.communication import CommunicationAgent

        comms = CommunicationAgent(svc, getattr(svc, "decider", None))
        if svc.db.run(
            "SELECT 1 FROM document_replacement_requests WHERE application_id=? AND subject_key=?",
            (app_id, key),
        ):
            return safe({"duplicate": True, "document_id": doc_id, "reason": reason})
        try:
            sent = comms.officer_replacement_request(app_id, doc_id, reason, key)
        except ValueError:
            raise HTTPException(
                422,
                "That wording cannot be sent to a customer (identifiers, promises or internal "
                "terms are not allowed). Please rephrase the reason.",
            ) from None
        rid = opaque_id("drr")
        svc.db.run(
            "INSERT INTO document_replacement_requests(id,application_id,document_id,reason,subject_key,"
            "requested_by,created_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(application_id,subject_key) DO NOTHING",
            (rid, app_id, doc_id, reason, key, u.id, datetime.now(UTC).isoformat()),
        )
        if not sent["duplicate"]:
            audit.append(
                u.id,
                u.role,
                "document.replacement_requested",
                doc_id,
                {"application": app_id, "request": rid, "reason": reason},
            )
        return safe(
            {
                "duplicate": bool(sent["duplicate"]),
                "request_id": rid,
                "document_id": doc_id,
                "reason": reason,
                "message_id": sent.get("message_id"),
                "disposition": sent["disposition"],
            }
        )

    @app.post("/api/officer/cases/{app_id}/copilot", dependencies=ai_cap)
    def copilot(app_id: str, b: CopilotIn, u=officer_only):
        assigned(u, app_id)
        try:
            out = cp.ask(svc, queue, app_id, u, b.message, transport(app_id), svc.cfg.ai_external)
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
        return safe(report.ensure(svc, queue, app_id)["officer"])  # "refresh" asks the model

    @app.get("/api/officer/cases/{app_id}/report/download")
    def officer_report_file(app_id: str, u=officer_only):
        assigned(u, app_id)
        rep = safe(report.ensure(svc, queue, app_id)["officer"])
        return as_file(app_id, report_page.officer(rep), u)

    @app.post("/api/officer/cases/{app_id}/report/refresh", dependencies=ai_cap)
    def officer_report_refresh(app_id: str, u=officer_only):
        assigned(u, app_id)
        rep = report.ensure(svc, queue, app_id, transport(app_id), svc.cfg.ai_external, force=True)
        audit.append(u.id, u.role, "report.refresh", app_id, {"version": rep["version"]})
        return safe(rep["officer"])
