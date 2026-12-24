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
from finai.ids import letters_only_id, opaque_id
from finai.memory import CaseMemory
from finai.smart_checker import run_smart_checks
from finai.storage import DocumentStorage, StorageError

JOURNEYS = ("full_onboarding",)  # the loan-review journey was retired (docs/loan-deprecation.md)
MAX_DOCS = 20


class AppError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _now() -> str:
    return datetime.now(UTC).isoformat()


_opaque_id = opaque_id  # see finai.ids


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "business"


# "nothing else is needed", "you're all set", "no further documents are required"
DENIES_NEED = re.compile(
    r"\bnothing\b(?! wrong)|\ball set\b|\ball done\b|\bno (?:more|further|other|additional)\b"
    r"|(?:\bnot|n['\u2019]t) (?:need|require|have to)\b|\beverything\b[^.]{0,40}\b(?:order|complete|received)\b"
    r"|\bhave (?:all|everything)\b|\bno (?:documents?|files?|action)\b",
    re.I,
)
# "your GST certificate is not required" names the document but denies the need for it
DENIES_ITEM = re.compile(
    r"(?:\bnot|n['\u2019]t|\bno longer)\s+(?:be\s+)?(?:required|needed|necessary|need|require)\b|\boptional\b",
    re.I,
)


