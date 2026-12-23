"""KYCBOT routes: applications, uploads, chat, officer workbench, manager console."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from finai.agent1.shield import leaks
from finai.ai.case_status import ESCALATE, ESCALATED_TEXT, escalation
from finai.applications import AppError, ApplicationService
from finai.auth.repo import User
from finai.gates import GateError, business_pans_of, check_packet_id, output_gate
from finai.mcp_client import McpBlocked
from finai.redaction import safe_field, safe_text

WITH_MANAGER = "This case is with a manager. You can decide again when it is given back to you."


class AppIn(BaseModel):
    business_name: str
    journey_type: Literal["full_onboarding"] = "full_onboarding"
    entity_type: Literal["proprietorship", "partnership", "private_limited"] | None = None


class ChatIn(BaseModel):
    message: str
    escalate: bool = False


class DraftIn(BaseModel):
    body: str


class SignedIn(BaseModel):
    filename: str
    size_bytes: int
    content_type: str | None = None


class CompleteIn(BaseModel):
    doc_id: str
    filename: str


class OverrideIn(BaseModel):
    source_file: str
    line: int = Field(ge=1)
    field: str
    officer_value: str
    reason: str


class DecisionIn(BaseModel):
    decision: Literal["APPROVE", "REQUEST_RESCAN", "ESCALATE_HARD_FAIL"]
    reason: str
    evidence_version: str | None = None
    acknowledged: list[str] = Field(default_factory=list, max_length=50)


class InvokeIn(BaseModel):
    tool: str
    args: dict = {}


class InviteIn(BaseModel):
    branch: str = ""
    staff_level: Literal["junior_reviewer", "credit_officer", "auditor"] = "credit_officer"
    days: int = 7


class StaffIn(BaseModel):
    staff_level: Literal["junior_reviewer", "credit_officer", "auditor"] | None = None
    is_active: bool | None = None


class AssignIn(BaseModel):
    branch: str | None = None
    officer_id: str | None = None


class SettingsIn(BaseModel):
    ai_mode: Literal["sample", "live"] | None = None
    chat_enabled: bool | None = None


def plain_facts(payload):
    """What was read from a document, as any screen or tool caller may see it: names stay hidden."""
    if isinstance(payload, dict):
        out = {k: plain_facts(v) for k, v in payload.items()}
        if isinstance(f := out.get("facts"), dict) and "clauses" in f:
            f["clauses"] = [{**c, "text": safe_text(c["text"])} for c in f["clauses"]]
            f["fields"] = {
                n: {**v, "value": safe_field(n, v["value"])} for n, v in f["fields"].items()
            }
        return out
    return [plain_facts(v) for v in payload] if isinstance(payload, list) else payload


def register(
    app: FastAPI,
    *,
    who,
    role,
    svc: ApplicationService,
    auth,
    audit,
    traces,
    tools,
    user_limit=lambda bucket: lambda: None,
) -> None:
    write_cap = [Depends(user_limit("user_write"))]  # per signed-in user, not per address
    originals_cap = [Depends(user_limit("user_originals"))]

    @app.exception_handler(AppError)
    def _app_err(_, e: AppError):
        return JSONResponse({"detail": e.message}, status_code=e.status)

    def safe(payload):
        """Gate 2 for every payload; business ids in values are masked upstream."""
        try:
            payload = plain_facts(payload)
            return output_gate(payload, business_pans_of(payload))
        except GateError:
            raise HTTPException(500, "Response withheld by the output gate.") from None

    def reviewer(level_ok: tuple[str, ...]):
        def dep(u: User = Depends(role("officer"))) -> User:
            if u.staff_level not in level_ok:
                raise HTTPException(403, "Your staff level cannot do this.")
            return u

        return dep

    any_officer = Depends(role("officer"))
    owner_only = Depends(role("owner"))
    manager_only = Depends(role("manager"))
    decider = reviewer(("credit_officer",))
    writer = reviewer(("credit_officer", "junior_reviewer"))

    # ---- applications (owner creates; owner/officer/manager list what they may see) ------
    @app.post("/api/applications")
    def create_app_(b: AppIn, u: User = owner_only):
        return svc.create(u, b.business_name, b.journey_type, entity_type=b.entity_type)

    @app.get("/api/applications")
    def list_apps(u: User = Depends(who)):
        return svc.list_for(u)

    @app.get("/api/applications/{app_id}")
    def get_app(app_id: str, u: User = Depends(who)):
        r = svc.get_for(u, app_id)
        if u.role == "owner":
            return safe(svc.owner_view(app_id))
        if u.role == "manager":
            return svc.public(r)
        # Reader output is Privacy-Shield masked before storage, so the workbench may show it whole.
        ctx = svc.officer_context(app_id)
        return safe(
            ctx
            | {
                "application_id": app_id,
                "application": svc.public(r, internal=True),
                "client": svc.client_identity(app_id),
            }
        )

    @app.post("/api/applications/{app_id}/documents", dependencies=write_cap)
    def upload_doc(app_id: str, file: Annotated[UploadFile, File()], u: User = owner_only):
        data = file.file.read(svc.cfg.direct_upload_max + 1)
        return svc.upload(u, app_id, file.filename or "", file.content_type, data)

    @app.post("/api/applications/{app_id}/documents/upload-url", dependencies=write_cap)
    def upload_url(app_id: str, b: SignedIn, u: User = owner_only):
        return svc.signed_upload(u, app_id, b.filename, b.content_type, b.size_bytes)

    @app.post("/api/applications/{app_id}/documents/complete", dependencies=write_cap)
    def upload_complete(app_id: str, b: CompleteIn, u: User = owner_only):
        return svc.complete_signed(u, app_id, b.doc_id, b.filename)

    @app.get("/api/applications/{app_id}/documents")
    def list_docs(app_id: str, u: User = Depends(who)):
        svc.get_for(u, app_id)
        return svc.documents(app_id)

    @app.delete("/api/documents/{doc_id}")
    def delete_doc(doc_id: str, u: User = owner_only):
        svc.delete_document(u, doc_id)
        return {"deleted": True}

    def staff_can_write(u: User) -> None:
        """Analysis and chat write data and may call a model: owners, and officers of a level that
        can write (not view-only auditors)."""
        if u.role == "officer" and u.staff_level not in ("credit_officer", "junior_reviewer"):
            raise HTTPException(403, "Your staff level cannot do this.")

    @app.post("/api/applications/{app_id}/analyze", dependencies=write_cap)
    def analyze(app_id: str, u: User = Depends(who)):
        if u.role == "manager":
            raise HTTPException(403, "Managers do not review applications.")
        staff_can_write(u)
        if u.role == "owner" and svc.cfg.ai_pipeline:
            # the background worker reads and checks; an upload must not repeat that in the request
            svc.get_for(u, app_id)
            return safe(tools.get_application_context(app_id, "owner"))
        ctx = svc.analyze(u, app_id)
        return (
            safe(tools.get_application_context(app_id, "owner"))
            if u.role == "owner"
            else safe(
                tools.get_application_context(app_id, "officer")
                | {"application": ctx["application"]}
            )
        )

    # ---- chat ---------------------------------------------------------------------------
    @app.post("/api/applications/{app_id}/chat", dependencies=write_cap)
    def chat(app_id: str, b: ChatIn, u: User = Depends(who)):
        staff_can_write(u)
        return safe(svc.chat(u, app_id, b.message, b.escalate))

    @app.get("/api/applications/{app_id}/chat")
    def chat_log(app_id: str, u: User = Depends(who)):
        svc.get_for(u, app_id)
        return safe(svc.messages(app_id, u))

    @app.put("/api/applications/{app_id}/chat/{msg_id}")
    def edit(app_id: str, msg_id: str, b: DraftIn, u: User = Depends(writer)):
        return svc.edit_draft(u, app_id, msg_id, b.body)

    @app.post("/api/applications/{app_id}/chat/{msg_id}/send")
    def send(app_id: str, msg_id: str, u: User = Depends(writer)):
        return svc.send_draft(u, app_id, msg_id)

    # ---- officer workbench --------------------------------------------------------------
    @app.post("/api/officer/applications/{app_id}/override")
    def override(app_id: str, b: OverrideIn, u: User = Depends(writer)):
        ctx = svc.override(u, app_id, b.source_file, b.line, b.field, b.officer_value, b.reason)
        return safe(
            tools.get_application_context(app_id, "officer") | {"application": ctx["application"]}
        )

    @app.post("/api/officer/applications/{app_id}/decision")
    def decide(app_id: str, b: DecisionIn, u: User = Depends(decider)):
        svc.get_for(u, app_id)
        try:
            from finai.mcp_server import gate1

            gate1(
                tools,
                "request_officer_decision",
                {"packet_id": app_id, "decision": b.decision, "reason": b.reason},
            )
        except GateError as e:
            audit.append(u.id, u.role, "decision.blocked", app_id, {"why": str(e)})
            if "HARD_FAIL" not in str(e):
                raise HTTPException(422, str(e)) from None
            why = (
                WITH_MANAGER
                if escalation(svc.db, app_id)
                else "A case with a failed check, or a GSTIN and PAN that disagree, cannot be approved. "
                "Ask for a corrected document, or escalate the case to a manager."
            )
            raise HTTPException(409, why) from None
        # one critical section with uploads and replacements: the evidence checked is the evidence
        # decided on
        with svc.db.tx(f"decision:{app_id}"), svc.db.tx(f"docs:{app_id}"):
            if svc.row(app_id)["status"] == "decided":
                raise HTTPException(409, "This application has already been decided.")
            # a second click or a retry of the same request records nothing new
            last = svc.db.run(
                "SELECT * FROM decisions WHERE packet_id=? ORDER BY seq DESC LIMIT 1", (app_id,)
            )
            if last and (
                last[0]["decision"],
                last[0]["reason"],
                last[0]["officer"],
            ) == (b.decision, b.reason.strip(), u.full_name):
                newer = svc.db.run(
                    "SELECT 1 AS x FROM documents WHERE application_id=? AND created_at>?",
                    (app_id, last[0]["recorded_at"]),
                )
                if not newer:
                    return {"recorded": b.decision, "duplicate": True}
            if escalation(svc.db, app_id):
                raise HTTPException(409, WITH_MANAGER)
            exceptions: list[str] = []
            corrected: list[dict] = []
            why = None
            if b.decision == "APPROVE":
                from finai.ai import decision_gate

                found = decision_gate.review(svc, svc.ai_queue, app_id)
                why = decision_gate.refusal(found, b.evidence_version, b.acknowledged, b.reason)
                exceptions = [x.code for x in found.exceptions]
                corrected = [
                    {"kind": x.code.split(":")[1], "detail": x.text}
                    for x in found.exceptions
                    if x.code.startswith("corrected:")
                ]
            if why is None:
                svc.db.run(
                    "INSERT INTO decisions(packet_id,seq,decision,reason,officer,recorded_at) "
                    "SELECT ?, COALESCE(MAX(seq),0)+1, ?, ?, ?, ? FROM decisions WHERE packet_id=?",
                    (
                        app_id,
                        b.decision,
                        b.reason.strip(),
                        u.full_name,
                        datetime.now(UTC).isoformat(),
                        app_id,
                    ),
                )
                # A rescan request must leave the file open, or the owner cannot send what was asked.
                rescan = b.decision == "REQUEST_RESCAN"
                closed = b.decision == "APPROVE"
                svc._touch(app_id, "draft" if rescan else "decided" if closed else "in_review")
                svc._stage(
                    app_id,
                    None,
                    "rescan_requested" if rescan else "decided" if closed else "in_review",
                    "A reviewer asked for clearer or additional documents."
                    if rescan
                    else "A reviewer recorded a decision."
                    if closed
                    else ESCALATED_TEXT,
                )
                audit.append(u.id, u.role, "decision.recorded", app_id, {"decision": b.decision})
                if exceptions:
                    audit.append(
                        u.id,
                        u.role,
                        "decision.exception",
                        app_id,
                        {"findings": exceptions, "justification": b.reason.strip()[:500]},
                    )

        if why is not None:  # audited outside the transaction, so the refusal is always kept
            audit.append(u.id, u.role, "decision.blocked", app_id, {"why": why[:300]})
            raise HTTPException(409, why)
        from finai.ai import visits
        from finai.ai.communication import notify
        from finai.ai.report import asked_for, refresh_after_change

        notify(
            svc.db,
            svc.row(app_id)["owner_user_id"],
            app_id,
            "decision",
            asked_for(b.reason)
            if b.decision == "REQUEST_RESCAN"
            else "A KYC officer recorded a decision on your application."
            if b.decision == "APPROVE"
            else ESCALATED_TEXT,
        )
        if b.decision == ESCALATE:
            for m in svc.db.run(
                "SELECT id FROM users WHERE role='manager' AND is_active=?", (True,)
            ):
                notify(
                    svc.db,
                    m["id"],
                    app_id,
                    "case_escalated",
                    f"Case {app_id} was escalated. Give it to an officer with your instructions.",
                )
        if b.decision != "REQUEST_RESCAN":
            visits.remember(svc, app_id, b.decision, b.reason, corrected)
        refresh_after_change(svc, app_id)  # persists the consolidated KYC report; never raises
        return {"recorded": b.decision}

    @app.post("/api/officer/mcp/invoke")
    def invoke(b: InvokeIn, u: User = any_officer):
        # The application workbench must not expose the unscoped legacy packet tools.
        allowed = (
            "get_application_context",
            "get_investigator_report",
            "get_smart_check_results",
            "search_case_memory",
            "request_officer_decision",
            "verify_gstin_checksum",
            "lookup_mock_registry",
            "get_document_evidence",
            "get_verification_status",
            "list_missing_documents",
            "get_investigator_findings",
        )
        if b.tool not in allowed:
            raise HTTPException(422, f"Unknown tool. Available: {', '.join(allowed)}.")
        if leaks(str(b.args), strict=False):
            raise HTTPException(422, "Arguments look like personal data.")
        # Validate ownership/assignment before calling any case-specific tool.
        # Invalid identifiers still reach Gate 1 for the safety-demo trace.
        id_key = "packet_id" if b.tool == "request_officer_decision" else "application_id"
        if id_key in b.args:
            try:
                ident = check_packet_id(b.args[id_key])
            except GateError:
                pass
            else:
                svc.get_for(u, ident)
        try:
            out = svc.gateway.call(b.tool, b.args, f"workbench:{u.id[:8]}", principal=u)
            return safe({"blocked": False, "tool": b.tool, "result": out})
        except McpBlocked as e:
            return {"blocked": True, "tool": b.tool, "gate": "gate_1", "reason": str(e)}
        except Exception:
            raise HTTPException(422, "The tool rejected those arguments.") from None

    @app.get("/api/officer/applications/{app_id}/snippet")
    def snippet(app_id: str, source_file: str, line: int, u: User = any_officer):
        svc.get_for(u, app_id)
        return safe(svc.snippet(app_id, source_file, line))

    @app.get("/api/officer/applications/{app_id}/client")
    def client_identity(app_id: str, u: User = any_officer):
        svc.get_for(u, app_id)
        return safe(svc.client_identity(app_id))

    def stream_document(app_id: str, doc_id: str, download: bool, u: User) -> Response:
        data, mime, name = svc.document_content(u, app_id, doc_id)
        inline_ok = mime == "application/pdf" or mime.startswith("image/")
        if not inline_ok:
            mime = "text/plain; charset=utf-8"  # txt/json are shown as inert escaped text
        kind = "attachment" if download or not inline_ok else "inline"
        return Response(
            data,
            media_type=mime,
            headers={
                "Content-Disposition": f'{kind}; filename="{name}"',
                "Cache-Control": "no-store, private",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox",
                "Cross-Origin-Resource-Policy": "same-origin",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.get(
        "/api/officer/applications/{app_id}/documents/{doc_id}/content", dependencies=originals_cap
    )
    def doc_content(app_id: str, doc_id: str, download: bool = False, u: User = any_officer):
        """Authorised, audited stream of a synthetic original (ADR-0020). Never AI/MCP-reachable."""
        return stream_document(app_id, doc_id, download, u)

    @app.get("/api/applications/{app_id}/documents/{doc_id}/content", dependencies=originals_cap)
    def owner_doc_content(app_id: str, doc_id: str, download: bool = False, u: User = owner_only):
        """An owner opens their own upload; get_for 404s for anyone else's application."""
        return stream_document(app_id, doc_id, download, u)

    @app.get("/api/officer/applications/{app_id}/forecast")
    def app_forecast(app_id: str, u: User = any_officer):
        """Deprecated: loan/credit forecasting is not part of the KYC product (410 Gone)."""
        raise HTTPException(410, "Forecasting was removed from KYCBOT.")

    @app.get("/api/officer/applications/{app_id}/safety")
    def safety(app_id: str, u: User = any_officer):
        svc.get_for(u, app_id)
        use = svc.usage()
        return safe(
            {
                "vault": {"kind": use["storage"].get("backend"), "bucket": use.get("bucket")},
                "history": audit.entries_for(app_id),
                "chain": audit.verify(),
                "ai_mode": svc.flags()["ai_mode"],
            }
        )

    @app.get("/api/officer/mcp/traces")
    def trace_list(application_id: str | None = None, u: User = any_officer):
        if application_id is not None:
            svc.get_for(u, application_id)
            return safe(traces.list(application_id))
        allowed_ids = [r["id"] for r in svc.list_for(u)]
        return safe(traces.list(allowed_application_ids=allowed_ids))

    # ---- manager console ----------------------------------------------------------------
    @app.post("/api/manager/invite-codes")
    def inv_create(b: InviteIn, u: User = manager_only):
        out = auth.create_invite_code(u, b.branch, b.staff_level, b.days)
        audit.append(u.id, u.role, "invite.create", out["code"], {"level": b.staff_level})
        return out

    @app.get("/api/manager/invite-codes")
    def inv_list(_: User = manager_only):
        return auth.list_invite_codes()

    @app.delete("/api/manager/invite-codes/{code}")
    def inv_revoke(code: str, u: User = manager_only):
        auth.revoke_invite_code(code)
        audit.append(u.id, u.role, "invite.revoke", code, {})
        return {"revoked": True}

    @app.get("/api/manager/staff")
    def staff(_: User = manager_only):
        return [s.public() for s in auth.users.list_staff()]

    @app.patch("/api/manager/staff/{user_id}")
    def staff_update(user_id: str, b: StaffIn, u: User = manager_only):
        out = auth.update_staff(u, user_id, b.staff_level, b.is_active)
        audit.append(u.id, u.role, "staff.update", user_id, b.model_dump(exclude_none=True))
        if svc.agentic is not None:
            if b.is_active is False:
                svc.agentic.assignments.move_cases_from(u, user_id)
            else:  # reactivated, or allowed other cases: this may be the capacity a case waits for
                svc.agentic.assignments.retry_pending()
        return out.public()

    @app.post("/api/manager/applications/{app_id}/assign")
    def assign(app_id: str, b: AssignIn, u: User = manager_only):
        return svc.assign(u, app_id, b.branch, b.officer_id, auth.users)

    @app.get("/api/manager/system")
    def system(_: User = manager_only):
        return {**svc.flags(), "usage": svc.usage()}

    @app.put("/api/manager/system")
    def system_set(b: SettingsIn, u: User = manager_only):
        if b.ai_mode == "live" and not svc.flags()["live_available"]:
            raise HTTPException(409, "No live AI service is configured on this server.")
        if b.ai_mode:
            svc.set_setting("ai_mode", b.ai_mode)
        if b.chat_enabled is not None:
            svc.set_setting("chat_enabled", "on" if b.chat_enabled else "off")
        audit.append(u.id, u.role, "system.toggle", None, b.model_dump(exclude_none=True))
        return svc.flags()

    @app.get("/api/manager/audit")
    def audit_read(limit: int = 100, offset: int = 0, u: User = Depends(who)):
        if u.role != "manager" and u.staff_level != "auditor":
            raise HTTPException(403, "Manager or auditor only.")
        return {
            "entries": audit.entries(min(max(limit, 1), 500), max(offset, 0)),
            "chain": audit.verify(),
        }

    from finai.api.ai_routes import register_ai

    register_ai(app, who=who, role=role, svc=svc, audit=audit, queue=svc.ai_queue, writer=writer)
