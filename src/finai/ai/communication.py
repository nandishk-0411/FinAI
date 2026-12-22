"""Communication Agent policy: who may speak to the owner automatically, and when a person decides.

Auto-published to the owner's case thread (informational or clearly supported remediation):
  - `status_update`: plain progress facts from stored state;
  - `replacement_request`: a precise request to replace ONE named document, only when the stored
    extraction/job record proves the file cannot be used (unreadable, damaged, locked, wrong type).
Saved as DRAFTS for an officer to edit and send (ambiguous, adverse or consequential):
  - `clarification_request`, `adverse_notice`, `decision_notice`, and any replacement request whose
    reason is not in the closed owner-safe catalogue.
Messages come from approved templates filled from validated facts. A model may rephrase the text
inside a template, but its wording is accepted only if it still passes every gate and keeps the
document label; otherwise the template text is used. Every message passes the existing gates
(client-safe wording, no approval promise, no personal identifiers). Each is recorded in
`communication_log` with its disposition, the creating agent and how the text was produced.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from finai.agent1.shield import leaks
from finai.agent3.gate import client_safe
from finai.agents.reply_assistant import PROMISE
from finai.ai.modelcall import ask
from finai.applications import _opaque_id
from finai.ids import opaque_id

CREATOR = "agent:communication"
DOC_LABELS = {
    "pan_card": "PAN card",
    "gst_certificate": "GST registration certificate",
    "bank_statement": "bank statement",
    "tax_invoice": "tax invoice",
    "shop_act_licence": "Shops and Establishment licence",
    "partnership_deed": "partnership deed",
    "balance_sheet": "balance sheet",
    "profit_and_loss": "profit and loss statement",
    "incorporation_certificate": "certificate of incorporation",
}
# Closed catalogue of owner-safe reasons. Anything else is never auto-sent.
REASONS = {
    "unreadable": "the file is too faint or blurry for us to read",
    "partial": "part of the file was hard to read",
    "password_protected": "the file is password protected",
    "corrupt": "the file looks damaged",
    "unsupported": "this file type is not supported",
    "rejected": "the file could not be accepted",
}


@dataclass(frozen=True)
class Policy:
    auto_publish: bool
    template: str


KINDS: dict[str, Policy] = {
    "status_update": Policy(True, "status_update"),
    "replacement_request": Policy(True, "replacement_request"),
    "officer_replacement_request": Policy(True, "officer_replacement_request"),
    "clarification_request": Policy(False, "clarification_request"),
    "adverse_notice": Policy(False, "adverse_notice"),
    "decision_notice": Policy(False, "decision_notice"),
}
STATUS_TEXT = {
    "received": "We received your documents and they are queued to be read.",
    "read_complete": "We finished reading your documents. A KYC officer will take it from here.",
    "assigned": "A KYC officer has been assigned to your application.",
    "replacement_received": "We received your replacement for the {label}. Only the checks that "
    "depend on it are being run again.",
}
TEMPLATES = {
    "replacement_request": "Please upload a clearer or corrected copy of your {label}: {reason}. "
    "You can replace just this one document; your other documents stay as they are.",
    "officer_replacement_request": "Your KYC officer asks you to upload a clearer or corrected copy "
    "of your {label} ({filename}): {reason}. You can replace just this one document; your other "
    "documents stay as they are.",
    "clarification_request": "A KYC officer may need a short clarification about your {label}.",
    "adverse_notice": "A KYC officer needs to discuss your application with you.",
    "decision_notice": "Your KYC officer has an update on your application.",
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def gates(body: str) -> str | None:
    """None when the wording is safe for an owner; otherwise a short reason code."""
    if not body or len(body) > 800:
        return "length"
    if not client_safe(body):
        return "client_safety"
    if PROMISE.search(body):
        return "promise"
    if leaks(body, strict=False):
        return "pii"
    return None


def notify(db, user_id: str | None, app_id: str | None, kind: str, body: str) -> None:
    if not user_id:
        return
    db.run(
        "INSERT INTO notifications(id,user_id,application_id,kind,body,created_at) VALUES(?,?,?,?,?,?)",
        (_opaque_id("ntf"), user_id, app_id, kind, body[:300], _now()),
    )


class CommunicationAgent:
    def __init__(self, svc, decider=None):
        self.svc, self.decider = svc, decider

    # ---- public entry points ---------------------------------------------------------------
    def status_update(self, app_id: str, event: str, *, doc_id: str | None = None) -> dict:
        label = self._label(app_id, doc_id) if doc_id else ""
        if event == "replacement_received":  # not read yet: name the file it takes the place of
            old = self.svc.doc_row(doc_id).get("replaces_document_id")
            label = self._label(app_id, old) if self._type(old) in DOC_LABELS else label
        text = STATUS_TEXT[event].format(label=label)
        return self._deliver(app_id, "status_update", text, f"status:{event}:{doc_id or ''}", event)

    def replacement_request(self, app_id: str, doc_id: str, reason_code: str) -> dict:
        """A request about exactly one document. Auto-published only for a catalogue reason that
        the stored record supports; the caller derives `reason_code` from the extraction/job row."""
        sha = self.svc.doc_row(doc_id)["sha256"]
        key = f"replacement:{doc_id}:{sha[:12]}"
        label = self._label(app_id, doc_id)
        supported = reason_code in REASONS
        text = TEMPLATES["replacement_request"].format(
            label=label, reason=REASONS.get(reason_code, "we could not use it")
        )
        return self._deliver(
            app_id,
            "replacement_request",
            text,
            key,
            "replacement_request",
            force_draft=not supported,
            must_keep=label,
        )

    def officer_replacement_request(
        self, app_id: str, doc_id: str, reason: str, subject_key: str
    ) -> dict:
        """The assigned officer's own wording about exactly one document. Published straight away
        because the officer wrote it and it passes every owner-safety gate; wording that fails a gate
        raises ValueError(code) BEFORE anything is stored (it is never silently rewritten)."""
        label = self._label(app_id, doc_id)
        filename = self.svc.doc_row(doc_id)["original_filename"]
        text = TEMPLATES["officer_replacement_request"].format(
            label=label, filename=filename, reason=reason.rstrip(".")
        )
        problem = gates(text)
        if problem and (problem := gates(text.replace(f" ({filename})", ""))) is None:
            text = text.replace(f" ({filename})", "")  # an odd filename is dropped, never sent
        if problem:
            raise ValueError(problem)
        return self._deliver(
            app_id,
            "officer_replacement_request",
            text,
            subject_key,
            "officer_replacement_request",
            rephrase=False,
        )

    def draft(self, app_id: str, kind: str, subject: str, *, doc_id: str | None = None) -> dict:
        """Ambiguous / adverse / consequential: always a draft for the officer."""
        assert not KINDS[kind].auto_publish
        label = self._label(app_id, doc_id) if doc_id else "documents"
        text = TEMPLATES[kind].format(label=label)
        return self._deliver(app_id, kind, text, f"{kind}:{subject}", kind, force_draft=True)

    # ---- internals ---------------------------------------------------------------------------
    def _type(self, doc_id: str | None) -> str:
        """The type its latest reading found; a superseded file keeps the type it had."""
        rows = self.svc.db.run(
            "SELECT doc_type FROM document_extractions WHERE document_id=? "
            "ORDER BY created_at DESC LIMIT 1",
            (doc_id,),
        )
        return rows[0]["doc_type"] if rows else "unknown"

    def _label(self, app_id: str, doc_id: str | None) -> str:
        t = self._type(doc_id)
        if t in DOC_LABELS:
            return DOC_LABELS[t]
        order = [d["id"] for d in self.svc.documents(app_id)]
        n = order.index(doc_id) + 1 if doc_id in order else 0
        return f"document number {n}" if n else "document"

    def _phrase(self, template_text: str, kind: str, must_keep: str | None) -> tuple[str, str]:
        """Let a model rephrase inside the template; keep the template unless the result is safe."""
        ans = ask(
            self.decider,
            "communication_phrase",
            {"kind": kind, "template_id": kind, "body": template_text},
            allow_external=self.svc.cfg.ai_external,
        )
        if ans.mode == "model" and ans.data and isinstance(ans.data.get("body"), str):
            body = ans.data["body"].strip()
            if (
                gates(body) is None
                and (not must_keep or must_keep in body)
                and len(body) <= 2 * len(template_text) + 40
            ):
                return body, "model"
        mode = "sample" if ans.mode == "sample" else "deterministic"
        return template_text, mode

    def _deliver(
        self,
        app_id: str,
        kind: str,
        text: str,
        subject_key: str,
        template_id: str,
        *,
        force_draft: bool = False,
        must_keep: str | None = None,
        rephrase: bool = True,
    ) -> dict:
        db = self.svc.db
        claim = db.run(
            "INSERT INTO communication_log(id,application_id,kind,disposition,created_by,generation_mode,"
            "template_id,subject_key,created_at) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(application_id,subject_key) DO NOTHING RETURNING id",
            (
                opaque_id("com"),
                app_id,
                kind,
                "pending",
                CREATOR,
                "deterministic",
                template_id,
                subject_key,
                _now(),
            ),
        )
        if not claim:  # the same subject was already communicated: never duplicate
            old = db.run(
                "SELECT id, disposition FROM communication_log WHERE application_id=? AND subject_key=?",
                (app_id, subject_key),
            )[0]
            return {"duplicate": True, "disposition": old["disposition"], "log_id": old["id"]}
        log_id = claim[0]["id"]
        body, gen_mode = (
            self._phrase(text, kind, must_keep) if rephrase else (text, "deterministic")
        )
        problem = gates(body)
        if problem and body != text:  # model text failed: fall back to the approved template
            body, gen_mode, problem = text, "deterministic", gates(text)
        publish = KINDS[kind].auto_publish and not force_draft and problem is None
        msg = self.svc._msg(app_id, "owner", "assistant", None, body, draft=not publish)
        gate_result = "passed" if problem is None else f"failed:{problem}"
        db.run(
            "UPDATE communication_log SET message_id=?, disposition=?, generation_mode=?, gate_result=? WHERE id=?",
            (msg["id"], "published" if publish else "draft", gen_mode, gate_result, log_id),
        )
        if publish:
            owner = self.svc.row(app_id)["owner_user_id"]
            notify(db, owner, app_id, kind, body)
        return {
            "duplicate": False,
            "disposition": "published" if publish else "draft",
            "message_id": msg["id"],
            "kind": kind,
            "generation_mode": gen_mode,
            "gate_result": gate_result,
            "log_id": log_id,
        }
