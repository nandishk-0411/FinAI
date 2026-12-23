"""The AI processing worker. Claims durable jobs and runs the pipeline with checkpoints.

Run it as a separate process (see worker/Dockerfile and `python -m finai.ai.worker`); the Vercel
API only enqueues. Each job independently re-checks ownership, document version and checksum, so a
stale, replaced or foreign job is cancelled rather than processed. Stage names:
queued -> reading -> privacy_check -> smart_checking -> investigation -> case_preparation ->
officer_review. Owner-facing document stages keep the existing vocabulary.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from finai.agent1.reader import CANNOT_READ
from finai.agent1.shield import ShieldError, mask
from finai.ai import PIPELINE_VERSION, explanations, masked_view, qr, visits
from finai.ai import corrections as fixes
from finai.ai.briefing import build_briefing
from finai.ai.checks import REQUIRED_FIELDS, CheckResult, overall
from finai.ai.docread import Limits, ReadDocument, read_document, table_rows
from finai.ai.extract import PRINTED_LABELS, entity_type_from, extract_fields
from finai.ai.fields import ExtractedField, ReadStatus
from finai.ai.investigator import Outcome, investigate, resolve_aliases
from finai.ai.jobs import STAGES, JobQueue, requeue_application
from finai.ai.llm import Transport
from finai.ai.ocr import OcrEngine, OcrUnavailable, make_engine
from finai.ai.privacy import PrivacyBlocked, PrivacyGate
from finai.applications import AppError
from finai.ids import opaque_id
from finai.storage import StorageError

TERMINAL_BAD = {
    ReadStatus.PASSWORD_PROTECTED: (
        "password_protected",
        "This PDF is password protected. Please upload an unlocked copy.",
    ),
    ReadStatus.CORRUPT: ("corrupt", "This file appears damaged. Please upload a fresh copy."),
    ReadStatus.REJECTED: (
        "rejected",
        "This file could not be accepted. Please upload a standard PDF or image.",
    ),
    ReadStatus.UNSUPPORTED: ("unsupported", "This file type is not supported."),
}

log = logging.getLogger("finai.worker")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _mask_stored_text(read: ReadDocument) -> None:
    """Same policy as the Reader (ADR-0012): phone, email, Aadhaar and labelled names are masked
    before storage; business PAN/GSTIN stay because the checks need them."""
    for ln in read.lines:
        ln.text = mask(ln.text, strict=False).text
    read.table_rows = table_rows(read)
    if read.parser == "docling":  # tables, headings, key values and regions hold text too
        from finai.ai.docling_reader import mask_structures

        mask_structures(read, lambda t: mask(t, strict=False).text)


TRANSIENT_MODEL_ERRORS = ("timeout", "http_error", "rate_limited", "invalid_output")
AI_RESUME_SECONDS = 600
STUCK_SECONDS = 900


class PipelineWorker:
    def __init__(
        self,
        svc,
        queue: JobQueue,
        *,
        engine: OcrEngine | None = None,
        transport: Transport | None = None,
        sample_mode: bool = False,
        worker_id: str | None = None,
        registry=None,
        limits: Limits | None = None,
    ):
        self.svc, self.q = svc, queue
        self.engine, self.transport, self.sample_mode, self.registry = (
            engine,
            transport,
            sample_mode,
            registry,
        )
        self.worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        cfg = svc.cfg
        self.langs = [x.strip() for x in cfg.ocr_langs.split(",") if x.strip()] or ["en"]
        self.limits = limits or Limits(max_pages=cfg.max_pages, max_bytes=cfg.signed_upload_max)
        self.done = 0
        self.progress = time.monotonic()
        self._renewed: set[str] = set()  # masked copies this run already tried to renew
        self._caps: str | None = None
        self._engine_injected = engine is not None  # tests/demos pin the engine: stay on legacy

    # ---- policy --------------------------------------------------------------------------
    def policy(self) -> tuple[bool, str]:
        c = self.svc.cfg
        if not c.ai_pipeline:
            return False, "pipeline_disabled"
        if not (c.demo_mode or c.real_kyc_allowed):
            return False, "real_kyc_not_allowed"
        return True, ""

    def _engine(self) -> OcrEngine | None:
        if self.engine is None:
            try:
                self.engine = make_engine(self.svc.cfg.ocr_engine, self.langs)
            except OcrUnavailable:
                return None
        return self.engine

    def _alive(self) -> None:
        """For the container's health check: a loop that hangs stops touching this file."""
        self.progress = time.monotonic()
        if path := os.environ.get("FINAI_ALIVE_FILE"):
            Path(path).touch()

    def pulse(self) -> bool:
        """Called from a side thread, so a long paper does not make the reader look stopped. A reader
        that makes no progress at all still goes silent."""
        if time.monotonic() - self.progress > STUCK_SECONDS:
            return False
        self.svc.db.run(
            "UPDATE worker_heartbeats SET last_seen=? WHERE worker_id=?", (_now(), self.worker_id)
        )
        return True

    def stopping(self) -> int:
        """Called when the machine is updated or switched off. A reader that is stuck keeps its
        attempt counted, or a paper that hangs it would come back for ever."""
        if time.monotonic() - self.progress > STUCK_SECONDS:
            return 0
        return self.q.hand_back(self.worker_id)

    def heartbeat(self) -> None:
        self._alive()
        eng = self.engine.name if self.engine else "none"
        if self._caps is None:  # startup capability check, cached; never blocks the heartbeat
            try:
                from finai.ai.capabilities import summary

                self._caps = summary()
            except Exception:  # noqa: BLE001
                self._caps = ""
        if self._caps:
            eng = self._caps
        mode = (
            "sample"
            if self.sample_mode
            else (self.transport.mode if self.transport else "rule_based")
        )
        if not self.sample_mode and self.transport and self.transport.external:
            if not self.svc.cfg.ai_external:
                mode = "external_off"
        self.svc.db.run(
            "INSERT INTO worker_heartbeats(worker_id,last_seen,ocr_engine,ai_mode,jobs_done) VALUES(?,?,?,?,?) "
            "ON CONFLICT(worker_id) DO UPDATE SET last_seen=excluded.last_seen, ocr_engine=excluded.ocr_engine, "
            "ai_mode=excluded.ai_mode, jobs_done=excluded.jobs_done",
            (self.worker_id, _now(), eng, mode, self.done),
        )

    # ---- main loop -----------------------------------------------------------------------
    def run_once(self) -> str:
        ok, why = self.policy()
        if not ok:
            return why
        self.heartbeat()
        job = self.q.claim(self.worker_id)
        if job is None:
            if self._resume_ai():
                return "resumed"
            if self._supervise():
                return "supervised"
            return "renewed" if self._renew_masked_copy() else "idle"
        try:
            res = self._process(job)
        except Exception:  # noqa: BLE001 - never let one job kill the worker; record a sanitised failure
            res = (
                self.q.fail(
                    job["id"],
                    self.worker_id,
                    "internal_error",
                    "Processing hit an unexpected error.",
                )
                or "lease_lost"
            )
            if res == "needs_human":
                self._doc_stage(job, "needs_attention", "A reviewer will look at this file.")
        self.done += 1
        ag = getattr(self.svc, "agentic", None)
        if ag is not None:
            try:  # carry this case on now: others may still have many files waiting to be read
                ag.wake(job["application_id"])
                ag.assignments.retry_pending()
                ag.tick(job["application_id"])
            except Exception:  # noqa: BLE001 - never let orchestration break the worker loop
                log.warning("supervisor could not continue %s", job["application_id"])
        return res

    def _resume_ai(self) -> bool:
        """A case whose AI review failed because the model was busy or down goes back into the
        queue by itself, one case at a time and no more often than `AI_RESUME_SECONDS`."""
        if self.transport is None:
            return False
        cut = (datetime.now(UTC) - timedelta(seconds=AI_RESUME_SECONDS)).isoformat()
        rows = self.svc.db.run(
            "SELECT r.application_id, r.outcome_json FROM ai_case_results r JOIN applications a "
            "ON a.id=r.application_id WHERE r.status IN ('model_unavailable','invalid_output') "
            "AND r.updated_at<? AND a.status<>'decided' ORDER BY r.updated_at LIMIT 20",
            (cut,),
        )
        for r in rows:
            if json.loads(r["outcome_json"] or "{}").get("error_code") in TRANSIENT_MODEL_ERRORS:
                self.svc.db.run(  # start the next wait now, whatever this attempt does
                    "UPDATE ai_case_results SET updated_at=? WHERE application_id=?",
                    (_now(), r["application_id"]),
                )
                if requeue_application(self.q, r["application_id"]):
                    return True
        return False

    def _other_reader(self, engine: OcrEngine | None, parser: str):
        """(engine, parser) that differ from the first pass: Docling falls back to the direct
        reader; the direct reader switches OCR engine. Keeps the first choice if nothing else can
        run here."""
        if parser in ("auto", "docling"):
            return engine, "legacy"
        other = "rapidocr" if getattr(engine, "name", "") == "tesseract" else "tesseract"
        try:
            return make_engine(other, self.langs), "legacy"
        except OcrUnavailable:
            return engine, parser

    def _current_documents(self, app_id: str) -> set[str]:
        rows = self.svc.db.run(
            "SELECT id FROM documents WHERE application_id=? AND superseded_at IS NULL", (app_id,)
        )
        return {r["id"] for r in rows}

    def _supervise(self) -> bool:
        ag = getattr(self.svc, "agentic", None)
        if ag is None:
            return False
        try:
            named = os.environ.get("FINAI_ADOPT_CASES", "").replace(",", " ").split()
            return bool(ag.tick_due()) or ag.adopt_earlier(named)
        except Exception:  # noqa: BLE001
            return False

    def drain(self, limit: int = 100) -> list[str]:
        out = []
        for _ in range(limit):
            r = self.run_once()
            if r in ("idle", "pipeline_disabled", "real_kyc_not_allowed"):
                break
            if r not in ("supervised", "renewed"):
                out.append(r)
        return out

    # ---- helpers -------------------------------------------------------------------------
    def _doc_stage(self, job: dict, stage: str, detail: str) -> None:
        try:
            self.svc._stage(job["application_id"], job["document_id"], stage, detail)
        except Exception:  # noqa: BLE001 - the document may have been deleted meanwhile
            pass

    def _cp(self, job: dict, stage: str, data: dict | None = None) -> bool:
        assert stage in STAGES
        self._alive()
        return self.q.checkpoint(job["id"], self.worker_id, stage, data)

    def _extractions(self, app_id: str) -> list[tuple[ReadDocument, list[ExtractedField]]]:
        rows = self.svc.db.run(
            "SELECT e.result_json FROM document_extractions e JOIN documents d ON d.id=e.document_id "
            "WHERE e.application_id=? AND e.superseded_at IS NULL AND e.pipeline_version=? ORDER BY e.created_at",
            (app_id, PIPELINE_VERSION),
        )
        out = []
        for r in rows:
            j = json.loads(r["result_json"])
            out.append(
                (
                    ReadDocument.model_validate(j["read"]),
                    [ExtractedField.model_validate(f) for f in j["fields"]],
                )
            )
        return out

    def _store_extraction(
        self, job: dict, read: ReadDocument, fields: list[ExtractedField]
    ) -> None:
        blob = json.dumps(
            {
                "read": json.loads(read.model_dump_json()),
                "fields": [json.loads(f.model_dump_json()) for f in fields],
            }
        )
        self.svc.db.run(
            "INSERT INTO document_extractions(id,application_id,document_id,document_version,document_sha256,"
            "pipeline_version,status,doc_type,result_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(document_id,document_version,pipeline_version) DO UPDATE SET status=excluded.status, "
            "doc_type=excluded.doc_type, result_json=excluded.result_json, document_sha256=excluded.document_sha256, "
            "superseded_at=NULL",
            (
                opaque_id("ext"),
                job["application_id"],
                job["document_id"],
                job["document_version"],
                job["document_sha256"],
                PIPELINE_VERSION,
                read.status.value,
                read.doc_type,
                blob,
                _now(),
            ),
        )

    def _first_reading(self, job: dict) -> tuple[ReadDocument, list[ExtractedField]] | None:
        rows = self.svc.db.run(
            "SELECT result_json FROM document_extractions WHERE document_id=? AND document_version=? "
            "AND pipeline_version=? AND document_sha256=?",
            (job["document_id"], job["document_version"], PIPELINE_VERSION, job["document_sha256"]),
        )
        if not rows:
            return None
        j = json.loads(rows[0]["result_json"])
        return (
            ReadDocument.model_validate(j["read"]),
            [ExtractedField.model_validate(f) for f in j["fields"]],
        )

    # ---- one job -------------------------------------------------------------------------
    def _process(self, job: dict) -> str:
        wid, app_id, doc_id = self.worker_id, job["application_id"], job["document_id"]
        svc = self.svc
        # independent authorisation: never trust the job row alone
        try:
            app, d = svc.row(app_id), svc.doc_row(doc_id)
        except AppError:
            self.q.cancel(job["id"], wid, "stale_version", "The file or case no longer exists.")
            return "failed"
        if d["application_id"] != app_id or d["owner_user_id"] != app["owner_user_id"]:
            self.q.cancel(job["id"], wid, "unauthorized", "Document does not belong to this case.")
            return "failed"
        if d.get("superseded_at"):
            self.q.cancel(job["id"], wid, "stale_version", "This file was replaced by a newer one.")
            return "failed"
        if d["sha256"] != job["document_sha256"]:
            self.q.cancel(job["id"], wid, "stale_version", "A newer version replaced this file.")
            return "failed"
        if app["status"] == "decided":
            self.q.cancel(job["id"], wid, "decided", "The case was already decided.")
            return "failed"

        # 1. reading (reuse a durable extraction if a crashed attempt already wrote it)
        alternative = bool(json.loads(job.get("checkpoint_json") or "{}").get("alt_extraction"))
        if not self._cp(
            job, "reading", {"attempt": job["attempts"], "alt_extraction": alternative}
        ):
            return "lease_lost"
        self._doc_stage(job, "reading", "Reading this file.")
        saved = svc.db.run(
            "SELECT result_json FROM document_extractions WHERE document_id=? AND document_version=? AND pipeline_version=? "
            "AND document_sha256=? AND superseded_at IS NULL",
            (doc_id, job["document_version"], PIPELINE_VERSION, job["document_sha256"]),
        )
        if saved:
            j = json.loads(saved[0]["result_json"])
            read = ReadDocument.model_validate(j["read"])
            fields = [ExtractedField.model_validate(f) for f in j["fields"]]
        else:
            try:
                data = svc.file_bytes(d)
            except StorageError:
                return self._fail(job, "storage", "The stored file could not be opened.", True)
            import hashlib

            if hashlib.sha256(data).hexdigest() != job["document_sha256"]:
                self.q.cancel(
                    job["id"],
                    wid,
                    "stale_version",
                    "Stored file no longer matches the recorded checksum.",
                )
                return "failed"
            engine, parser = self._engine(), os.environ.get("FINAI_PARSER", "auto")
            if self._engine_injected:
                parser = "legacy"
            elif alternative:  # the supervisor asked for a second opinion: use the other reader
                engine, parser = self._other_reader(engine, parser)
            read = read_document(
                d["original_filename"],
                data,
                document_id=doc_id,
                version=job["document_version"],
                engine=engine,
                limits=self.limits,
                langs=self.langs,
                parser=parser,
            )
            try:
                _mask_stored_text(read)  # identifiers are masked before anything is persisted
            except ShieldError:
                self._doc_stage(job, "needs_attention", "A reviewer will look at this file.")
                return self._fail(
                    job,
                    "privacy_blocked",
                    "Masking was uncertain, so a person will review this file.",
                    False,
                )
            fields = (
                extract_fields(read)
                if read.status in (ReadStatus.OK, ReadStatus.NEEDS_REVIEW)
                else []
            )
            if read.status == ReadStatus.OCR_UNAVAILABLE:
                return self._fail(
                    job,
                    "ocr_unavailable",
                    "Scanned-file reading is not available on this worker.",
                    True,
                )
            if read.status in (ReadStatus.OK, ReadStatus.NEEDS_REVIEW):
                self._alive()
                read.qr_codes = qr.inspect(
                    d["original_filename"], data, fields, restricted=read.restricted
                )
            if alternative and (first := self._first_reading(job)):
                # a second opinion replaces the first only when it is better: a worse one would
                # wipe out good values and true warnings
                if reading_score(*first) >= reading_score(read, fields):
                    read, fields = first
            self._store_extraction(job, read, fields)
            self._prepare_masked_copy(app_id, d, fields)
        bad = TERMINAL_BAD.get(read.status)
        if bad:
            self._doc_stage(job, "read_failed", bad[1])

        # case-level stages run once every current document has an extraction. An unreadable file
        # counts: if it is the last one read, the rest of the case must still be checked.
        if not self.q.heartbeat(job["id"], wid):
            return "lease_lost"
        # No transaction around the case stages: they call a model, which can take minutes, and a
        # write lock held that long stops the website saving anything. Results are upserts, and
        # `_save_case` refuses to store conclusions about files that changed in the meantime.
        current = self._current_documents(app_id)
        extracted = self._extractions(app_id)
        ready = current <= {x.document_id for x, _ in extracted}
        if ready:
            # an unreadable file's job must end as unreadable: it is never retried for the
            # sake of the AI step, which resumes on its own later
            result = self._case_stages(job, app, extracted, may_retry=not bad)
            if result:
                return result
        for other, other_fields in extracted if ready else []:  # case finished: settle every file
            if other.document_id != doc_id and other.status not in TERMINAL_BAD:
                self._finish_doc(
                    {**job, "document_id": other.document_id}, other, None, other_fields
                )
        if bad:
            return self._fail(job, bad[0], bad[1], False)
        self._finish_doc(job, read, d, dict((r.document_id, f) for r, f in extracted).get(doc_id))
        self.q.succeed(job["id"], wid)
        return "succeeded"

    def _prepare_masked_copy(self, app_id: str, doc: dict, fields) -> None:
        """A host without OCR (the web API on a serverless platform) cannot build masked copies,
        so the worker builds and stores them. Set FINAI_PREPARE_MASKED=1 there."""
        if os.environ.get("FINAI_PREPARE_MASKED") != "1":
            return
        try:
            masked_view.cached_derivative(
                self.svc, app_id, doc, {"fields": [f.model_dump(mode="json") for f in fields]}
            )
        except Exception:  # noqa: BLE001 - no copy is shown; reading the case must not fail
            log.warning("masked copy could not be prepared for %s", doc["id"])

    def _renew_masked_copy(self) -> bool:
        """With nothing to read: copies made by older masking rules are never shown, so make the
        newest such file a new one. Each file is tried once per run."""
        if os.environ.get("FINAI_PREPARE_MASKED") != "1":
            return False
        rows = self.svc.db.run(
            "SELECT d.id, d.application_id, e.result_json FROM documents d "
            "JOIN document_extractions e ON e.document_id=d.id AND e.superseded_at IS NULL "
            "WHERE d.superseded_at IS NULL AND NOT EXISTS (SELECT 1 FROM derivative_cache c "
            "WHERE c.document_id=d.id AND c.generator=?) ORDER BY d.created_at DESC",
            (masked_view.GENERATOR,),
        )
        row = next((r for r in rows if r["id"] not in self._renewed), None)
        if row is None:
            return False
        self._renewed.add(row["id"])
        try:
            facts = json.loads(row["result_json"] or "{}")
            doc = self.svc.doc_row(row["id"])
            masked_view.cached_derivative(self.svc, row["application_id"], doc, facts)
        except Exception:  # noqa: BLE001 - no copy is shown; the reader must go on
            log.warning("masked copy could not be renewed for %s", row["id"])
        return True

    def _fail(self, job: dict, code: str, detail: str, retryable: bool) -> str:
        res = (
            self.q.fail(job["id"], self.worker_id, code, detail, retryable=retryable)
            or "lease_lost"
        )
        if res == "needs_human":
            svc_status = self.svc.row(job["application_id"])["status"]
            if svc_status != "decided":
                self.svc._touch(job["application_id"], "in_review")
            self.svc.audit.append(
                None,
                "system",
                "ai.pipeline.needs_human",
                job["application_id"],
                {"code": code, "document": job["document_id"]},
            )
        return res

    def _case_stages(
        self, job: dict, app: dict, extracted, *, may_retry: bool = True
    ) -> str | None:
        """Privacy -> checks -> investigation -> briefing. Returns a job result to stop early."""
        app_id = job["application_id"]
        svc = self.svc
        for d, _ in extracted:
            if d.status not in TERMINAL_BAD:  # an unreadable file keeps saying it is unreadable
                self.svc._stage(app_id, d.document_id, "checking", "Checking what was read.")
        allfields = [f for _, fs in extracted for f in fs]
        entity = entity_type_from(allfields) or app.get("entity_type")

        if not self._cp(job, "smart_checking"):
            return "lease_lost"
        corrections = fixes.load(svc.db, app_id)
        checks, _ = fixes.checks(
            [(d, fs) for d, fs in extracted],
            corrections,
            entity_type=entity,
            registry=self.registry,
        )
        missing = [
            t
            for t in __import__("finai.ai.checks", fromlist=["REQUIRED_DOCS"]).REQUIRED_DOCS.get(
                entity or "", ()
            )
            if t not in {d.doc_type for d, _ in extracted}
        ]

        if not self._cp(job, "privacy_check"):
            return "lease_lost"
        gate = PrivacyGate(case_alias="CASE_1", use_presidio=svc.cfg.presidio)
        outcome: Outcome | None = None
        blocked = False
        try:
            evid_fields = [f for f in allfields if not f.suspected_injection]
            evidence, aliases = gate.sanitize_fields(evid_fields)
        except PrivacyBlocked as e:
            blocked, evidence, aliases = True, None, {}
            outcome = Outcome(
                status="privacy_blocked",
                mode="unavailable",
                error_code=",".join(e.categories)[:80],
                needs_manual_review=True,
            )

        if not self._cp(job, "investigation"):
            return "lease_lost"
        if not blocked:
            outcome = investigate(
                gate,
                evidence,
                aliases,
                checks,
                missing,
                self.transport,
                allow_external=svc.cfg.ai_external,
                sample=self.sample_mode,
            )
            blocked = outcome.status == "privacy_blocked"
        if (
            may_retry
            and outcome.status in ("model_unavailable", "invalid_output")
            and outcome.error_code in TRANSIENT_MODEL_ERRORS
        ):
            self._save_case(app_id, checks, outcome, None, blocked, extracted)
            return self._fail(
                job,
                f"model_{outcome.error_code}",
                "The AI step could not finish; it will be retried.",
                True,
            )

        if not self._cp(job, "case_preparation"):
            return "lease_lost"
        docs_meta = [
            {"document_id": d.document_id, "doc_type": d.doc_type, "status": d.status.value}
            for d, _ in extracted
        ]
        memory = []
        try:
            memory = svc.memory.search(app["business_key"], "findings visit explanation", 3)
        except Exception:  # noqa: BLE001
            pass
        briefing = build_briefing(
            application=app,
            documents=docs_meta,
            checks=checks,
            outcome=outcome,
            entity_type=entity,
            corrections=corrections,
            memory=memory,
        )
        if outcome.report is not None:
            briefing["investigator"] = resolve_aliases(outcome.report, aliases)
        self._save_case(app_id, checks, outcome, briefing, blocked, extracted)
        svc.audit.append(
            None,
            "system",
            "ai.pipeline.case_ready",
            app_id,
            {
                "overall": overall(checks),
                "status": outcome.status,
                "mode": outcome.mode,
                "provider": outcome.provider,
            },
        )
        if self.q.heartbeat(job["id"], self.worker_id):
            try:  # helpful for the officer, never a reason to fail the case
                explanations.prepare(svc, app_id)
            except Exception:  # noqa: BLE001
                log.warning("explanations could not be prepared for %s", app_id)
        if blocked:
            return self._fail(
                job,
                "privacy_blocked",
                "Sanitising for the AI step was uncertain, so a person will review this case.",
                False,
            )
        if self.q.heartbeat(job["id"], self.worker_id):
            try:  # questions for the officer: helpful, never a reason to fail the case
                visits.prepare_partner(svc, app_id)
            except Exception:  # noqa: BLE001
                log.warning("case partner could not run for %s", app_id)
        return None

    def _save_case(
        self,
        app_id: str,
        checks: list[CheckResult],
        outcome: Outcome,
        briefing: dict | None,
        blocked: bool,
        extracted,
    ) -> None:
        if self._current_documents(app_id) != {d.document_id for d, _ in extracted}:
            return  # a file was added or replaced while this ran; its own job recomputes
        o = json.loads(outcome.model_dump_json())
        self.svc.db.run(
            "INSERT INTO ai_case_results(application_id,checks_json,outcome_json,briefing_json,status,mode,provider,model,"
            "pipeline_version,privacy_blocked,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(application_id) DO UPDATE SET "
            "checks_json=excluded.checks_json, outcome_json=excluded.outcome_json, briefing_json=COALESCE(excluded.briefing_json, "
            "ai_case_results.briefing_json), status=excluded.status, mode=excluded.mode, provider=excluded.provider, "
            "model=excluded.model, pipeline_version=excluded.pipeline_version, privacy_blocked=excluded.privacy_blocked, "
            "updated_at=excluded.updated_at",
            (
                app_id,
                json.dumps([c.dump() for c in checks]),
                json.dumps(o),
                None if briefing is None else json.dumps(briefing),
                outcome.status,
                outcome.mode,
                outcome.provider,
                outcome.model,
                outcome.pipeline_version,
                blocked,
                _now(),
            ),
        )

    def _finish_doc(self, job: dict, read: ReadDocument, d: dict, fields=None) -> None:
        unread = any(f.observed == CANNOT_READ for f in fields or [])
        if read.status == ReadStatus.OK and not unread:
            self._doc_stage(job, "ready_for_officer", "Read and ready for the bank team.")
        else:
            self._doc_stage(
                job,
                "needs_attention",
                read.reasons[0]
                if read.reasons
                else "Part of this file was hard to read. A clearer copy may help.",
            )
        if self.svc.row(job["application_id"])["status"] != "decided":
            self.svc._touch(job["application_id"], "in_review")
            self.svc._stage(job["application_id"], None, "in_review", "Passed to a reviewer.")


