"""Applications: owner files, stored documents, the agent run for each, chat and overrides.

The service is transport-free (the API layer maps its errors to HTTP). Agents 2 to 4 reach their
data through `McpGateway` (see mcp_client.py), never by reading these tables directly.
"""

import copy
import hashlib
import json
import re
import uuid
from datetime import UTC, date, datetime

from finai import uploads
from finai.agent1.ocr_reader import OcrBackend
from finai.agent1.reader import CANNOT_READ, ReaderError, ReaderResult, read_files
from finai.agent1.shield import ShieldError, leaks
from finai.agent3.gate import client_safe
from finai.agents import investigator as inv_mod
from finai.agents.case_partner import partner
from finai.agents.decision import DecisionClient
from finai.agents.reply_assistant import PROMISE, reply
from finai.audit import AuditLog
from finai.auth.repo import User
from finai.config import Settings
from finai.db import Database
from finai.memory import CaseMemory
from finai.smart_checker import run_smart_checks
from finai.storage import DocumentStorage, StorageError

JOURNEYS = ("full_onboarding", "light_loan_review")
MAX_DOCS = 20


class AppError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _opaque_id(prefix: str) -> str:
    """Keep random IDs from looking like phone/Aadhaar numbers to the PII gate."""
    value = uuid.uuid4().hex
    # A non-numeric separator every six characters prevents a 10-digit run.
    return f"{prefix}-{value[:6]}x{value[6:12]}x{value[12:18]}"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "business"


def _j(v) -> str | None:
    return None if v is None else json.dumps(v)


def _load(v):
    return json.loads(v) if v else None