def mentions(answer: str, need: dict, needs: list[dict]) -> bool:
    """Does the answer name this requirement, in whatever words? The filename with or without its
    ending, or the kind of document when only one requirement is about that kind."""
    from finai.ai.wording import label

    def norm(s: str) -> str:
        return re.sub(r"[\W_]+", " ", s.lower()).strip()

    said = [s for s in re.split(r"[.!?;]\s+|\n", answer) if not DENIES_ITEM.search(s)]
    text = f" {norm('. '.join(said))} "
    if need["file"]:
        stem = norm(need["file"].rsplit(".", 1)[0])
        if f" {norm(need['file'])} " in text or (len(stem) > 5 and f" {stem} " in text):
            return True
    if need["kind"] != "unknown" and sum(n["kind"] == need["kind"] for n in needs) == 1:
        name = norm(label(need["kind"]))
        # people say "your invoice", not "your tax invoice"
        return f" {name} " in text or (name.endswith(" invoice") and " invoice " in text)
    return norm(need["text"]) in text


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
        self.ai_queue = None  # set by the app: durable job queue for the AI worker
        self.agentic = None  # set by the app: the Supervisor (see finai.ai.supervisor)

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

    def decider_for(self, app_id: str):
        """Nothing about a case the owner has blocked may reach a model, whoever asks about it."""
        from finai.ai.jobs import held_cases

        return self.sample_decider if app_id in held_cases() else self.decider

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
        entity_type: str | None = None,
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
        if entity_type:
            self.db.run("UPDATE applications SET entity_type=? WHERE id=?", (entity_type, aid))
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
            if not u.is_active:
                return False
            if r["assigned_officer_id"]:  # explicit assignment is exclusive, whatever the branch
                return r["assigned_officer_id"] == u.id
            if self.cfg.agentic_supervisor:  # assignment is automatic: there is no shared queue
                return False
            if r["assigned_branch"]:  # a branch queue needs a real, equal branch (None != None)
                return bool(u.branch) and r["assigned_branch"] == u.branch
            return True  # the unassigned triage queue is open to every active officer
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
        prev = self.row(app_id)["assigned_officer_id"]
        self.db.run(
            "UPDATE applications SET assigned_branch=?, assigned_officer_id=?, updated_at=?"
            " WHERE id=?",
            (branch, officer_id, _now(), app_id),
        )
        if self.agentic is not None:  # the legacy manual route leaves assignment history too
            self.agentic.assignments.record_manual(manager, app_id, officer_id, prev)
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
            "SELECT * FROM documents WHERE application_id=? AND superseded_at IS NULL ORDER BY created_at",
            (app_id,),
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
                    "stage",
                    "stage_detail",
                    "stage_at",
                )
            }
            for r in rows
        ]

    # ---- durable progress ----------------------------------------------------------------
    def _stage(
        self, app_id: str, doc_id: str | None, stage: str, detail: str | None = None
    ) -> None:
        """Record a real step: the document row holds the current stage, case_events the history."""
        now = _now()
        if doc_id:
            self.db.run(
                "UPDATE documents SET stage=?, stage_detail=?, stage_at=? WHERE id=?",
                (stage, detail, now, doc_id),
            )
        self.db.run(
            "INSERT INTO case_events(id,application_id,document_id,stage,detail,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (_opaque_id("evt"), app_id, doc_id, stage, detail, now),
        )

    def _invalidate(self, app_id: str, why: str) -> None:
        """Evidence changed: earlier checks no longer describe the file set, so drop them."""
        had = self.db.run("SELECT 1 AS x FROM agent_runs WHERE application_id=?", (app_id,))
        self.db.run("DELETE FROM agent_runs WHERE application_id=?", (app_id,))
        if had:
            for d in self.documents(app_id):
                self._stage(app_id, d["id"], "saved", "Files changed, so checks must run again.")
            self._stage(app_id, None, "reset", why)
        if self.ai_queue is not None:
            from finai.ai.worker import reset_case

            reset_case(self, app_id)
        self.db.run(
            "UPDATE applications SET status='draft', updated_at=? WHERE id=? AND status<>'decided'",
            (_now(), app_id),
        )

    def _register(
        self, owner_id: str, app_id: str, doc_id: str, name: str, mime: str, data: bytes, path: str
    ) -> dict:
        """DB metadata for a stored object. Count, duplicate check and insert are one atomic unit
        (advisory-locked on Postgres), so two instances cannot both slip past the limits."""
        sha = hashlib.sha256(data).hexdigest()
        with self.db.tx(f"docs:{app_id}"):
            if self.row(app_id)["status"] == "decided":
                raise AppError(409, "This application has been decided; documents are locked.")
            docs = self.documents(app_id)
            if len(docs) >= MAX_DOCS:
                raise AppError(400, f"At most {MAX_DOCS} documents per application.")
            if any(d["sha256"] == sha for d in docs):
                raise AppError(409, "That exact file is already in this application.")
            self.db.run(
                "INSERT INTO documents(id,application_id,owner_user_id,original_filename,"
                "storage_path,mime_type,size_bytes,sha256,created_at,stage,stage_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    doc_id,
                    app_id,
                    owner_id,
                    name,
                    path,
                    mime,
                    len(data),
                    sha,
                    _now(),
                    "saved",
                    _now(),
                ),
            )
            self._invalidate(app_id, "A file was added, so earlier checks were cleared.")
            self._stage(app_id, doc_id, "saved", "Stored privately and recorded.")
        return {
            "id": doc_id,
            "original_filename": name,
            "mime_type": mime,
            "size_bytes": len(data),
            "sha256": sha,
            "stage": "saved",
        }

    def _store(
        self, owner_id: str, app_id: str, doc_id: str, name: str, mime: str, data: bytes
    ) -> dict:
        key = f"{doc_id}_{name}"
        try:
            path = self.storage.put(owner_id, app_id, key, data)
        except StorageError as e:
            raise AppError(503, str(e)) from None
        try:
            return self._register(owner_id, app_id, doc_id, name, mime, data, path)
        except BaseException:
            self.storage.delete(owner_id, app_id, key)  # no orphan object without a DB row
            raise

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
        self._ai_enqueue(doc)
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
        name, mime = uploads.check_type(filename, None, 1, 1)  # extension + safe name only
        existing = self.db.run("SELECT * FROM documents WHERE id=?", (doc_id,))
        if existing:  # idempotent: a retried completion returns the same record
            d = existing[0]
            if d["application_id"] != app_id or d["owner_user_id"] != owner.id:
                raise AppError(403, "Not allowed.")
            return {
                k: d[k] for k in ("id", "original_filename", "mime_type", "size_bytes", "sha256")
            }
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
        path = f"{self.cfg.supabase_bucket}/{owner.id}/{app_id}/{key}"
        try:
            doc = self._register(owner.id, app_id, doc_id, name, mime, data, path)
        except BaseException:
            self.storage.delete(owner.id, app_id, key)
            raise
        self._ai_enqueue(doc)
        self.audit.append(
            owner.id,
            owner.role,
            "document.upload",
            doc_id,
            {
                "application": app_id,
                "bytes": len(data),
                "via": "signed_url",
                "sha256": doc["sha256"],
            },
        )
        return doc

    def _ai_enqueue(self, doc: dict) -> None:
        """Upload returns at once; the AI worker picks the job up later. Off unless enabled."""
        if self.ai_queue is None or not self.cfg.ai_pipeline:
            return
        from finai.ai.worker import enqueue_document

        # the stage first: once the job exists the worker may finish before the next line runs
        app_id = self.row_app_of(doc["id"])
        self._stage(app_id, doc["id"], "queued", "Waiting to be read.")
        enqueue_document(self, self.ai_queue, doc)
        if self.agentic is not None:  # a durable supervisor run starts with the upload job
            self.agentic.on_upload(app_id)

    def row_app_of(self, doc_id: str) -> str:
        return self.doc_row(doc_id)["application_id"]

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
        with self.db.tx(f"docs:{d['application_id']}"):
            self.db.run("DELETE FROM documents WHERE id=?", (doc_id,))
            self._invalidate(
                d["application_id"], "A file was removed, so earlier checks were cleared."
            )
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
            (letters_only_id(), app_id, *(_j(vals[k]) for k in col), _now()),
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

    def _case_requirements(self, app_id: str) -> tuple[dict, list[dict]]:
        """What the stored pipeline records say the owner still has to do, naming each file."""
        from finai.ai import case_facts, report

        facts = case_facts.load(self, self.ai_queue, app_id)
        names = {e["doc"]["id"]: e["doc"]["original_filename"] for e in facts["entries"]}
        kinds = {
            e["doc"]["id"]: e["extraction"]["doc_type"] for e in facts["entries"] if e["extraction"]
        }
        out = []
        for r in report.requirements(facts):
            name = names.get(r["document_id"])
            out.append(
                {
                    "ref": r["document_id"] or r.get("document_type") or r["kind"],
                    "file": name,
                    "kind": r.get("document_type") or kinds.get(r["document_id"], "unknown"),
                    "text": f"{name}: {r['message']}" if name else r["message"],
                }
            )
        return facts, out

    def typed_by_people(self, app_id: str) -> list[str]:
        """Free text that staff wrote on this case. It appears inside requirements and history."""
        out: list[str] = []
        for sql in (
            "SELECT reason FROM document_replacement_requests WHERE application_id=?",
            "SELECT reason FROM document_replacements WHERE application_id=?",
            "SELECT reason FROM field_corrections WHERE application_id=?",
            "SELECT reason FROM decisions WHERE packet_id=?",
        ):
            out += [r["reason"] for r in self.db.run(sql, (app_id,)) if r["reason"]]
        return out

    def _supported_items(self, app_id: str) -> list[dict]:
        """The only things the Case Partner may ask about: requirements and failed checks."""
        facts, reqs = self._case_requirements(app_id)
        items = [{"ref": r["ref"], "text": r["text"], "required": True} for r in reqs]
        checks = json.loads((facts["ai"] or {}).get("checks_json") or "[]")
        items += [
            {"ref": c["id"], "text": c["detail"], "required": False}
            for c in checks
            if c["status"] in ("discrepancy_found", "unable_to_read")
        ]
        return items

    def _agents(self, app_id: str, caller: str) -> None:
        """Agents 2 and 3. Their inputs come through the MCP gateway; the run is traced there."""
        if self.cfg.ai_pipeline:  # both work from the worker's current checks, not the old reader
            from finai.ai import explanations, visits

            explanations.prepare(self, app_id)
            visits.prepare_partner(self, app_id)
            return
        ctx = self.gateway.call(
            "get_application_context", {"application_id": app_id, "audience": "officer"}, caller
        )
        inv = inv_mod.investigate(ctx["facts"], self.decider_for(app_id))
        mem = self.gateway.call(
            "search_case_memory",
            {"application_id": app_id, "query": "explanation reason difference visit", "k": 12},
            caller,
        )
        self._save_run(
            app_id,
            investigator=inv,
            case_partner=partner(ctx["facts"], inv, mem["chunks"], self.decider_for(app_id)),
        )

    def analyze(self, actor: User, app_id: str) -> dict:
        app = self.get_for(actor, app_id)
        docs = self.documents(app_id)
        if not docs:
            raise AppError(400, "Upload at least one document first.")
        if app["status"] == "decided":
            raise AppError(409, "This application has been decided.")
        if self.cfg.ai_pipeline:
            return self._analyze(actor, app, docs)
        self._stage(app_id, None, "queued", "Checks requested.")
        for d in docs:
            self._stage(app_id, d["id"], "queued", "Waiting to be read.")
        try:
            return self._analyze(actor, app, docs)
        except BaseException:
            # a failure must not leave any file claiming to be mid-way
            for d in self.documents(app_id):
                if d["stage"] in ("queued", "reading", "checking"):
                    self._stage(
                        app_id, d["id"], "read_failed", "Reading stopped. Please try again."
                    )
            raise

    def refresh_smart_check(self, app_id: str) -> bool:
        """Recompute the legacy Smart Checker verdict from the CURRENT (non-superseded) documents.

        The officer decision gate reads `agent_runs.smart`. After an owner replaces a document that
        verdict would be stale (a fixed HARD_FAIL still blocking, or a new fault not yet blocking),
        so the supervisor calls this once the case-level results are current. Only applications that
        already have a stored verdict are touched; no stage, status or notification changes. Returns
        True when the verdict was recomputed."""
        run = self.run_row(app_id)
        app = self.row(app_id)
        if not run or not run.get("smart") or app["status"] == "decided":
            return False
        docs = self.documents(app_id)
        if not docs:
            return False
        try:
            files = {d["original_filename"]: self.file_bytes(self.doc_row(d["id"])) for d in docs}
            reader = read_files(files, presidio=self.cfg.presidio, ocr=self.ocr).model_dump()
        except (StorageError, ShieldError, ReaderError):
            return False  # keep the previous verdict; the next run tries again
        overrides = run.get("overrides", [])
        smart = self._smart(reader, app, overrides)
        self._save_run(app_id, reader=reader, smart=smart, overrides=overrides)
        return True

    def _findings_summary(self, app_id: str, smart: dict) -> str:
        """What case memory keeps of this visit. The worker's checks count when they exist: the
        older reader can miss every figure of a scan and would then report nothing wrong."""
        if self.cfg.ai_pipeline:
            from finai.ai import case_facts

            ai = case_facts.load(self, self.ai_queue, app_id)["ai"]
            if checks := json.loads((ai or {}).get("checks_json") or "[]"):
                bad = [
                    c["detail"]
                    for c in checks
                    if c["status"] in ("discrepancy_found", "unable_to_read")
                ]
                return "; ".join(bad) or "No discrepancy found by the document checks."
        if not smart["checks"]:
            return "No checks could be made on these documents."
        bad = [c["detail"] for c in smart["checks"] if c["status"] != "PASS"]
        return "; ".join(bad) or "All checks passed."

    def _analyze(self, actor: User, app: dict, docs: list[dict]) -> dict:
        app_id = app["id"]
        # With the pipeline on, only the background worker writes document and case stages.
        stage = (lambda *_: None) if self.cfg.ai_pipeline else self._stage
        files = {}
        for d in docs:
            stage(app_id, d["id"], "reading", "Reading this file.")
            row = self.doc_row(d["id"])
            try:
                files[f"{d['original_filename']}"] = self.file_bytes(row)
            except StorageError:
                stage(app_id, d["id"], "read_failed", "The stored file could not be opened.")
                raise AppError(
                    503, "A stored document could not be opened. Please retry."
                ) from None
        try:
            reader = read_files(files, presidio=self.cfg.presidio, ocr=self.ocr).model_dump()
        except (ShieldError, ReaderError):
            for d in docs:
                stage(app_id, d["id"], "read_failed", "This file was withheld for privacy.")
            raise AppError(422, "A document was withheld by the privacy shield.") from None
        for d in docs:
            stage(app_id, d["id"], "checking", "Checking what was read.")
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
        summary = self._findings_summary(app_id, smart)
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
        if not self.cfg.ai_pipeline:
            self._finish_stages(app_id, reader)
            self._touch(app_id, "in_review")
        self.audit.append(
            actor.id,
            actor.role,
            "application.analyze",
            app_id,
            {"overall": smart["overall"], "ai_mode": self.flags()["ai_mode"]},
        )
        return self.officer_context(app_id)

    def _finish_stages(self, app_id: str, reader: dict) -> None:
        """Final per-file stage from what the Reader really produced. The wording is owner-safe:
        it says whether a file could be read, never what the internal checks concluded."""
        by_file = {x["source_file"]: x for x in reader.get("documents", [])}
        for d in self.documents(app_id):
            x = by_file.get(d["original_filename"])
            if x is None or x.get("skipped_reason"):
                self._stage(
                    app_id,
                    d["id"],
                    "read_failed",
                    "We could not read this file. Please upload a clearer copy.",
                )
            elif any(f["value"] == CANNOT_READ for f in x["fields"]):
                self._stage(
                    app_id,
                    d["id"],
                    "needs_attention",
                    "Part of this file was hard to read. A clearer copy may help.",
                )
            else:
                self._stage(app_id, d["id"], "ready_for_officer", "Read and checked.")
        self._stage(app_id, None, "in_review", "Passed to a reviewer.")

    # ---- views ---------------------------------------------------------------------------
    def client_identity(self, app_id: str) -> dict:
        """Who the officer is dealing with: only fields the owner typed into their own account,
        plus the application. No contact details, no identifiers read from documents."""
        app = self.row(app_id)
        u = self.db.run(
            "SELECT full_name, organization FROM users WHERE id=?", (app["owner_user_id"],)
        )
        u = u[0] if u else {"full_name": "", "organization": ""}
        return {
            "case_id": app_id,
            "client_name": u["full_name"],
            "enterprise": app["business_name"],
            "organization": u["organization"],
            "status": app["status"],
            "submitted_at": app["created_at"],
            "updated_at": app["updated_at"],
        }

    def document_content(self, officer: User, app_id: str, doc_id: str) -> tuple[bytes, str, str]:
        """ADR-0020: audited human-review access to a synthetic original. Authorisation is
        re-checked on every call: role, active account, assignment, and doc-to-application."""
        if officer.role != "owner" and not self.cfg.original_view:
            raise AppError(403, "Viewing original files is switched off on this server.")
        case = self.get_for(officer, app_id)  # role/active; 404s for anyone else's case
        if officer.role == "officer" and case["assigned_officer_id"] != officer.id:
            # Seeing a case in the queue is not enough: originals open only for the officer a
            # manager explicitly assigned. The refusal is audited, without any document content.
            self.audit.append(
                officer.id,
                officer.role,
                "document.view_denied",
                doc_id,
                {"application": app_id, "reason": "not_assigned"},
            )
            raise AppError(403, "Original files open only for the officer assigned to this case.")
        rows = self.db.run(
            "SELECT * FROM documents WHERE id=? AND application_id=?", (doc_id, app_id)
        )
        if not rows:
            raise AppError(404, "Unknown document.")
        d = dict(rows[0])
        try:
            data = self.file_bytes(d)
        except StorageError:
            raise AppError(404, "Document not available.") from None
        if hashlib.sha256(data).hexdigest() != d["sha256"]:
            raise AppError(409, "The stored file no longer matches its recorded checksum.")
        # audited without content, tokens or URLs
        self.audit.append(
            officer.id,
            officer.role,
            "document.view",
            doc_id,
            {"application": app_id, "bytes": len(data), "staff_level": officer.staff_level},
        )
        return data, d["mime_type"], d["original_filename"]

    def timeline(self, app_id: str) -> list[dict]:
        rows = self.db.run(
            "SELECT stage, detail, document_id, created_at FROM case_events "
            "WHERE application_id=? ORDER BY created_at, id",
            (app_id,),
        )
        return [dict(r) for r in rows]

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

    STALE_S = 300  # a file "reading" for longer than this was interrupted (instance recycled)
    DECISION_WORDS = {
        "APPROVE": "Your reviewer has approved this application.",
        "REQUEST_RESCAN": "Your reviewer needs clearer or additional documents.",
        "ESCALATE_HARD_FAIL": "Your application has been referred for further review.",
    }

    def _owner_docs(self, app_id: str) -> list[dict]:
        out = []
        now = datetime.now(UTC)
        for d in self.documents(app_id):
            if d["stage"] in ("queued", "reading", "checking") and d["stage_at"]:
                age = (now - datetime.fromisoformat(d["stage_at"])).total_seconds()
                if age > self.STALE_S:
                    d = {
                        **d,
                        "stage": "read_failed",
                        "stage_detail": "Reading was interrupted. Press retry.",
                    }
            out.append(d)
        return out

    def owner_view(self, app_id: str) -> dict:
        """What the owner may see: durable per-file progress, a plain checklist, the timeline and
        any decision in plain words. No checks, scores, flags, drafts or officer notes."""
        app = self.row(app_id)
        run = self.run_row(app_id) or {}
        docs = self._owner_docs(app_id)
        busy = any(d["stage"] in ("queued", "reading", "checking") for d in docs)
        failed = any(d["stage"] == "read_failed" for d in docs)
        dec = self.db.run(
            "SELECT decision, recorded_at FROM decisions WHERE packet_id=? ORDER BY seq DESC LIMIT 1",
            (app_id,),
        )
        decision = (
            {
                "outcome": dec[0]["decision"],
                "message": self.DECISION_WORDS.get(dec[0]["decision"], "A decision was recorded."),
                "recorded_at": dec[0]["recorded_at"],
            }
            if dec
            else None
        )
        if decision and decision["outcome"] == "REQUEST_RESCAN":
            sent = datetime.fromisoformat(decision["recorded_at"])
            if any(datetime.fromisoformat(d["created_at"]) > sent for d in docs):
                decision = {
                    **decision,
                    "outcome": "RESCAN_ANSWERED",
                    "message": "You sent new papers. A KYC Officer will take another look.",
                }
        events = [
            {
                "stage": e["stage"],
                "detail": e["detail"],
                "at": e["created_at"],
                "doc": e["document_id"],
            }
            for e in self.timeline(app_id)
        ]
        for m in self.db.run(
            "SELECT created_at FROM chat_messages WHERE application_id=? AND audience='owner' "
            "AND sender_role='officer' AND is_draft=?",
            (app_id, False),
        ):
            events.append(
                {
                    "stage": "reviewer_reply",
                    "detail": "A reviewer sent you a message.",
                    "at": m["created_at"],
                    "doc": None,
                }
            )
        if decision:
            events.append(
                {
                    "stage": "decided",
                    "detail": decision["message"],
                    "at": decision["recorded_at"],
                    "doc": None,
                }
            )
        events.sort(key=lambda e: e["at"])
        return {
            "application": self.public(app),
            "documents": docs,
            "checklist": (run.get("case_partner") or {}).get("owner_checklist", []),
            "reviewed": bool(run.get("smart")),
            "job": {"state": "running" if busy else "failed" if failed else "idle"},
            "timeline": events,
            "decision": decision,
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
        sent = self.db.run(
            "SELECT message_id FROM communication_log WHERE application_id=?", (app_id,)
        )
        automatic = {
            r["message_id"] for r in sent
        }  # written by the case, not a reply to a question
        out = []
        for r in rows:
            r = dict(r)
            if viewer.role == "owner" and (r["audience"] != "owner" or r["is_draft"]):
                continue  # owners never see officer-side notes or unsent drafts
            out.append(self._pub_msg(r) | {"automatic": r["id"] in automatic})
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
        d = None
        if ans["owner_draft"]:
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
            "typed": self.typed_by_people(app_id),
        }
        if audience == "officer":
            full["memory"] = self.gateway.call(
                "search_case_memory",
                {"application_id": app_id, "query": text, "k": 3},
                "agent4-officer",
            )["chunks"]
        else:  # the owner context carries only the checklist
            full["case_partner"] = {"owner_checklist": ctx.get("checklist", [])}
        reqs = []
        if audience == "owner" and self.cfg.ai_pipeline:
            facts, reqs = self._case_requirements(app_id)
            full["status_text"] = facts["stage"].message
            full["case_partner"] = {"owner_checklist": [r["text"] for r in reqs]}
        out = reply(audience, text, full, self.decider_for(app_id))
        missing = [r for r in reqs if not mentions(out["text"], r, reqs)]
        if missing:  # never let an answer leave out, or deny, something the owner must do
            needed = "Still needed from you: " + " ".join(r["text"] for r in reqs)
            if out["decider"].startswith("unavailable"):
                out["text"] = f"{out['text']} From your file: {needed}"
            elif not (DENIES_NEED.search(out["text"]) or DENIES_ITEM.search(out["text"])):
                rest = " ".join(r["text"] for r in missing)
                out["text"] = f"{out['text']} Still needed from you: {rest}"
                out["decider"] += " (a reminder was added by rules)"
            else:
                out["text"] = f"{full['status_text']} {needed}"
                out["decider"] = "rules only, not AI-written (the model omitted a requirement)"
        if audience == "officer":
            r2 = reply
            owner_ctx = {**full, "memory": []}
            owner_ctx["case_partner"] = {
                "owner_checklist": (ctx.get("case_partner") or {}).get("owner_checklist", [])
            }
            drafted = r2("owner", text, owner_ctx, self.decider_for(app_id))
            out["owner_draft"] = (
                "" if drafted["decider"].startswith("unavailable") else drafted["text"]
            )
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