# ---- glue used by the API ---------------------------------------------------------------
def enqueue_document(svc, queue: JobQueue, doc: dict) -> None:
    if not svc.cfg.ai_pipeline:
        return
    row = svc.doc_row(doc["id"])
    queue.enqueue(row["application_id"], row["id"], 1, row["sha256"])


def reset_case(svc, app_id: str) -> None:
    """Evidence changed: older AI conclusions no longer describe the file set."""
    svc.db.run("DELETE FROM ai_case_results WHERE application_id=?", (app_id,))
    svc.db.run(
        "UPDATE document_extractions SET superseded_at=? WHERE application_id=? AND superseded_at IS NULL "
        "AND document_id NOT IN (SELECT id FROM documents WHERE application_id=?)",
        (_now(), app_id, app_id),
    )


_USEFUL = {
    n for specs in REQUIRED_FIELDS.values() for spec in specs for n in spec.split("|")
} | set(PRINTED_LABELS)


def reading_score(read: ReadDocument, fields: list[ExtractedField]) -> tuple:
    """How much of a paper was understood. Only details the checks know count: a bad reading makes
    up many field names of its own."""
    found = {f.name: f for f in fields if f.name in _USEFUL and f.observed != CANNOT_READ}
    doubt = sum(f.reading_uncertainty for f in found.values()) / max(len(found), 1)
    return (
        read.status in (ReadStatus.OK, ReadStatus.NEEDS_REVIEW),
        read.doc_type != "unknown",
        len(found),
        sum(q.result in ("agrees", "differs", "instructions") for q in read.qr_codes),
        read.status == ReadStatus.OK,
        -round(doubt, 3),
    )


