"""AI Supervisor: an orchestrator over the Document Intelligence worker, Investigator, Case
Partner hand-off, Assignment and Communication agents.

Loop (one iteration = one validated, persisted action):
    inspect stored state -> ask the model for the next action (typed schema) -> VALIDATE in code
    (tool allow-list, workflow transition table for the current phase, target and evidence ids exist
    in this case, actor authorisation, budgets) -> execute through a narrow tool wrapper ->
    evaluate the structured result -> persist action row + run checkpoint -> repeat or stop.

The model only recommends. If it is missing, down, returns invalid JSON, an unknown tool, a
transition the state machine does not allow, or cites evidence ids that do not exist, the
deterministic policy planner picks the action and the action's `mode` says so. Document text never
reaches the model (only ids, counts and statuses), and tool arguments are built solely from ids
validated against this application's stored records, so text inside a document cannot select tools.

Bounds: max iterations per run, per-step timeout, per-action attempts and a per-run retry budget.
Idempotency: the key is a hash of (application, action, target, state fingerprint); an action that
already succeeded for the same state is never executed again. Crash recovery: runs hold a renewable
lease; an expired lease lets another process resume from the last persisted checkpoint.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from finai.ai import PIPELINE_VERSION
from finai.ai.assignment import AssignmentService
from finai.ai.case_status import escalation
from finai.ai.checks import REQUIRED_DOCS
from finai.ai.communication import REASONS, CommunicationAgent, notify
from finai.ai.docread import only_type_unknown
from finai.ai.jobs import held_cases
from finai.ai.modelcall import ask
from finai.ai.wording import label, listed
from finai.applications import AppError
from finai.gates import pii_guard
from finai.ids import opaque_id

log = logging.getLogger(__name__)

ACTIONS = (
    "read_documents",
    "request_alternative_extraction",
    "run_investigation",
    "prepare_case_report",
    "assign_officer",
    "request_document_replacement",
    "route_to_officer_review",
    "wait_for_worker",
    "complete",
)
DOC_TARGETED = ("request_alternative_extraction", "request_document_replacement")

# The workflow state machine: which actions are legal in which phase.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "awaiting_documents": ("wait_for_worker",),
    "needs_reading": ("read_documents",),
    "reading": ("wait_for_worker", "read_documents"),
    "needs_replacement": (
        "request_alternative_extraction",
        "request_document_replacement",
        "route_to_officer_review",
    ),
    "waiting_for_owner": ("wait_for_worker", "route_to_officer_review"),
    "ready_for_investigation": ("run_investigation",),
    "needs_human": ("route_to_officer_review",),
    "ready_for_report": ("prepare_case_report",),
    "ready_for_assignment": ("assign_officer",),
    "pending_assignment": ("wait_for_worker", "assign_officer"),
    "ready_for_review": ("route_to_officer_review",),
    "in_officer_review": ("complete", "wait_for_worker"),
    "completed": ("complete",),
}
ROLE_ACTIONS = {
    "owner": frozenset({"read_documents", "wait_for_worker"}),
    "officer": frozenset(set(ACTIONS) - {"assign_officer"}),
    "manager": frozenset(ACTIONS),
}
BAD_READ = ("password_protected", "corrupt", "unsupported", "rejected")
KNOWN_TYPES = {
    "gst_certificate", "pan_card", "tax_invoice", "bank_statement", "shop_act_licence",
    "partnership_deed", "balance_sheet", "profit_and_loss", "incorporation_certificate",
}  # fmt: skip
SYSTEM_PROMPT_VERSION = "sup-2"
# words that speak about the whole set of papers. Broad on purpose: a false alarm only swaps the
# model's sentence for the rule's own.
WHOLE_SET = re.compile(
    r"\b(all|every|everything|each|both|full|fully|complete|completed|required|mandatory|necessary|"
    r"needed|missing|outstanding|nothing)\b",
    re.I,
)
OWNER_WORDS = {
    "read_documents": "Reading your documents",
    "request_alternative_extraction": "Reading a file again",
    "run_investigation": "Checking your documents",
    "prepare_case_report": "Preparing your case summary",
    "assign_officer": "Assigning a KYC officer",
    "request_document_replacement": "Asking for a clearer document",
    "route_to_officer_review": "Passing to a KYC officer",
    "wait_for_worker": "Waiting",
    "complete": "Complete",
}


class SupervisorError(Exception):
    pass


class ProposedAction(BaseModel):
    action: str = Field(max_length=60)
    target: str | None = Field(default=None, max_length=80)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    explanation: str = Field(default="", max_length=600)


@dataclass
class Planned:
    action: str
    target: str | None
    evidence_ids: list[str]
    explanation: str
    mode: Literal["model", "deterministic", "sample", "unavailable", "human_review_required"]
    fallback_reason: str | None = None


@dataclass
class ToolResult:
    outcome: Literal["progress", "waiting", "done", "blocked"]
    data: dict = field(default_factory=dict)
    checkpoint: dict = field(default_factory=dict)


def _now_dt() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.isoformat()


def _short(s: str, n: int) -> str:
    return (s or "").strip().replace("\n", " ")[:n]


class Supervisor:
    def __init__(
        self,
        svc,
        queue,
        *,
        decider=None,
        max_iterations: int = 12,
        retry_budget: int = 3,
        step_timeout: float = 30.0,
        lease_seconds: int = 120,
        poll_seconds: int = 10,
        clock=_now_dt,
        worker_id: str | None = None,
    ):
        self.svc, self.queue, self._decider = svc, queue, decider
        self.max_iterations, self.retry_budget = max_iterations, retry_budget
        self.step_timeout, self.lease, self.poll = step_timeout, lease_seconds, poll_seconds
        self.clock = clock
        self.worker_id = worker_id or opaque_id("sup")
        self._assign: AssignmentService | None = None

    # ---- collaborators -----------------------------------------------------------------------
    @property
    def db(self):
        return self.svc.db

    @property
    def decider(self):
        return self._decider if self._decider is not None else getattr(self.svc, "decider", None)

    @property
    def assignments(self) -> AssignmentService:
        if self._assign is None or self._assign.decider is not self.decider:
            self._assign = AssignmentService(self.svc, self.decider)
        return self._assign

    def comms(self) -> CommunicationAgent:
        return CommunicationAgent(self.svc, self.decider)

    # ---- run lifecycle -----------------------------------------------------------------------
    def on_upload(self, app_id: str, trigger: str = "upload") -> dict:
        """Called when a document is uploaded or replaced: create or restart the run (durable)."""
        now = _iso(self.clock())
        rid = opaque_id("run")
        self.db.run(
            "INSERT INTO supervisor_runs(id,application_id,status,trigger,iteration,max_iterations,retry_budget,"
            "retries_used,next_tick_at,started_at,updated_at) VALUES(?,?,?,?,0,?,?,0,?,?,?) "
            "ON CONFLICT(application_id) DO UPDATE SET status='queued', trigger=excluded.trigger, iteration=0, "
            "retries_used=0, next_tick_at=excluded.next_tick_at, completed_at=NULL, stop_reason=NULL, "
            "lease_owner=NULL, lease_expires_at=NULL, updated_at=excluded.updated_at "
            "WHERE supervisor_runs.lease_owner IS NULL OR supervisor_runs.lease_expires_at<excluded.updated_at",
            (rid, app_id, "queued", trigger, self.max_iterations, self.retry_budget, now, now, now),
        )
        return self.run_row(app_id)

    def wake(self, app_id: str) -> None:
        now = _iso(self.clock())
        self.db.run(
            "UPDATE supervisor_runs SET status='queued', iteration=0, retries_used=0, completed_at=NULL, "
            "stop_reason=NULL, next_tick_at=?, updated_at=? WHERE application_id=? "
            "AND status IN ('queued','waiting','completed','escalated','failed')",
            (now, now, app_id),
        )

    def run_row(self, app_id: str) -> dict | None:
        r = self.db.run("SELECT * FROM supervisor_runs WHERE application_id=?", (app_id,))
        return dict(r[0]) if r else None

    def _claim(self, app_id: str) -> dict | None:
        now = self.clock()
        rows = self.db.run(
            "UPDATE supervisor_runs SET lease_owner=?, lease_expires_at=?, status='running', updated_at=? "
            "WHERE application_id=? AND status IN ('queued','waiting','running') "
            "AND (lease_owner IS NULL OR lease_expires_at<?) RETURNING *",
            (
                self.worker_id,
                _iso(now + timedelta(seconds=self.lease)),
                _iso(now),
                app_id,
                _iso(now),
            ),
        )
        return dict(rows[0]) if rows else None

    def _renew(self, run_id: str) -> None:
        now = self.clock()
        self.db.run(
            "UPDATE supervisor_runs SET lease_expires_at=?, updated_at=? WHERE id=? AND lease_owner=?",
            (_iso(now + timedelta(seconds=self.lease)), _iso(now), run_id, self.worker_id),
        )

    def _release(self, run_id: str, status: str, reason: str | None = None, *, delay=None) -> None:
        now = self.clock()
        done = status in ("completed", "escalated", "failed")
        self.db.run(
            "UPDATE supervisor_runs SET status=?, lease_owner=NULL, lease_expires_at=NULL, stop_reason=?, "
            "next_tick_at=?, completed_at=?, updated_at=? WHERE id=? AND lease_owner=?",
            (
                status,
                reason,
                _iso(now + timedelta(seconds=self.poll if delay is None else delay)),
                _iso(now) if done else None,
                _iso(now),
                run_id,
                self.worker_id,
            ),
        )

    def _checkpoint(self, run: dict, patch: dict, **cols) -> None:
        cp = json.loads(run.get("checkpoint_json") or "{}") | patch
        vals = {
            "iteration": cols.get("iteration", run["iteration"]),
            "retries_used": cols.get("retries_used", run["retries_used"]),
            "last_state_hash": cols.get("last_state_hash", run["last_state_hash"]),
        }
        self.db.run(
            "UPDATE supervisor_runs SET checkpoint_json=?, iteration=?, retries_used=?, last_state_hash=?, "
            "updated_at=? WHERE id=?",
            (
                json.dumps(cp),
                vals["iteration"],
                vals["retries_used"],
                vals["last_state_hash"],
                _iso(self.clock()),
                run["id"],
            ),
        )
        run.update(checkpoint_json=json.dumps(cp), **vals)

    # ---- state inspection --------------------------------------------------------------------
    def inspect(self, app_id: str, checkpoint: dict | None = None) -> dict:
        cp = checkpoint or {}
        svc, db = self.svc, self.db
        app = svc.row(app_id)
        docs = svc.documents(app_id)
        jobs: dict[str, dict] = {}
        for j in self.queue.for_application(app_id):
            jobs[j["document_id"]] = j  # ordered by created_at: the latest wins
        ext = {
            r["document_id"]: r
            for r in db.run(
                "SELECT document_id,status,doc_type,result_json,document_sha256 FROM document_extractions "
                "WHERE application_id=? AND superseded_at IS NULL AND pipeline_version=?",
                (app_id, PIPELINE_VERSION),
            )
        }
        acts = db.run(
            "SELECT action,target FROM agent_actions WHERE application_id=? AND status='succeeded'",
            (app_id,),
        )
        alt_done = {a["target"] for a in acts if a["action"] == "request_alternative_extraction"}
        requested = {
            r["subject_key"]
            for r in db.run(
                "SELECT subject_key FROM communication_log WHERE application_id=? AND kind='replacement_request'",
                (app_id,),
            )
        }
        out_docs, evidence = [], set()
        for d in docs:
            e, j = ext.get(d["id"]), jobs.get(d["id"])
            if e is not None and e["document_sha256"] != d["sha256"]:
                e = None
            ev, inj, untyped = [], False, False
            if e is not None:
                data = json.loads(e["result_json"])
                ev = [f["evidence"]["evidence_id"] for f in data["fields"]]
                inj = any(f.get("suspected_injection") for f in data["fields"])
                evidence.update(ev)
                untyped = only_type_unknown(
                    data.get("read", {}).get("reasons", []), [f["observed"] for f in data["fields"]]
                )
            out_docs.append(
                {
                    "id": d["id"],
                    "sha": d["sha256"],
                    "type": (e["doc_type"] if e and e["doc_type"] in KNOWN_TYPES else "unknown"),
                    "extraction": e["status"] if e else None,
                    "job": j["status"] if j else None,
                    "job_stage": j["stage"] if j else None,
                    "job_failure": j["failure_code"] if j else None,
                    "alt_tried": d["id"] in alt_done,
                    "replacement_requested": f"replacement:{d['id']}:{d['sha256'][:12]}"
                    in requested,
                    "evidence_ids": ev,
                    "injection_suspected": inj,
                    "type_unknown": untyped,
                }
            )
        r = db.run("SELECT * FROM ai_case_results WHERE application_id=?", (app_id,))
        ai = dict(r[0]) if r else None
        ca = db.run("SELECT * FROM case_assignments WHERE application_id=?", (app_id,))
        state = {
            "application_id": app_id,
            # a case a manager holds needs no automatic step either
            "decided": app["status"] == "decided" or escalation(db, app_id) is not None,
            "status": app["status"],
            "docs": out_docs,
            "evidence_ids": sorted(evidence),
            "jobs_in_flight": sum(1 for x in out_docs if x["job"] in ("queued", "running")),
            "ai": {
                "exists": ai is not None,
                "fresh": ai is not None and not str(ai["status"]).startswith("stale"),
                "status": ai["status"] if ai else None,
                "has_briefing": bool(ai and ai["briefing_json"]),
                "updated_at": ai["updated_at"] if ai else None,
                "privacy_blocked": bool(ai and ai["privacy_blocked"]),
                "flags": 0,
            },
            "assigned_officer_id": app["assigned_officer_id"],
            "assignment_state": ca[0]["state"] if ca else None,
        }
        if ai and ai["checks_json"]:
            state["ai"]["flags"] = sum(
                1
                for c in json.loads(ai["checks_json"])
                if c.get("status") in ("discrepancy_found", "unable_to_read")
            )
        stamp = state["ai"]["updated_at"]
        state["report_prepared"] = bool(stamp) and cp.get("report_for") == stamp
        state["routed"] = bool(stamp) and cp.get("routed_for") == stamp
        state["bad_docs"] = [x["id"] for x in out_docs if self._bad(x)]
        state["checklist"] = self._checklist(app, ai, out_docs)
        state["phase"] = self._phase(state)
        state["fingerprint"] = hashlib.sha256(
            json.dumps(
                [
                    state["phase"],
                    [
                        (
                            x["id"],
                            x["sha"],
                            x["extraction"],
                            x["job"],
                            x["alt_tried"],
                            x["replacement_requested"],
                        )
                        for x in out_docs
                    ],
                    state["ai"]["status"],
                    state["ai"]["updated_at"],
                    state["assigned_officer_id"],
                    state["assignment_state"],
                    state["report_prepared"],
                    state["routed"],
                    state["status"],
                ],
                default=str,
            ).encode()
        ).hexdigest()
        return state

    @staticmethod
    def _checklist(app: dict, ai: dict | None, docs: list[dict]) -> dict:
        """The papers this kind of business must send, against the files that were really read."""
        briefing = json.loads(ai["briefing_json"]) if ai and ai["briefing_json"] else {}
        entity = briefing.get("business", {}).get("entity_type")
        if entity not in REQUIRED_DOCS:
            entity = app.get("entity_type")
        if entity not in REQUIRED_DOCS:
            return {"status": "not_checked", "missing": []}
        have = {d["type"] for d in docs if d["extraction"] == "ok"}
        missing = [t for t in REQUIRED_DOCS[entity] if t not in have]
        return {"status": "incomplete" if missing else "complete", "missing": missing}

    @staticmethod
    def _grounded(expl: str, rule: str, s: dict) -> str:
        """A model may not say more about the papers than the checklist does."""
        c = s["checklist"]
        if c["status"] == "complete" or not WHOLE_SET.search(expl):
            return expl
        if c["missing"]:
            note = f"Required documents not yet read: {listed([label(t) for t in c['missing']])}."
        else:
            note = "The list of required documents has not been checked."
        return f"{rule} {note} (Written by rules from the document checklist.)"

    @staticmethod
    def _bad(x: dict) -> bool:
        if x["extraction"] is not None:
            return x["extraction"] != "ok" and not x.get("type_unknown")
        return x["job"] in ("needs_human", "failed")

    @staticmethod
    def _phase(s: dict) -> str:
        if s["decided"]:
            return "completed"
        docs = s["docs"]
        if not docs:
            return "awaiting_documents"
        if s["jobs_in_flight"]:
            return "reading"
        if any(x["extraction"] is None and x["job"] is None for x in docs):
            return "needs_reading"
        if any(Supervisor._bad(x) and not x["replacement_requested"] for x in docs):
            return "needs_replacement"
        if any(x["extraction"] is None for x in docs):
            return "waiting_for_owner"  # a file could not be read and the owner was asked to replace it
        blocked = s["ai"]["privacy_blocked"]  # no AI step, but a person must still get the case
        if not blocked and not s["ai"]["fresh"]:
            return "ready_for_investigation"
        if not blocked and (not s["ai"]["has_briefing"] or not s["report_prepared"]):
            return "ready_for_report"
        if not s["assigned_officer_id"]:
            if s["assignment_state"] == "pending_assignment":
                return "pending_assignment"
            return "ready_for_assignment"
        if not s["routed"]:
            return "needs_human" if blocked else "ready_for_review"
        return "in_officer_review"

    # ---- planning ----------------------------------------------------------------------------
    def policy_plan(self, s: dict) -> Planned:
        """The deterministic planner: always legal for the current phase."""
        ph = s["phase"]

        def P(action, expl, target=None, mode="deterministic"):
            return Planned(action, target, [], expl, mode)

        if ph == "awaiting_documents":
            return P("wait_for_worker", "No documents have been uploaded yet.")
        if ph == "reading":
            return P("wait_for_worker", "Document jobs are queued or running.")
        if ph == "needs_reading":
            return P("read_documents", "Some documents have no reading job yet.")
        if ph == "needs_replacement":
            x = next(d for d in s["docs"] if self._bad(d) and not d["replacement_requested"])
            terminal = x["extraction"] in BAD_READ or x["job_failure"] in BAD_READ
            if not x["alt_tried"] and not terminal:
                return P(
                    "request_alternative_extraction",
                    "The reading was incomplete; one bounded re-read is allowed first.",
                    x["id"],
                )
            return P(
                "request_document_replacement",
                "The stored reading shows this file cannot be used as uploaded.",
                x["id"],
            )
        if ph == "waiting_for_owner":
            return P("wait_for_worker", "Waiting for the owner to replace an unreadable file.")
        if ph == "ready_for_investigation":
            return P("run_investigation", "Case-level checks and investigation are not current.")
        if ph == "needs_human":
            return P(
                "route_to_officer_review",
                "A privacy block needs a person.",
                None,
                "human_review_required",
            )
        if ph == "ready_for_report":
            return P(
                "prepare_case_report", "Case results are current; the report needs refreshing."
            )
        if ph == "ready_for_assignment":
            return P("assign_officer", "No officer holds this case.")
        if ph == "pending_assignment":
            return P("wait_for_worker", "Waiting for an eligible officer to have capacity.")
        if ph == "ready_for_review":
            return P("route_to_officer_review", "Case results are ready for the assigned officer.")
        return P("complete", "The automatic steps are finished.")

    def model_facts(self, s: dict) -> dict:
        return {
            "application_id": s["application_id"],
            "phase": s["phase"],
            "allowed_actions": list(TRANSITIONS[s["phase"]]),
            "documents": [
                {
                    "id": d["id"],
                    "type": d["type"],
                    "extraction": d["extraction"],
                    "job": d["job"],
                    "reading_problem": self._bad(d),
                    "alt_tried": d["alt_tried"],
                    "replacement_requested": d["replacement_requested"],
                    "evidence_ids": d["evidence_ids"][:12],
                }
                for d in s["docs"]
            ],
            "required_documents": s["checklist"],
            "ai": {k: s["ai"][k] for k in ("fresh", "status", "has_briefing", "flags")},
            "assignment": {
                "officer_assigned": bool(s["assigned_officer_id"]),
                "state": s["assignment_state"],
            },
            "prompt_version": SYSTEM_PROMPT_VERSION,
        }

    def validate(self, p: ProposedAction, s: dict, actor=None) -> tuple[str | None, str | None]:
        """Returns (error_code, resolved_target). Everything the model said is checked here."""
        if p.action not in ACTIONS:
            return "unknown_tool", None
        if p.action not in TRANSITIONS[s["phase"]]:
            return "transition_not_allowed", None
        ids = set(s["evidence_ids"])
        if any(e not in ids for e in p.evidence_ids):
            return "fabricated_evidence", None
        target = p.target
        if p.action in DOC_TARGETED:
            ok = [
                d["id"]
                for d in s["docs"]
                if self._bad(d)
                and not d["replacement_requested"]
                and (p.action != "request_alternative_extraction" or not d["alt_tried"])
            ]
            if target is None and len(ok) == 1:
                target = ok[0]
            if target not in ok:
                return "invalid_target", None
        elif target not in (None, s["application_id"]):
            return "invalid_target", None
        else:
            target = None
        if actor is not None and p.action not in ROLE_ACTIONS.get(actor.role, frozenset()):
            return "not_authorised", None
        return None, target

    def plan(self, s: dict, run: dict, actor=None) -> Planned:
        pol = self.policy_plan(s)
        ans = ask(
            self.decider,
            "supervisor_next_action",
            self.model_facts(s),
            allow_external=self.svc.cfg.ai_external,
        )
        reason = None
        if ans.mode == "model":
            try:
                prop = ProposedAction.model_validate(ans.data)
            except ValidationError:
                reason = "invalid_output"
            else:
                err, target = self.validate(prop, s, actor)
                if err is None:
                    expl = _short(prop.explanation, 300)
                    if pii_guard({"e": expl}) != {"e": expl}:
                        expl = "Explanation withheld by the privacy gate."
                    expl = self._grounded(expl, pol.explanation, s)
                    human = prop.action == "route_to_officer_review" and s["phase"] == "needs_human"
                    mode = "human_review_required" if human else "model"
                    return Planned(prop.action, target, prop.evidence_ids, expl, mode)
                reason = err
                self._record_rejected(run, prop, err)
        elif ans.mode == "sample":
            mode = pol.mode if pol.mode == "human_review_required" else "sample"
            return Planned(pol.action, pol.target, [], pol.explanation, mode)
        else:
            reason = ans.error or "model_unavailable"
        return Planned(pol.action, pol.target, pol.evidence_ids, pol.explanation, pol.mode, reason)

    # ---- persistence of actions --------------------------------------------------------------
    def _seq(self, run_id: str) -> int:
        r = self.db.run(
            "SELECT COALESCE(MAX(seq),0)+1 AS n FROM agent_actions WHERE run_id=?", (run_id,)
        )
        return int(r[0]["n"])

    def _record_rejected(self, run: dict, p: ProposedAction, err: str) -> None:
        now = _iso(self.clock())
        self.db.run(
            "INSERT INTO agent_actions(id,run_id,application_id,seq,action,target,evidence_json,explanation,mode,"
            "fallback_reason,status,idempotency_key,attempts,max_attempts,timeout_seconds,error_code,created_at,"
            "completed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0,0,0,?,?,?)",
            (
                opaque_id("act"),
                run["id"],
                run["application_id"],
                self._seq(run["id"]),
                _short(p.action, 60),
                _short(p.target or "", 80) or None,
                json.dumps([_short(e, 80) for e in p.evidence_ids[:20]]),
                _short(p.explanation, 300),
                "model",
                err,
                "rejected",
                opaque_id("rej"),
                err,
                now,
                now,
            ),
        )

    @staticmethod
    def _key(app_id: str, action: str, target: str | None, fp: str) -> str:
        return hashlib.sha256(f"{app_id}|{action}|{target}|{fp}".encode()).hexdigest()

    # ---- the loop ----------------------------------------------------------------------------
    def tick(self, app_id: str, actor=None) -> dict:
        """Run the supervisor for one application until it must wait, completes or is bounded."""
        if actor is not None:
            self._authorise_actor(actor, app_id)
        if app_id in held_cases():  # blocked by the owner, whoever asks
            return {"status": "held", "executed": 0}
        if self.run_row(app_id) is None:
            self.on_upload(app_id, "manual")
        run = self._claim(app_id)
        if run is None:
            return {"status": "busy", "executed": 0}
        # a previous holder died mid-step: mark its unfinished action so the retry is accounted for
        self.db.run(
            "UPDATE agent_actions SET status='interrupted' WHERE run_id=? AND status='running'",
            (run["id"],),
        )
        executed, status, reason = 0, "waiting", None
        while True:
            if run["iteration"] >= min(run["max_iterations"], self.max_iterations):
                status, reason = "escalated", "max_iterations"
                self._escalate(run, reason)
                break
            cp = json.loads(run.get("checkpoint_json") or "{}")
            s = self.inspect(app_id, cp)
            p = self.plan(s, run, actor)
            key = self._key(app_id, p.action, p.target, s["fingerprint"])
            prior = self.db.run("SELECT * FROM agent_actions WHERE idempotency_key=?", (key,))
            prior = dict(prior[0]) if prior else None
            if prior and prior["status"] == "succeeded":
                # same state, same action: never executed twice. No progress possible: wait.
                status = "completed" if p.action == "complete" else "waiting"
                reason = None if p.action == "complete" else "no_progress"
                break
            attempts = (prior["attempts"] if prior else 0) + 1
            max_attempts = prior["max_attempts"] if prior else 2
            if prior and attempts > max_attempts:
                status, reason = "escalated", "retry_budget"
                self._escalate(run, reason)
                break
            aid = self._begin(run, prior, p, key, attempts, max_attempts)
            self._checkpoint(
                run, {}, iteration=run["iteration"] + 1, last_state_hash=s["fingerprint"]
            )
            try:
                res = self._execute(p, s, run, actor)
            except Exception as e:  # noqa: BLE001 - recorded, retried within budget
                code = _short(type(e).__name__, 60)
                self._finish(aid, "failed", {"error": code}, code=code)
                used = run["retries_used"] + 1
                self._checkpoint(run, {}, retries_used=used)
                executed += 1
                if used >= min(run["retry_budget"], self.retry_budget) or attempts >= max_attempts:
                    status, reason = "escalated", "retry_budget"
                    self._escalate(run, reason)
                else:
                    status, reason = "waiting", "step_failed_will_retry"
                break
            executed += 1
            self._finish(aid, "succeeded", res.data)
            if res.checkpoint:
                self._checkpoint(run, res.checkpoint)
            self._renew(run["id"])
            if res.outcome == "done":
                status = "completed"
                break
            if res.outcome == "waiting":
                status = "waiting"
                break
            if res.outcome == "blocked":
                status, reason = "escalated", "blocked"
                self._escalate(run, reason)
                break
        # a crash (BaseException) skips this on purpose: the lease expires and the run resumes
        self._release(
            run["id"], status, reason, delay=0 if status == "waiting" and executed else None
        )
        return {"status": status, "executed": executed, "stop_reason": reason}

    def _authorise_actor(self, actor, app_id: str) -> None:
        r = self.svc.get_for(actor, app_id)  # 404 for anyone who may not see the case
        if actor.role == "officer" and r["assigned_officer_id"] != actor.id:
            raise AppError(403, "Only the assigned officer can run the supervisor on this case.")
        if actor.role == "owner":
            raise AppError(403, "Not allowed.")

    def _begin(self, run, prior, p: Planned, key, attempts, max_attempts) -> str:
        now = _iso(self.clock())
        if prior:
            self.db.run(
                "UPDATE agent_actions SET status='running', attempts=?, started_at=?, mode=?, fallback_reason=? WHERE id=?",
                (attempts, now, p.mode, p.fallback_reason, prior["id"]),
            )
            return prior["id"]
        aid = opaque_id("act")
        self.db.run(
            "INSERT INTO agent_actions(id,run_id,application_id,seq,action,target,evidence_json,explanation,mode,"
            "fallback_reason,status,idempotency_key,attempts,max_attempts,timeout_seconds,created_at,started_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,'running',?,?,?,?,?,?)",
            (
                aid, run["id"], run["application_id"], self._seq(run["id"]), p.action, p.target,
                json.dumps(p.evidence_ids), p.explanation, p.mode, p.fallback_reason, key,
                attempts, max_attempts, int(self.step_timeout), now, now,
            ),
        )  # fmt: skip
        return aid

    def _finish(self, aid: str, status: str, data: dict, code: str | None = None) -> None:
        self.db.run(
            "UPDATE agent_actions SET status=?, result_json=?, error_code=?, completed_at=? WHERE id=?",
            (status, json.dumps(data, default=str), code, _iso(self.clock()), aid),
        )

    def _escalate(self, run: dict, reason: str) -> None:
        """Bounded and out of ideas: hand the case to a person, visibly."""
        app_id = run["application_id"]
        if self.svc.row(app_id)["status"] != "decided":
            self.svc._touch(app_id, "in_review")
            self.svc._stage(app_id, None, "needs_human", "A person will look at this case.")
        self.svc.audit.append(None, "system", "supervisor.escalated", app_id, {"reason": reason})
        self.assignments.assign(app_id)  # a human needs an owner of the case

    def _execute(self, p: Planned, s: dict, run: dict, actor) -> ToolResult:
        fn = getattr(self, f"tool_{p.action}")
        ctx = {
            "app_id": s["application_id"],
            "target": p.target,
            "state": s,
            "run": run,
            "actor": actor,
        }
        ex = ThreadPoolExecutor(max_workers=1)
        try:
            fut = ex.submit(fn, ctx)
            try:
                return fut.result(timeout=self.step_timeout)
            except FutureTimeout:
                raise SupervisorError("step timed out") from None
        finally:
            ex.shutdown(wait=False, cancel_futures=True)

    # ---- tools (narrow wrappers; arguments come only from validated state) --------------------
    def tool_wait_for_worker(self, ctx) -> ToolResult:
        return ToolResult("waiting", {"phase": ctx["state"]["phase"]})

    def tool_complete(self, ctx) -> ToolResult:
        return ToolResult("done", {"phase": ctx["state"]["phase"]})

    def tool_read_documents(self, ctx) -> ToolResult:
        n = 0
        for d in ctx["state"]["docs"]:
            if d["extraction"] is None and d["job"] is None:
                _, created = self.queue.enqueue(ctx["app_id"], d["id"], 1, d["sha"])
                if created:
                    n += 1
                    self.svc._stage(ctx["app_id"], d["id"], "queued", "Waiting to be read.")
        return ToolResult("progress" if n else "waiting", {"enqueued": n})

    def tool_request_alternative_extraction(self, ctx) -> ToolResult:
        """One bounded re-read of a single document. Its stored extraction is superseded and its job
        re-queued with an `alt_extraction` hint in the checkpoint; the reader may use a fallback
        engine if it supports one, otherwise it re-reads with the configured engine."""
        doc_id, now = ctx["target"], _iso(self.clock())
        self.db.run(
            "UPDATE document_extractions SET superseded_at=? WHERE document_id=? AND superseded_at IS NULL",
            (now, doc_id),
        )
        rows = self.db.run(
            "UPDATE processing_jobs SET status='queued', attempts=0, lease_owner=NULL, lease_expires_at=NULL, "
            "failure_code=NULL, failure_detail=NULL, completed_at=NULL, stage='queued', next_attempt_at=?, "
            "checkpoint_json=?, updated_at=? WHERE application_id=? AND document_id=? "
            "AND status IN ('succeeded','needs_human','failed') RETURNING id",
            (now, json.dumps({"alt_extraction": True}), now, ctx["app_id"], doc_id),
        )
        if rows:
            self.svc._stage(ctx["app_id"], doc_id, "queued", "Reading this file again.")
        return ToolResult(
            "waiting" if rows else "progress", {"requeued": len(rows), "document": doc_id}
        )

    def tool_run_investigation(self, ctx) -> ToolResult:
        """Re-run case-level stages only: extractions are reused, so exactly one job is re-queued
        and its completion recomputes checks, investigation and briefing."""
        now = _iso(self.clock())
        rows = self.db.run(
            "UPDATE processing_jobs SET status='queued', attempts=0, lease_owner=NULL, lease_expires_at=NULL, "
            "failure_code=NULL, failure_detail=NULL, completed_at=NULL, stage='queued', next_attempt_at=?, "
            "updated_at=? WHERE id=(SELECT id FROM processing_jobs WHERE application_id=? "
            "AND status IN ('succeeded','needs_human','failed') ORDER BY updated_at DESC, id DESC LIMIT 1) RETURNING id",
            (now, now, ctx["app_id"]),
        )
        if not rows:
            return ToolResult("blocked", {"reason": "no_job_to_requeue"})
        return ToolResult("waiting", {"requeued_jobs": 1})

    def tool_prepare_case_report(self, ctx) -> ToolResult:
        s = ctx["state"]
        if not s["ai"]["has_briefing"]:
            return ToolResult("blocked", {"reason": "no_briefing"})
        try:  # the legacy decision gate must reflect the documents as they are now
            self.svc.refresh_smart_check(ctx["app_id"])
        except Exception:  # noqa: BLE001 - never block report preparation
            pass
        hook = "not_installed"
        try:  # the report module (built separately) may provide `refresh_case_report(svc, app_id)`
            from finai.ai import report as _r

            fn = getattr(_r, "refresh_case_report", None)
            if fn is not None:
                fn(self.svc, ctx["app_id"])
                hook = "refreshed"
        except ImportError:
            pass
        except Exception:  # noqa: BLE001
            hook = "error"
        return ToolResult("progress", {"report_hook": hook}, {"report_for": s["ai"]["updated_at"]})

    def tool_assign_officer(self, ctx) -> ToolResult:
        res = self.assignments.assign(ctx["app_id"])
        if res["state"] == "pending_assignment":
            return ToolResult("waiting", {"assignment": "pending_assignment"})
        if res.get("mode"):
            self.comms().status_update(ctx["app_id"], "assigned")
        return ToolResult(
            "progress",
            {
                "assignment": res["state"],
                "mode": res.get("mode"),
                "officer_id": res.get("officer_id"),
            },
        )

    def tool_request_document_replacement(self, ctx) -> ToolResult:
        x = next(d for d in ctx["state"]["docs"] if d["id"] == ctx["target"])
        if x["extraction"] == "needs_review":
            code = "partial"
        elif x["extraction"] in REASONS:
            code = x["extraction"]
        elif x["job_failure"] in REASONS:
            code = x["job_failure"]
        else:
            code = "unclear"  # not in the owner-safe catalogue: becomes a draft for a person
        out = self.comms().replacement_request(ctx["app_id"], ctx["target"], code)
        return ToolResult(
            "progress",
            {k: out.get(k) for k in ("disposition", "duplicate", "generation_mode", "message_id")},
        )

    def tool_route_to_officer_review(self, ctx) -> ToolResult:
        app_id, s = ctx["app_id"], ctx["state"]
        if self.svc.row(app_id)["status"] != "decided":
            self.svc._touch(app_id, "in_review")
            self.svc._stage(app_id, None, "in_review", "Passed to a reviewer.")
        comm = self.comms()
        out = comm.status_update(app_id, "read_complete")
        drafted = None
        if s["ai"]["flags"]:
            drafted = comm.draft(app_id, "clarification_request", str(s["ai"]["updated_at"])).get(
                "disposition"
            )
        notify(
            self.db,
            s["assigned_officer_id"],
            app_id,
            "ready_for_review",
            f"Case {app_id} is ready for your review.",
        )
        return ToolResult(
            "progress",
            {"status_update": out.get("disposition"), "clarification_draft": drafted},
            {"routed_for": s["ai"]["updated_at"]},
        )

    # ---- tick helpers for workers and APIs ---------------------------------------------------
    def tick_due(self, limit: int = 10) -> int:
        """Ticks every run that is due (worker loop). Also retries pending officer assignments."""
        self.assignments.retry_pending()
        now = _iso(self.clock())
        rows = self.db.run(
            "SELECT application_id FROM supervisor_runs WHERE (status IN ('queued','waiting') AND next_tick_at<=?) "
            "OR (status='running' AND lease_expires_at<?) ORDER BY next_tick_at LIMIT ?",
            (now, now, limit),
        )
        acted = 0
        for r in rows:
            try:
                res = self.tick(r["application_id"])
            except AppError:
                continue
            except Exception:  # noqa: BLE001 - one broken case must not stop the others
                log.warning("supervisor could not run %s", r["application_id"])
                continue
            acted += 1 if res.get("executed") else 0
        return acted

    def adopt_earlier(self, named: list[str]) -> bool:
        """A case sent in before the document reader existed has no run, so nothing would ever read
        its files and nobody could approve it. Starts the oldest such case the owner has named; one
        per call. Never on its own: such a case may hold a real person's papers."""
        named = [n for n in named if n not in held_cases()]
        if not named:
            return False
        marks = ",".join("?" * len(named))
        rows = self.db.run(
            f"SELECT a.id FROM applications a WHERE a.status='in_review' AND a.id IN ({marks}) "
            "AND NOT EXISTS (SELECT 1 FROM supervisor_runs r WHERE r.application_id=a.id) "
            "AND EXISTS (SELECT 1 FROM documents d WHERE d.application_id=a.id "
            "AND d.superseded_at IS NULL) ORDER BY a.created_at LIMIT 1",
            tuple(named),
        )
        if not rows:
            return False
        self.on_upload(rows[0]["id"], "earlier_case")
        self.tick(rows[0]["id"])
        return True

    # ---- read models -------------------------------------------------------------------------
    def timeline(self, app_id: str, *, internal: bool) -> list[dict]:
        rows = self.db.run(
            "SELECT * FROM agent_actions WHERE application_id=? AND status<>'rejected' "
            "ORDER BY created_at, seq",
            (app_id,),
        )
        out = []
        for r in rows:
            if not internal:
                out.append(
                    {
                        "at": r["completed_at"] or r["created_at"],
                        "step": OWNER_WORDS.get(r["action"], "Checking"),
                        "status": r["status"],
                    }
                )
                continue
            out.append(
                {
                    "seq": r["seq"], "id": r["id"], "action": r["action"], "target": r["target"],
                    "mode": r["mode"], "fallback_reason": r["fallback_reason"], "status": r["status"],
                    "attempts": r["attempts"], "explanation": r["explanation"],
                    "evidence_ids": json.loads(r["evidence_json"] or "[]"),
                    "error_code": r["error_code"], "created_at": r["created_at"],
                    "completed_at": r["completed_at"],
                    "result": json.loads(r["result_json"]) if r["result_json"] else None,
                }
            )  # fmt: skip
        return out

    def rejected(self, app_id: str) -> list[dict]:
        return [
            {"action": r["action"], "reason": r["error_code"], "at": r["created_at"]}
            for r in self.db.run(
                "SELECT action,error_code,created_at FROM agent_actions WHERE application_id=? AND status='rejected' "
                "ORDER BY created_at",
                (app_id,),
            )
        ]
