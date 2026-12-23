"""Automatic KYC-officer assignment: a trusted, atomic allocation service.

Inputs (all from stored records; never protected personal attributes or customer demographics):
officer active status and availability, branch/team eligibility, open caseload, case complexity
(derived from document count and check flags), service deadline (created_at + SLA) and a small
routing policy. Default policy: least loaded eligible officer; ties go to whoever was assigned
longest ago. A model may recommend and explain an officer from an ANONYMISED candidate list
(refs C1.., workload numbers only); the backend accepts the pick only if that candidate is still
eligible inside the locked section, otherwise the deterministic rule decides and the mode says so.

Safety: the decision is made inside `db.tx("assignment")` (Postgres advisory lock / SQLite
connection lock) and written with a compare-and-set (`... WHERE assigned_officer_id IS NULL`), so a
case can never be given to two officers, whatever the concurrency. When nobody is eligible the case
is recorded as `pending_assignment` and retried whenever capacity may have appeared (worker loop,
availability change, officer activation).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

from finai.ai.case_status import escalation
from finai.ai.communication import notify
from finai.ai.jobs import held_cases
from finai.ai.modelcall import ask
from finai.applications import AppError
from finai.ids import opaque_id

DEFAULT_POLICY = {
    "strategy": "least_loaded",
    "tie_break": "oldest_last_assigned",
    "default_max_open": 15,
    "sla_hours": 48,
    "complex_doc_count": 6,
    "complex_weight": 2,
    "complex_prefers_level": "credit_officer",
    "branch_rule": "match_if_case_has_branch",
    "assignable_levels": ["credit_officer", "junior_reviewer"],
}
log = logging.getLogger(__name__)
AVAILABILITY = ("available", "busy", "away")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class AssignmentService:
    def __init__(self, svc, decider=None):
        self.svc, self.decider = svc, decider

    @property
    def db(self):
        return self.svc.db

    # ---- policy and case facts -------------------------------------------------------------
    def policy(self) -> dict:
        raw = self.svc.setting("assignment_policy", "")
        try:
            extra = json.loads(raw) if raw else {}
        except ValueError:
            extra = {}
        return {**DEFAULT_POLICY, **{k: v for k, v in extra.items() if k in DEFAULT_POLICY}}

    def complexity(self, app_id: str) -> dict:
        p = self.policy()
        n = int(
            self.db.run(
                "SELECT COUNT(*) AS n FROM documents WHERE application_id=? AND superseded_at IS NULL",
                (app_id,),
            )[0]["n"]
        )
        flags = 0
        r = self.db.run("SELECT checks_json FROM ai_case_results WHERE application_id=?", (app_id,))
        if r and r[0]["checks_json"]:
            flags = sum(
                1
                for c in json.loads(r[0]["checks_json"])
                if c.get("status") in ("discrepancy_found", "unable_to_read")
            )
        complex_ = n >= p["complex_doc_count"] or flags > 0
        return {
            "level": "complex" if complex_ else "standard",
            "weight": p["complex_weight"] if complex_ else 1,
            "documents": n,
            "flags": flags,
        }

    def due_at(self, app: dict) -> str:
        created = datetime.fromisoformat(app["created_at"])
        return (created + timedelta(hours=self.policy()["sla_hours"])).isoformat()

    # ---- candidates ------------------------------------------------------------------------
    def _officer_rows(self) -> list[dict]:
        rows = self.db.run(
            "SELECT u.id, u.full_name, u.staff_level, u.branch, u.is_active, "
            "p.availability, p.max_open_cases, p.team, p.last_assigned_at "
            "FROM users u LEFT JOIN officer_profiles p ON p.user_id=u.id WHERE u.role='officer'"
        )
        return [dict(r) for r in rows]

    def load_of(self, officer_id: str) -> dict:
        rows = self.db.run(
            "SELECT a.id, COALESCE(c.complexity,'standard') AS cx FROM applications a "
            "LEFT JOIN case_assignments c ON c.application_id=a.id "
            "WHERE a.assigned_officer_id=? AND a.status<>'decided'",
            (officer_id,),
        )
        w = self.policy()["complex_weight"]
        return {"open": len(rows), "weighted": sum(w if r["cx"] == "complex" else 1 for r in rows)}

    def candidates(self, app: dict, cx: dict) -> list[dict]:
        p = self.policy()
        out = []
        for o in self._officer_rows():
            if not o["is_active"] or o["staff_level"] not in p["assignable_levels"]:
                continue
            if (o["availability"] or "available") != "available":
                continue
            if app.get("assigned_branch") and o["branch"] != app["assigned_branch"]:
                continue
            load = self.load_of(o["id"])
            cap = int(o["max_open_cases"] or p["default_max_open"])
            if load["open"] >= cap:
                continue
            out.append({**o, **load, "capacity_left": cap - load["open"]})
        if cx["level"] == "complex":
            pref = [c for c in out if c["staff_level"] == p["complex_prefers_level"]]
            out = pref or out
        out.sort(key=lambda c: (c["weighted"], c["last_assigned_at"] or "", c["id"]))
        return out

    # ---- allocation ------------------------------------------------------------------------
    def assign(self, app_id: str, *, actor=None, reason: str | None = None) -> dict:
        app = self.svc.row(app_id)
        if app["status"] == "decided":
            return {"state": "closed"}
        if app["assigned_officer_id"]:
            return {"state": "assigned", "officer_id": app["assigned_officer_id"], "already": True}
        cx = self.complexity(app_id)
        snapshot = self.candidates(app, cx)
        rec_ref, mode, note = None, "deterministic", None
        if snapshot:
            rec_ref, mode, note = self._recommend(snapshot, cx)
        with self.db.tx("assignment"):
            app = self.svc.row(app_id)
            if app["assigned_officer_id"]:
                return {
                    "state": "assigned",
                    "officer_id": app["assigned_officer_id"],
                    "already": True,
                }
            fresh = self.candidates(app, cx)
            if not fresh:
                return self._pend(app, cx, mode="deterministic")
            chosen = next((c for c in fresh if c["id"] == rec_ref), None) if rec_ref else None
            if chosen is None:
                if rec_ref:  # the model's pick is no longer eligible: say so, use the rule
                    note = "recommended officer no longer eligible; rule applied"
                chosen, mode = fresh[0], ("sample" if mode == "sample" else "deterministic")
            now = _now()
            won = self.db.run(
                "UPDATE applications SET assigned_officer_id=?, updated_at=? "
                "WHERE id=? AND assigned_officer_id IS NULL AND status<>'decided' RETURNING id",
                (chosen["id"], now, app_id),
            )
            if not won:  # lost the compare-and-set
                cur = self.svc.row(app_id)
                return {
                    "state": "assigned",
                    "officer_id": cur["assigned_officer_id"],
                    "already": True,
                }
            self._record_assigned(app, chosen, cx, mode, note, now)
        self.svc.audit.append(
            actor.id if actor else None,
            actor.role if actor else "system",
            "assignment.auto",
            app_id,
            {
                "officer_id": chosen["id"],
                "officer": self.display_name(chosen["id"]),
                "mode": mode,
                "complexity": cx["level"],
            },
        )
        notify(
            self.db,
            chosen["id"],
            app_id,
            "case_assigned",
            f"A new {cx['level']} case ({app_id}) was assigned to you.",
        )
        self.svc._stage(app_id, None, "assigned", "A KYC officer was assigned.")
        ag = getattr(self.svc, "agentic", None)
        if ag is not None:  # a run waiting for capacity can continue at once
            ag.wake(app_id)
        return {
            "state": "assigned",
            "officer_id": chosen["id"],
            "mode": mode,
            "complexity": cx["level"],
            "explanation": note,
        }

    def _record_assigned(
        self, app, chosen, cx, mode, note, now, *, kind="auto", prev=None, actor=None
    ) -> None:
        self.db.run(
            "INSERT INTO case_assignments(application_id,state,officer_id,complexity,due_at,pending_since,"
            "retry_count,last_attempt_at,mode,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(application_id) DO UPDATE SET state=excluded.state, officer_id=excluded.officer_id, "
            "complexity=excluded.complexity, due_at=excluded.due_at, pending_since=NULL, mode=excluded.mode, "
            "last_attempt_at=excluded.last_attempt_at, updated_at=excluded.updated_at",
            (
                app["id"],
                "assigned",
                chosen["id"],
                cx["level"],
                self.due_at(app),
                None,
                0,
                now,
                mode,
                now,
            ),
        )
        self.db.run(
            "INSERT INTO officer_profiles(user_id,availability,max_open_cases,last_assigned_at,updated_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET last_assigned_at=excluded.last_assigned_at, "
            "updated_at=excluded.updated_at",
            (chosen["id"], "available", self.policy()["default_max_open"], now, now),
        )
        self._event(app["id"], prev, chosen["id"], kind, note, actor, mode, {"complexity": cx})

    def _pend(self, app: dict, cx: dict, mode: str, *, prev=None, actor=None, note=None) -> dict:
        now = _now()
        first = not self.db.run(
            "SELECT 1 AS x FROM case_assignments WHERE application_id=? AND state='pending_assignment'",
            (app["id"],),
        )
        self.db.run(
            "INSERT INTO case_assignments(application_id,state,complexity,due_at,pending_since,retry_count,"
            "last_attempt_at,mode,updated_at) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(application_id) DO UPDATE SET state='pending_assignment', "
            "retry_count=case_assignments.retry_count+1, last_attempt_at=excluded.last_attempt_at, "
            "pending_since=COALESCE(case_assignments.pending_since, excluded.pending_since), "
            "officer_id=NULL, complexity=excluded.complexity, updated_at=excluded.updated_at",
            (
                app["id"],
                "pending_assignment",
                cx["level"],
                self.due_at(app),
                now,
                0,
                now,
                mode,
                now,
            ),
        )
        if first:
            self._event(
                app["id"],
                prev,
                None,
                "pending",
                note or "No eligible officer yet.",
                actor,
                mode,
                None,
            )
        return {"state": "pending_assignment", "complexity": cx["level"], "mode": mode}

    def _recommend(self, cands: list[dict], cx: dict):
        refs = {f"C{i + 1}": c for i, c in enumerate(cands)}
        payload = {
            "case": {"complexity": cx["level"], "documents": cx["documents"], "flags": cx["flags"]},
            "candidates": [
                {
                    "ref": r,
                    "open_cases": c["open"],
                    "weighted_load": c["weighted"],
                    "capacity_left": c["capacity_left"],
                    "senior": c["staff_level"] == "credit_officer",
                    "ever_assigned": bool(c["last_assigned_at"]),
                }
                for r, c in refs.items()
            ],
            "policy": {"strategy": self.policy()["strategy"]},
        }
        ans = ask(
            self.decider,
            "assignment_recommendation",
            payload,
            allow_external=self.svc.cfg.ai_external,
        )
        if ans.mode == "model" and ans.data:
            ref = ans.data.get("officer_ref")
            expl = str(ans.data.get("explanation", ""))[:300]
            if ref in refs:
                return refs[ref]["id"], "model", expl
            return None, "deterministic", "model pick was not a listed candidate; rule applied"
        if ans.mode == "sample":
            return None, "sample", None
        return None, "deterministic", None

    def _event(self, app_id, prev, new, kind, reason, actor, mode, detail) -> None:
        self.db.run(
            "INSERT INTO assignment_events(id,application_id,previous_officer_id,new_officer_id,kind,reason,"
            "actor_user_id,actor_role,mode,detail_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                opaque_id("asg"),
                app_id,
                prev,
                new,
                kind,
                reason,
                actor.id if actor else None,
                actor.role if actor else "system",
                mode,
                json.dumps(detail) if detail else None,
                _now(),
            ),
        )

    # ---- pending retry ---------------------------------------------------------------------
    def retry_pending(self, limit: int = 20) -> int:
        """Called from the worker loop and whenever capacity may have appeared."""
        rows = self.db.run(
            "SELECT application_id FROM case_assignments WHERE state='pending_assignment' "
            "ORDER BY due_at, pending_since LIMIT ?",
            (limit,),
        )
        n = 0
        held = held_cases()
        for r in rows:
            if r["application_id"] in held:
                continue
            try:
                res = self.assign(r["application_id"])
            except Exception:  # noqa: BLE001 - one broken case must not keep the others waiting
                log.warning("assignment could not be retried for %s", r["application_id"])
                continue
            n += res.get("state") == "assigned" and not res.get("already")
        return n

    def move_cases_from(self, manager, officer_id: str) -> dict:
        """A suspended officer cannot sign in, so their open cases go to the next eligible officer
        by the usual rule, or wait visibly until there is one."""
        note, moved, waiting = "The previous officer was suspended.", 0, 0
        rows = self.db.run(
            "SELECT id FROM applications WHERE assigned_officer_id=? AND status<>'decided' "
            "ORDER BY created_at",
            (officer_id,),
        )
        for r in rows:
            app_id, chosen = r["id"], None
            with self.db.tx("assignment"):
                app = self.svc.row(app_id)
                if app["assigned_officer_id"] != officer_id or app["status"] == "decided":
                    continue
                cx = self.complexity(app_id)
                chosen = next((c for c in self.candidates(app, cx) if c["id"] != officer_id), None)
                now = _now()
                self.db.run(
                    "UPDATE applications SET assigned_officer_id=?, updated_at=? WHERE id=?",
                    (chosen["id"] if chosen else None, now, app_id),
                )
                how = {"prev": officer_id, "actor": manager}
                if chosen:
                    self._record_assigned(app, chosen, cx, "deterministic", note, now, **how)
                else:
                    self._pend(app, cx, "deterministic", note=note, **how)
            new = chosen["id"] if chosen else None
            self.svc.audit.append(
                manager.id,
                manager.role,
                "assignment.moved",
                app_id,
                {"previous_officer_id": officer_id, "new_officer_id": new, "reason": note},
            )
            notify(self.db, new, app_id, "case_assigned", f"Case {app_id} was assigned to you.")
            moved, waiting = moved + bool(new), waiting + (not new)
        return {"moved": moved, "waiting": waiting}

    # ---- manager controls ------------------------------------------------------------------
    def set_availability(self, manager, officer_id: str, availability: str, max_open=None) -> dict:
        if availability not in AVAILABILITY:
            raise AppError(422, f"availability must be one of {', '.join(AVAILABILITY)}.")
        if max_open is not None and not 1 <= int(max_open) <= 200:
            raise AppError(422, "max_open_cases must be between 1 and 200.")
        o = self.db.run("SELECT id, role FROM users WHERE id=?", (officer_id,))
        if not o or o[0]["role"] != "officer":
            raise AppError(404, "Unknown officer.")
        self.upsert_profile(officer_id, availability, max_open)
        self.svc.audit.append(
            manager.id,
            manager.role,
            "officer.availability",
            officer_id,
            {"availability": availability, "max_open_cases": max_open},
        )
        self.retry_pending()
        return self.profile(officer_id)

    def upsert_profile(self, officer_id: str, availability: str, max_open=None) -> None:
        now = _now()
        self.db.run(
            "INSERT INTO officer_profiles(user_id,availability,max_open_cases,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET availability=excluded.availability, "
            "max_open_cases=COALESCE(?, officer_profiles.max_open_cases), updated_at=excluded.updated_at",
            (
                officer_id,
                availability,
                int(max_open or self.policy()["default_max_open"]),
                now,
                None if max_open is None else int(max_open),
            ),
        )

    def profile(self, officer_id: str) -> dict:
        r = self.db.run("SELECT * FROM officer_profiles WHERE user_id=?", (officer_id,))
        p = dict(r[0]) if r else {}
        return {
            "officer_id": officer_id,
            "availability": p.get("availability", "available"),
            "max_open_cases": int(p.get("max_open_cases") or self.policy()["default_max_open"]),
            **self.load_of(officer_id),
        }

    def override(self, manager, app_id: str, officer_id: str, reason: str) -> dict:
        reason = (reason or "").strip()
        if not 10 <= len(reason) <= 500:
            raise AppError(422, "Give a reason of 10 to 500 characters.")
        o = self.db.run(
            "SELECT id, role, is_active, staff_level FROM users WHERE id=?", (officer_id,)
        )
        if not o or o[0]["role"] != "officer" or not o[0]["is_active"]:
            raise AppError(422, "Assign to an active officer account.")
        if o[0]["staff_level"] not in self.policy()["assignable_levels"]:
            raise AppError(422, "That officer level cannot take cases.")
        with self.db.tx("assignment"):
            app = self.svc.row(app_id)
            if app["status"] == "decided":
                raise AppError(409, "This application has been decided.")
            prev = app["assigned_officer_id"]
            back = escalation(self.db, app_id) is not None  # the same officer may get it back
            if prev == officer_id and not back:
                raise AppError(409, "That officer already holds this case.")
            now = _now()
            self.db.run(
                "UPDATE applications SET assigned_officer_id=?, updated_at=? WHERE id=?",
                (officer_id, now, app_id),
            )
            cx = self.complexity(app_id)
            self._record_assigned(
                app,
                {"id": officer_id},
                cx,
                "human_review_required",
                reason,
                now,
                kind="override",
                prev=prev,
                actor=manager,
            )
        self.svc.audit.append(
            manager.id,
            manager.role,
            "assignment.override",
            app_id,
            {
                "previous_officer_id": prev,
                "previous_officer": self.display_name(prev),
                "new_officer_id": officer_id,
                "new_officer": self.display_name(officer_id),
                "reason": reason,
            },
        )
        notify(
            self.db,
            officer_id,
            app_id,
            "case_assigned",
            f"Case {app_id} was assigned to you by a manager."
            + (f" Their note: {reason}" if back else ""),
        )
        if prev and prev != officer_id:
            notify(self.db, prev, app_id, "case_reassigned", f"Case {app_id} was reassigned.")
        return {"application_id": app_id, "previous_officer_id": prev, "new_officer_id": officer_id}

    def record_manual(self, manager, app_id: str, officer_id: str | None, prev: str | None) -> None:
        """The legacy manager assign route also leaves history."""
        self._event(
            app_id,
            prev,
            officer_id,
            "override",
            "legacy manual assignment",
            manager,
            "human_review_required",
            None,
        )

    def history(self, app_id: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.run(
                "SELECT * FROM assignment_events WHERE application_id=? ORDER BY created_at, id",
                (app_id,),
            )
        ]

    def display_name(self, officer_id: str | None) -> str | None:
        """Professional name only: no email, phone or branch contact details."""
        if not officer_id:
            return None
        r = self.db.run("SELECT full_name FROM users WHERE id=?", (officer_id,))
        return r[0]["full_name"] if r else None