def memory_mb(status: str = "/proc/self/status") -> int:
    """What this process holds in memory and swap; 0 where the system does not say."""
    try:
        text = Path(status).read_text()
    except OSError:
        return 0
    kb = [ln.split()[1] for ln in text.splitlines() if ln.startswith(("VmRSS:", "VmSwap:"))]
    return sum(map(int, kb)) // 1024


def tidy_memory() -> None:
    """Give memory that is no longer used back to the machine; the C library keeps it otherwise."""
    import ctypes
    import gc

    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def worn_out(rounds: int, used_mb: int, limit_mb: int) -> bool:
    """Reading many papers makes the process grow until the machine kills it in the middle of one.
    Above the limit it ends between two papers instead and is started again. `rounds` stops a limit
    that is too low from restarting it for ever without any work done."""
    return 0 < limit_mb < used_mb and rounds >= 3


def main() -> None:  # pragma: no cover - process entry point
    import signal
    import threading

    # Blocked here, before any thread starts, so only `wait_for_stop` sees it: a signal handler would
    # wait until the page being read is finished, and Docker does not.
    if can_wait := hasattr(signal, "pthread_sigmask"):
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})

    from finai.ai.llm import transport_from_env
    from finai.api.app import default_app

    svc = default_app().state.svc
    w = PipelineWorker(svc, JobQueue(svc.db), transport=transport_from_env())
    print(
        f"worker {w.worker_id} policy={w.policy()} ocr={w._engine() and w._engine().name}",
        flush=True,
    )

    def pulses() -> None:
        while True:
            time.sleep(30)
            try:
                w.pulse()
            except Exception:  # noqa: BLE001 - the main loop reports database trouble
                log.warning("the reader could not report in")

    def wait_for_stop() -> None:
        signal.sigwait({signal.SIGTERM})
        try:
            print(f"stopping; papers handed back: {w.stopping()}", flush=True)
        finally:
            os._exit(0)

    threading.Thread(target=pulses, daemon=True).start()
    if can_wait:
        threading.Thread(target=wait_for_stop, daemon=True).start()
    limit, papers = int(os.environ.get("FINAI_RECYCLE_MB", "0")), 0
    while True:
        did = w.run_once()
        if did in ("idle", "pipeline_disabled", "real_kyc_not_allowed"):
            time.sleep(3)
        elif did not in ("supervised", "resumed"):  # a paper was read or a masked copy made
            papers += 1
            tidy_memory()
            used = memory_mb()
            print(f"memory after {papers}: {used} MB", flush=True)
            if worn_out(papers, used, limit):
                print("starting afresh to free memory; no paper is being read", flush=True)
                os._exit(0)


if __name__ == "__main__":
    main()
