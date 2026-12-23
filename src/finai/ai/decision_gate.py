"""What stands between an officer and recording APPROVE, computed from the CURRENT evidence.

Nothing stored is trusted here: the checks are run again on the extractions of the documents as
they are now, so a stale result or a superseded report can neither block nor permit.

- `hard` blockers can never be approved over (identity disagreement, legacy HARD_FAIL, evidence
  that is missing, unread, still processing or changed since the officer looked).
- `exception` blockers are other unresolved findings. An authorised officer may approve over them
  only by naming each one and giving a justification; both are written to the audit chain.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass

from finai.ai import PIPELINE_VERSION
from finai.ai import corrections as fixes
from finai.ai.docread import ReadDocument
from finai.ai.extract import entity_type_from
from finai.ai.fields import ExtractedField, Verification
from finai.ids import letters_only

# A disagreement about who the business is: never approvable.
IDENTITY_KINDS = frozenset({"gstin_pan_match", "gstin_checksum", "pan_consistency"})
# never approvable: who the business is, and an invoice whose arithmetic is wrong (the legacy
# HARD_FAIL policy, which pipeline cases must keep)
HARD_KINDS = IDENTITY_KINDS | {"invoice_math"}
MIN_JUSTIFICATION = 20


@dataclass(frozen=True)
class Blocker:
    code: str  # stable id the officer names when acknowledging an exception
    severity: str  # hard | exception
    text: str

    def dump(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Review:
    evidence_version: str  # changes whenever a document, reading or correction changes
    blockers: tuple[Blocker, ...]
    pipeline: bool

    @property
    def hard(self) -> list[Blocker]:
        return [b for b in self.blockers if b.severity == "hard"]

    @property
    def exceptions(self) -> list[Blocker]:
        return [b for b in self.blockers if b.severity == "exception"]

    def dump(self) -> dict:
        return {
            "evidence_version": self.evidence_version,
            "blockers": [b.dump() for b in self.blockers],
            "can_approve": not self.hard,
            "needs_justification": bool(self.exceptions),
        }


def review(svc, queue, app_id: str, legacy_overall: str | None = None) -> Review:
    docs = svc.documents(app_id)
    jobs: dict[str, dict] = {}
    if queue is not None:
        for j in queue.for_application(app_id):
            jobs[j["document_id"]] = j  # oldest first: the latest wins
    pipeline = bool(svc.cfg.ai_pipeline or jobs)
    out: list[Blocker] = []
    h = hashlib.sha256()
    for d in docs:
        h.update(f"{d['id']}:{d['sha256']};".encode())
    corrected = fixes.load(svc.db, app_id)
    for r in corrected:
        h.update(json.dumps(r, sort_keys=True, default=str).encode())

    def hard(code: str, text: str) -> None:
        out.append(Blocker(code, "hard", text))

    if not docs:
        hard("no_documents", "There are no current documents to approve.")
    if legacy_overall == "HARD_FAIL":
        hard("legacy_hard_fail", "The current checks failed (HARD_FAIL).")

    if not pipeline:
        run = svc.run_row(app_id) or {}
        if docs and not run.get("smart"):
            hard("not_reviewed", "The current documents have not been read and checked yet.")
        h.update(json.dumps(run.get("smart") or {}, sort_keys=True, default=str).encode())
        return Review(letters_only(h.hexdigest()[:20]), tuple(out), False)

    rows = {
        r["document_id"]: r
        for r in svc.db.run(
            "SELECT document_id, document_sha256, result_json FROM document_extractions "
            "WHERE application_id=? AND superseded_at IS NULL AND pipeline_version=?",
            (app_id, PIPELINE_VERSION),
        )
    }
    current: list[tuple[ReadDocument, list[ExtractedField]]] = []
    for d in docs:
        job, row = jobs.get(d["id"]), rows.get(d["id"])
        if job and job["status"] in ("queued", "running"):
            hard(f"processing:{d['id']}", "A document is still being read. Try again shortly.")
            continue
        if row is None or row["document_sha256"] != d["sha256"]:
            hard(f"unprocessed:{d['id']}", "A current document has not been processed.")
            continue
        data = json.loads(row["result_json"])
        read = ReadDocument.model_validate(data["read"])
        fields = [ExtractedField.model_validate(f) for f in data["fields"]]
        h.update(f"{d['id']}:{read.status.value}:".encode())
        h.update(json.dumps([f.observed for f in fields]).encode())
        h.update("".join(q.model_dump_json() for q in read.qr_codes).encode())
        current.append((read, fields))
        if job and job["status"] in ("failed", "needs_human"):
            # the reading exists but a later step gave up: a person may accept that, knowingly
            out.append(
                Blocker(
                    f"processing_failed:{d['id']}",
                    "exception",
                    "Automatic processing of a document did not finish.",
                )
            )
    if current:
        entity = entity_type_from([f for _, fs in current for f in fs])
        entity = entity or svc.row(app_id).get("entity_type")  # as the worker's checks do
        seen: dict[str, int] = {}
        results, cleared = fixes.checks(current, corrected, entity_type=entity)
        for c, names in cleared:  # a finding that only an officer's correction removed
            if c.kind in IDENTITY_KINDS and c.status is Verification.DISCREPANCY:
                hard(
                    f"corrected_identity:{c.kind}",
                    f"{c.detail} A typed correction cannot settle this; ask for a clearer document.",
                )
            elif c.status is Verification.DISCREPANCY:  # never silently gone
                n = sum(b.code.startswith(f"corrected:{c.kind}") for b in out) + 1
                out.append(
                    Blocker(
                        f"corrected:{c.kind}:{n}",
                        "exception",
                        f"As read: {c.detail} An officer corrected: {names}.",
                    )
                )
        for c in results:
            if c.status not in (Verification.DISCREPANCY, Verification.UNREADABLE):
                continue
            seen[c.kind] = seen.get(c.kind, 0) + 1
            severity = (
                "hard"
                if c.kind in HARD_KINDS and c.status is Verification.DISCREPANCY
                else "exception"
            )
            out.append(Blocker(f"{c.kind}:{seen[c.kind]}", severity, c.detail))
    return Review(letters_only(h.hexdigest()[:20]), tuple(out), True)


def refusal(
    r: Review, evidence_version: str | None, acknowledged: list[str], reason: str
) -> str | None:
    """Why this APPROVE must not be recorded, or None."""
    if r.pipeline and not evidence_version:
        return "Reload the case: approval must state which version of the evidence you reviewed."
    if evidence_version and evidence_version != r.evidence_version:
        return "The evidence changed after you reviewed it. Reload the case and review it again."
    if r.hard:
        return "This cannot be approved: " + " ".join(dict.fromkeys(b.text for b in r.hard))
    missing = [b for b in r.exceptions if b.code not in set(acknowledged)]
    if missing:
        return (
            "Unresolved findings must be acknowledged one by one with a justification: "
            + ", ".join(b.code for b in missing)
        )
    if r.exceptions and len(reason.strip()) < MIN_JUSTIFICATION:
        return f"Approving with open findings needs a justification of {MIN_JUSTIFICATION}+ characters."
    return None