class ApplicationService:
    def __init__(
        self,
        cfg: Settings,
        db: Database,
        storage: DocumentStorage,
        audit: AuditLog,
        memory: CaseMemory,
        decider: DecisionClient,
        eval_date: date | None = None,
        *,
        ocr: OcrBackend | None = None,
    ):
        self.cfg, self.db, self.storage, self.audit = cfg, db, storage, audit
        self.memory, self.live_decider = memory, decider
        self.ocr = ocr
        from finai.agents.decision import SampleDecisionClient

        self.sample_decider = SampleDecisionClient()
        self.eval_date = eval_date or date(2026, 12, 15)  # matches the mock registry's as_of
        self.gateway = None  # set by the app: an McpGateway over this service

    # ---- settings ------------------------------------------------------------------------
    def setting(self, key: str, default: str) -> str:
        rows = self.db.run("SELECT value FROM system_settings WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value: str) -> None:
        self.db.run(
            "INSERT INTO system_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET "
            "value=excluded.value",
            (key, value),
        )

    @property
    def decider(self):
        """The Live decider only when a manager switched to Live AND a backend is configured."""
        live = self.ai_mode() == "live" and self.live_decider.name != "sample"
        return self.live_decider if live else self.sample_decider

    def ai_mode(self) -> str:
        """Manager's choice; before they choose, Live is the default when a backend is configured."""
        return self.setting("ai_mode", "live" if self.live_decider.name != "sample" else "sample")

    def flags(self) -> dict:
        return {
            "ai_mode": self.ai_mode(),
            "live_available": self.live_decider.name != "sample",
            "chat_enabled": self.setting("chat_enabled", "on") == "on",
        }

    # ---- applications --------------------------------------------------------------------
    def create(
        self,
        owner: User,
        business_name: str,
        journey_type: str,
        business_key: str | None = None,
        app_id: str | None = None,
    ) -> dict:
        name = (business_name or "").strip()
        if not 2 <= len(name) <= 120:
            raise AppError(422, "Business name must be 2 to 120 characters.")
        if journey_type not in JOURNEYS:
            raise AppError(422, f"journey_type must be one of {', '.join(JOURNEYS)}.")
        aid = app_id or f"APP-{uuid.uuid4().hex[:8]}"
        bkey = business_key or f"{slug(name)}-{owner.id[:8]}"  # owner-scoped: names never collide
        self.db.run(
            "INSERT INTO applications(id,owner_user_id,business_key,business_name,journey_type,"
            "assigned_branch,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (aid, owner.id, bkey, name, journey_type, None, "draft", _now(), _now()),
        )
        self.audit.append(
            owner.id, owner.role, "application.create", aid, {"journey": journey_type}
        )
        return self.public(self.row(aid))

    def row(self, app_id: str) -> dict:
        rows = self.db.run("SELECT * FROM applications WHERE id=?", (app_id,))
        if not rows:
            raise AppError(404, "Unknown application.")
        return dict(rows[0])

    def public(self, r: dict, internal: bool = False) -> dict:
        n = self.db.run("SELECT COUNT(*) AS n FROM documents WHERE application_id=?", (r["id"],))[
            0
        ]["n"]
        extra: dict = {}
        if internal:  # owners never receive the internal verdict
            run = self.run_row(r["id"]) or {}
            smart = run.get("smart") or {}
            unread = 0
            for d in (run.get("reader") or {}).get("documents", []):
                unread += sum(1 for f in d["fields"] if f["value"] == CANNOT_READ)
            extra = {"verdict": smart.get("overall"), "unreadable": unread}
        return (
            extra
            | {
                k: r[k]
                for k in (
                    "id",
                    "business_name",
                    "journey_type",
                    "assigned_branch",
                    "assigned_officer_id",
                    "status",
                    "created_at",
                    "updated_at",
                )
            }
            | {"documents": int(n)}
        )

    def can_see(self, u: User, r: dict) -> bool:
        if u.role == "owner":
            return r["owner_user_id"] == u.id
        if u.role == "manager":
            return True
        if u.role == "officer":
            return (
                r["assigned_officer_id"] == u.id
                or r["assigned_branch"] == u.branch
                or (r["assigned_branch"] is None and r["assigned_officer_id"] is None)
            )
        return False

    def get_for(self, u: User, app_id: str) -> dict:
        r = self.row(app_id)
        if not self.can_see(u, r):
            raise AppError(404, "Unknown application.")  # never confirm another user's id
        return r

    def list_for(self, u: User) -> list[dict]:
        rows = self.db.run("SELECT * FROM applications ORDER BY created_at DESC")
        return [
            self.public(dict(r), internal=u.role != "owner")
            for r in rows
            if self.can_see(u, dict(r))
        ]

    def assign(
        self, manager: User, app_id: str, branch: str | None, officer_id: str | None, users
    ) -> dict:
        self.row(app_id)
        if officer_id:
            o = users.by_id(officer_id)
            if o is None or o.role != "officer" or not o.is_active:
                raise AppError(422, "Assign to an active officer account.")
        self.db.run(
            "UPDATE applications SET assigned_branch=?, assigned_officer_id=?, updated_at=?"
            " WHERE id=?",
            (branch, officer_id, _now(), app_id),
        )
        self.audit.append(
            manager.id,
            manager.role,
            "application.assign",
            app_id,
            {"branch": branch, "officer_id": officer_id},
        )
        return self.public(self.row(app_id))

    def _touch(self, app_id: str, status: str | None = None) -> None:
        self.db.run(
            "UPDATE applications SET updated_at=?, status=COALESCE(?, status) WHERE id=?",
            (_now(), status, app_id),
        )

    # ---- documents -----------------------------------------------------------------------
    def documents(self, app_id: str) -> list[dict]:
        rows = self.db.run(
            "SELECT * FROM documents WHERE application_id=? ORDER BY created_at", (app_id,)
        )
        return [
            {
                k: r[k]
                for k in (
                    "id",
                    "original_filename",
                    "mime_type",
                    "size_bytes",
                    "sha256",
                    "created_at",
                )
            }
            for r in rows
        ]

    def _store(
        self, owner_id: str, app_id: str, doc_id: str, name: str, mime: str, data: bytes
    ) -> dict:
        if len(self.documents(app_id)) >= MAX_DOCS:
            raise AppError(400, f"At most {MAX_DOCS} documents per application.")
        sha = hashlib.sha256(data).hexdigest()
        key = f"{doc_id}_{name}"
        try:
            path = self.storage.put(owner_id, app_id, key, data)
        except StorageError as e:
            raise AppError(503, str(e)) from None
        self.db.run(
            "INSERT INTO documents(id,application_id,owner_user_id,original_filename,storage_path,"
            "mime_type,size_bytes,sha256,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (doc_id, app_id, owner_id, name, path, mime, len(data), sha, _now()),
        )
        return {
            "id": doc_id,
            "original_filename": name,
            "mime_type": mime,
            "size_bytes": len(data),
            "sha256": sha,
        }

    def upload(
        self, owner: User, app_id: str, filename: str, content_type: str | None, data: bytes
    ) -> dict:
        r = self.get_for(owner, app_id)
        if r["owner_user_id"] != owner.id:
            raise AppError(403, "Only the application owner can upload documents.")
        try:
            name, mime = uploads.validate(filename, content_type, data, self.cfg.direct_upload_max)
        except uploads.UploadError as e:
            raise AppError(e.status, e.message) from None
        doc = self._store(owner.id, app_id, _opaque_id("doc"), name, mime, data)
        self._touch(app_id)
        self.audit.append(
            owner.id,
            owner.role,
            "document.upload",
            doc["id"],
            {"application": app_id, "bytes": len(data), "sha256": doc["sha256"]},
        )
        return doc

    def signed_upload(
        self, owner: User, app_id: str, filename: str, content_type: str | None, size: int
    ) -> dict:
        r = self.get_for(owner, app_id)
        if r["owner_user_id"] != owner.id:
            raise AppError(403, "Only the application owner can upload documents.")
        try:
            name, mime = uploads.check_type(
                filename, content_type, size, self.cfg.signed_upload_max
            )
        except uploads.UploadError as e:
            raise AppError(e.status, e.message) from None
        doc_id = _opaque_id("doc")
        fn = getattr(self.storage, "signed_upload", lambda *_: None)
        try:
            url = fn(owner.id, app_id, f"{doc_id}_{name}")
        except StorageError as e:
            raise AppError(503, str(e)) from None
        if url is None:
            raise AppError(
                400,
                f"Direct upload only here: files up to "
                f"{self.cfg.direct_upload_max // (1024 * 1024)} MB.",
            )
        return {
            "doc_id": doc_id,
            "filename": name,
            "mime_type": mime,
            "upload_url": url,
            "method": "PUT",
            "max_bytes": self.cfg.signed_upload_max,
        }

    def complete_signed(self, owner: User, app_id: str, doc_id: str, filename: str) -> dict:
        r = self.get_for(owner, app_id)
        valid_id = re.fullmatch(
            r"(?:[0-9a-f]{12}|doc-[0-9a-f]{6}x[0-9a-f]{6}x[0-9a-f]{6})", doc_id or ""
        )
        if r["owner_user_id"] != owner.id or not valid_id:
            raise AppError(403, "Not allowed.")
        if self.db.run("SELECT 1 AS x FROM documents WHERE id=?", (doc_id,)):
            raise AppError(409, "Already registered.")
        name, mime = uploads.check_type(filename, None, 1, 1)  # extension + safe name only
        key = f"{doc_id}_{name}"
        try:
            data = self.storage.get(owner.id, app_id, key)
        except StorageError:
            raise AppError(404, "No uploaded object found for that id.") from None
        try:
            uploads.validate(name, mime, data, self.cfg.signed_upload_max)
        except uploads.UploadError as e:
            self.storage.delete(owner.id, app_id, key)  # never keep an object that failed checks
            raise AppError(e.status, e.message) from None
        sha = hashlib.sha256(data).hexdigest()
        self.db.run(
            "INSERT INTO documents(id,application_id,owner_user_id,original_filename,storage_path,"
            "mime_type,size_bytes,sha256,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                doc_id,
                app_id,
                owner.id,
                name,
                f"{self.cfg.supabase_bucket}/{owner.id}/{app_id}/{key}",
                mime,
                len(data),
                sha,
                _now(),
            ),
        )
        self._touch(app_id)
        self.audit.append(
            owner.id,
            owner.role,
            "document.upload",
            doc_id,
            {"application": app_id, "bytes": len(data), "via": "signed_url"},
        )
        return {
            "id": doc_id,
            "original_filename": name,
            "mime_type": mime,
            "size_bytes": len(data),
            "sha256": sha,
        }

    def doc_row(self, doc_id: str) -> dict:
        rows = self.db.run("SELECT * FROM documents WHERE id=?", (doc_id,))
        if not rows:
            raise AppError(404, "Unknown document.")
        return dict(rows[0])

    def delete_document(self, owner: User, doc_id: str) -> None:
        d = self.doc_row(doc_id)
        if d["owner_user_id"] != owner.id:
            raise AppError(404, "Unknown document.")
        if self.row(d["application_id"])["status"] == "decided":
            raise AppError(409, "This application has been decided; documents are locked.")
        self.storage.delete(
            d["owner_user_id"], d["application_id"], f"{d['id']}_{d['original_filename']}"
        )
        self.db.run("DELETE FROM documents WHERE id=?", (doc_id,))
        self._touch(d["application_id"])
        self.audit.append(
            owner.id, owner.role, "document.delete", doc_id, {"application": d["application_id"]}
        )

    def file_bytes(self, d: dict) -> bytes:
        return self.storage.get(
            d["owner_user_id"], d["application_id"], f"{d['id']}_{d['original_filename']}"
        )

    def usage(self) -> dict:
        r = self.db.run("SELECT COUNT(*) AS n, COALESCE(SUM(size_bytes),0) AS b FROM documents")[0]
        u = getattr(self.storage, "usage", lambda: {"backend": self.storage.backend})()
        return {
            "documents": int(r["n"]),
            "bytes": int(r["b"]),
            "storage": u,
            "bucket": self.cfg.supabase_bucket if self.storage.backend == "supabase" else None,
        }

    # ---- agent runs ----------------------------------------------------------------------
    def run_row(self, app_id: str) -> dict | None:
        rows = self.db.run("SELECT * FROM agent_runs WHERE application_id=?", (app_id,))
        if not rows:
            return None
        r = dict(rows[0])
        return {
            "smart": _load(r["smart_checker_json"]),
            "reader": _load(r["reader_json"]),
            "investigator": _load(r["investigator_json"]),
            "case_partner": _load(r["case_partner_json"]),
            "overrides": _load(r["officer_overrides_json"]) or [],
        }

    def _save_run(self, app_id: str, **parts) -> None:
        cur = self.run_row(app_id) or {}
        col = {
            "smart": "smart_checker_json",
            "reader": "reader_json",
            "investigator": "investigator_json",
            "case_partner": "case_partner_json",
            "overrides": "officer_overrides_json",
        }
        vals = {k: parts.get(k, cur.get(k)) for k in col}
        self.db.run(
            "INSERT INTO agent_runs(id,application_id,smart_checker_json,reader_json,"
            "investigator_json,case_partner_json,officer_overrides_json,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(application_id) DO UPDATE SET "
            "smart_checker_json=excluded.smart_checker_json, reader_json=excluded.reader_json, "
            "investigator_json=excluded.investigator_json, case_partner_json=excluded.case_partner_json, "
            "officer_overrides_json=excluded.officer_overrides_json, updated_at=excluded.updated_at",
            (uuid.uuid4().hex, app_id, *(_j(vals[k]) for k in col), _now()),
        )

    @staticmethod
    def effective_reader(reader: dict, overrides: list[dict]) -> dict:
        """Reader output with officer settlements applied; the paper value stays in `original`."""
        eff = copy.deepcopy(reader)
        for o in overrides:
            for d in eff["documents"]:
                if d["source_file"] == o["source_file"]:
                    for f in d["fields"]:
                        if f["line"] == o["line"] and f["name"] == o["field"]:
                            f["value"], f["sure"] = o["officer_value"], True
                            f["notes"] = f"Officer-entered; the paper reads {o['original']}."
        return eff

    def _smart(self, reader: dict, app: dict, overrides: list[dict]) -> dict:
        eff = ReaderResult.model_validate(self.effective_reader(reader, overrides))
        out = run_smart_checks(eff, self.eval_date, series_key=app["business_key"]).dump()
        out["overrides_applied"] = len(overrides)
        return out

    def _agents(self, app_id: str, caller: str) -> None:
        """Agents 2 and 3. Their inputs come through the MCP gateway; the run is traced there."""
        ctx = self.gateway.call(
            "get_application_context", {"application_id": app_id, "audience": "officer"}, caller
        )
        mem = self.gateway.call(
            "search_case_memory",
            {"application_id": app_id, "query": "explanation reason difference visit", "k": 12},
            caller,
        )
        inv = inv_mod.investigate(ctx["facts"], self.decider)
        cp = partner(ctx["facts"], inv, mem["chunks"], self.decider)
        self._save_run(app_id, investigator=inv, case_partner=cp)

    def analyze(self, actor: User, app_id: str) -> dict:
        app = self.get_for(actor, app_id)
        docs = self.documents(app_id)
        if not docs:
            raise AppError(400, "Upload at least one document first.")
        files = {}
        for d in docs:
            row = self.doc_row(d["id"])
            files[f"{d['original_filename']}"] = self.file_bytes(row)
        try:
            reader = read_files(files, presidio=self.cfg.presidio, ocr=self.ocr).model_dump()
        except (ShieldError, ReaderError):
            raise AppError(422, "A document was withheld by the privacy shield.") from None
        old = self.run_row(app_id) or {}
        overrides = old.get("overrides", [])
        smart = self._smart(reader, app, overrides)
        self._save_run(app_id, reader=reader, smart=smart, overrides=overrides)
        self._agents(app_id, "analyze")
        n = self.db.run(
            "SELECT COUNT(DISTINCT visit_label) AS n FROM case_memory_chunks WHERE "
            "business_key=? AND source_type='analysis'",
            (app["business_key"],),
        )[0]["n"]
        summary = (
            "; ".join(c["detail"] for c in smart["checks"] if c["status"] != "PASS")
            or "All checks passed."
        )
        try:
            self.memory.add(
                app["business_key"],
                app_id,
                f"Visit {int(n) + 1}",
                "analysis",
                f"Findings: {summary}",
            )
        except ShieldError:
            pass  # a summary that cannot be masked is simply not remembered
        self._touch(app_id, "in_review")
        self.audit.append(
            actor.id,
            actor.role,
            "application.analyze",
            app_id,
            {"overall": smart["overall"], "ai_mode": self.flags()["ai_mode"]},
        )
        return self.officer_context(app_id)

    # ---- views ---------------------------------------------------------------------------
    def snippet(self, app_id: str, source_file: str, line: int) -> dict:
        """A few masked lines around a cited line, for the officer's source drawer."""
        from finai.agent1.reader import _text_of
        from finai.agent1.shield import mask

        d = next((x for x in self.documents(app_id) if x["original_filename"] == source_file), None)
        if d is None or not 1 <= line <= 100000:
            raise AppError(404, "No such source line.")
        text, why = _text_of(source_file, self.file_bytes(self.doc_row(d["id"])), self.ocr)
        if text is None:
            raise AppError(422, why or "Cannot show this file.")
        lines = mask(text, strict=False).text.splitlines()
        lo, hi = max(1, line - 2), min(len(lines), line + 2)
        return {
            "source_file": source_file,
            "line": line,
            "lines": [
                {"n": n, "text": lines[n - 1], "cited": n == line} for n in range(lo, hi + 1)
            ],
            "note": "Personal names and numbers are hidden in this view.",
        }

    def masked_counts(self, app_id: str) -> dict:
        run = self.run_row(app_id) or {}
        out = {}
        for d in (run.get("reader") or {}).get("documents", []):
            out[d["source_file"]] = {
                "hidden": d.get("masked", {}),
                "skipped": d.get("skipped_reason"),
            }
        return out

    def officer_context(self, app_id: str) -> dict:
        app = self.row(app_id)
        run = self.run_row(app_id) or {}
        return {
            "application": self.public(app),
            "smart": run.get("smart"),
            "reader": run.get("reader"),
            "investigator": run.get("investigator"),
            "case_partner": run.get("case_partner"),
            "overrides": run.get("overrides", []),
            "documents": self.documents(app_id),
        }

    def owner_view(self, app_id: str) -> dict:
        """What the owner may see: document status and a plain checklist. No checks, no labels."""
        app = self.row(app_id)
        run = self.run_row(app_id) or {}
        return {
            "application": self.public(app),
            "documents": self.documents(app_id),
            "checklist": (run.get("case_partner") or {}).get("owner_checklist", []),
            "reviewed": bool(run.get("smart")),
        }

    # ---- override ------------------------------------------------------------------------
    def override(
        self,
        officer: User,
        app_id: str,
        source_file: str,
        line: int,
        field: str,
        officer_value: str,
        reason: str,
    ) -> dict:
        app = self.get_for(officer, app_id)
        run = self.run_row(app_id)
        if not run or not run["reader"]:
            raise AppError(409, "Analyse the application first.")
        reason, value = (reason or "").strip(), (officer_value or "").strip()
        if not 10 <= len(reason) <= 1000:
            raise AppError(422, "Give a reason of 10 to 1000 characters.")
        if not value or len(value) > 300 or value == CANNOT_READ:
            raise AppError(422, "Enter the value you confirmed (up to 300 characters).")
        if leaks(value, strict=False):
            raise AppError(422, "That value looks like personal data and cannot be stored.")
        target = next(
            (
                f
                for d in run["reader"]["documents"]
                if d["source_file"] == source_file
                for f in d["fields"]
                if f["line"] == line and f["name"] == field
            ),
            None,
        )
        if target is None or target["value"] != CANNOT_READ:
            raise AppError(422, "Only a field the Reader marked [cannot read] can be settled.")
        if any(o["source_file"] == source_file and o["line"] == line for o in run["overrides"]):
            raise AppError(409, "This field was already settled.")
        entry = {
            "source_file": source_file,
            "line": line,
            "field": field,
            "original": CANNOT_READ,
            "officer_value": value,
            "reason": reason,
            "by": officer.id,
            "at": _now(),
        }
        overrides = [*run["overrides"], entry]
        smart = self._smart(run["reader"], app, overrides)
        self._save_run(app_id, overrides=overrides, smart=smart)
        self._agents(app_id, "override")
        self.audit.append(
            officer.id,
            officer.role,
            "officer.override",
            app_id,
            {"field": field, "source_file": source_file, "line": line, "reason": reason},
        )
        return self.officer_context(app_id)

    # ---- chat ----------------------------------------------------------------------------
    def _msg(
        self,
        app_id,
        audience,
        sender_role,
        sender_id,
        body,
        *,
        draft=False,
        escalated=False,
        cites=None,
    ) -> dict:
        mid = _opaque_id("msg")
        self.db.run(
            "INSERT INTO chat_messages(id,application_id,audience,sender_role,sender_user_id,body,"
            "is_draft,escalated_to_officer,citations_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                mid,
                app_id,
                audience,
                sender_role,
                sender_id,
                body,
                bool(draft),
                bool(escalated),
                _j(cites or []),
                _now(),
            ),
        )
        return self._pub_msg(self.db.run("SELECT * FROM chat_messages WHERE id=?", (mid,))[0])

    @staticmethod
    def _pub_msg(r) -> dict:
        r = dict(r)
        return {
            "id": r["id"],
            "audience": r["audience"],
            "sender_role": r["sender_role"],
            "body": r["body"],
            "is_draft": bool(r["is_draft"]),
            "escalated_to_officer": bool(r["escalated_to_officer"]),
            "citations": _load(r["citations_json"]) or [],
            "created_at": r["created_at"],
        }

    def messages(self, app_id: str, viewer: User) -> list[dict]:
        rows = self.db.run(
            "SELECT * FROM chat_messages WHERE application_id=? ORDER BY created_at, id", (app_id,)
        )
        out = []
        for r in rows:
            r = dict(r)
            if viewer.role == "owner" and (r["audience"] != "owner" or r["is_draft"]):
                continue  # owners never see officer-side notes or unsent drafts
            out.append(self._pub_msg(r))
        return out

    def chat(self, user: User, app_id: str, text: str, escalate: bool = False) -> dict:
        if not self.flags()["chat_enabled"]:
            raise AppError(503, "Chat is switched off by the branch manager.")
        self.get_for(user, app_id)
        text = (text or "").strip()
        if not 1 <= len(text) <= 1000:
            raise AppError(422, "Write 1 to 1000 characters.")
        if leaks(text, strict=False):
            raise AppError(422, "Please don't type personal numbers or emails into the chat.")
        if user.role == "owner":
            q = self._msg(app_id, "owner", "owner", user.id, text, escalated=escalate)
            self.audit.append(
                user.id, user.role, "chat.escalate" if escalate else "chat.ask", app_id, {}
            )
            if escalate:
                return {"message": q, "reply": None, "escalated": True}
            ans = self._reply("owner", text, app_id)
            a = self._msg(app_id, "owner", "assistant", None, ans["text"])
            return {"message": q, "reply": a, "escalated": False}
        if user.role != "officer":
            raise AppError(403, "Not allowed.")
        q = self._msg(app_id, "officer", "officer", user.id, text)
        ans = self._reply("officer", text, app_id)
        a = self._msg(app_id, "officer", "assistant", None, ans["text"], cites=ans["citations"])
        # a suggested reply to the owner, held as a draft until the officer presses Send
        d = self._msg(app_id, "owner", "assistant", None, ans["owner_draft"], draft=True)
        return {"message": q, "reply": a, "draft": d}

    def _reply(self, audience: str, text: str, app_id: str) -> dict:
        app = self.row(app_id)
        ctx = self.gateway.call(
            "get_application_context",
            {"application_id": app_id, "audience": audience},
            f"agent4-{audience}",
        )
        full = {
            "status": app["status"],
            "investigator": ctx.get("investigator"),
            "case_partner": ctx.get("case_partner"),
            "smart": ctx.get("smart"),
            "memory": [],
        }
        if audience == "officer":
            full["memory"] = self.gateway.call(
                "search_case_memory",
                {"application_id": app_id, "query": text, "k": 3},
                "agent4-officer",
            )["chunks"]
        else:  # the owner context carries only the checklist
            full["case_partner"] = {"owner_checklist": ctx.get("checklist", [])}
        out = reply(audience, text, full, self.decider)
        if audience == "officer":
            r2 = reply
            owner_ctx = {**full, "memory": []}
            owner_ctx["case_partner"] = {
                "owner_checklist": (ctx.get("case_partner") or {}).get("owner_checklist", [])
            }
            out["owner_draft"] = r2("owner", text, owner_ctx, self.decider)["text"]
        return out

    def send_draft(self, officer: User, app_id: str, msg_id: str) -> dict:
        self.get_for(officer, app_id)
        rows = self.db.run(
            "SELECT * FROM chat_messages WHERE id=? AND application_id=?", (msg_id, app_id)
        )
        if not rows or not rows[0]["is_draft"]:
            raise AppError(404, "No draft with that id.")
        body = rows[0]["body"]
        if not client_safe(body) or PROMISE.search(body):
            raise AppError(
                422,
                "This wording is not safe to send to the owner (internal terms or an "
                "approval promise). Edit the draft first.",
            )
        self.db.run(
            "UPDATE chat_messages SET is_draft=?, sender_role=?, sender_user_id=? WHERE id=?",
            (False, "officer", officer.id, msg_id),
        )
        self.audit.append(officer.id, officer.role, "chat.send_draft", app_id, {"message": msg_id})
        return self._pub_msg(self.db.run("SELECT * FROM chat_messages WHERE id=?", (msg_id,))[0])

    def edit_draft(self, officer: User, app_id: str, msg_id: str, body: str) -> dict:
        self.get_for(officer, app_id)
        body = (body or "").strip()
        if not 1 <= len(body) <= 2000 or leaks(body, strict=False):
            raise AppError(422, "Draft must be 1 to 2000 characters with no personal numbers.")
        rows = self.db.run(
            "SELECT * FROM chat_messages WHERE id=? AND application_id=?", (msg_id, app_id)
        )
        if not rows or not rows[0]["is_draft"]:
            raise AppError(404, "No draft with that id.")
        self.db.run("UPDATE chat_messages SET body=? WHERE id=?", (body, msg_id))
        return self._pub_msg(self.db.run("SELECT * FROM chat_messages WHERE id=?", (msg_id,))[0])
