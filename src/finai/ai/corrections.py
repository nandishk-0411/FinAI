"""An officer's correction of a misread value, applied to the rule checks.

The original reading is never changed. What a correction may do is limited, so that it cannot be
used to approve a bad document:
- it counts only for a value read by OCR. A value taken from a digital file's own text was not
  misread; if it is wrong the document is wrong, and the owner has to replace it;
- a PAN or GSTIN disagreement stays blocked whatever is typed in;
- a wrong invoice sum that disappears only because of a correction becomes a finding the officer has
  to acknowledge with a justification. It is never silently gone.
"""

from __future__ import annotations

import json

from finai.ai import PIPELINE_VERSION
from finai.ai.checks import CheckResult, run_checks
from finai.ai.docread import ReadDocument
from finai.ai.extract import entity_type_from
from finai.ai.fields import ExtractedField, Verification
from finai.ai.wording import label

Docs = list[tuple[ReadDocument, list[ExtractedField]]]
NOTE = " This uses an officer's correction of the reading."
OPEN = (Verification.DISCREPANCY, Verification.UNREADABLE)


def load(db, app_id: str) -> list[dict]:
    return [
        dict(r)
        for r in db.run(
            "SELECT * FROM field_corrections WHERE application_id=? ORDER BY created_at, id",
            (app_id,),
        )
    ]


def apply(docs: Docs, corrections: list[dict]) -> tuple[Docs, dict[str, str]]:
    """The documents with corrected OCR values, and evidence id -> name of each corrected field."""
    latest = {(c["evidence_id"], c["field_name"]): c["corrected_value"] for c in corrections}
    used: dict[str, str] = {}
    out: Docs = []
    for read, fields in docs:
        new = []
        for f in fields:
            value = latest.get((f.evidence.evidence_id, f.name))
            if value is not None and f.method == "ocr":
                used[f.evidence.evidence_id] = f.name
                f = f.model_copy(update={"observed": value, "normalized": None})
            new.append(f)
        out.append((read, new))
    return out, used


def checks(
    docs: Docs, corrections: list[dict], **kw
) -> tuple[list[CheckResult], list[tuple[CheckResult, str]]]:
    """The checks on the corrected values, and each finding that only a correction removed, with
    the names of the corrected values."""
    fixed_docs, used = apply(docs, corrections)
    fixed = run_checks(fixed_docs, **kw)
    if not used:
        return fixed, []
    still = {(c.kind, *c.evidence_ids) for c in fixed if c.status in OPEN}
    cleared = [
        (c, ", ".join(sorted({label(used[e]) for e in c.evidence_ids if e in used})))
        for c in run_checks(docs, **kw)
        if c.status in OPEN
        and set(c.evidence_ids) & set(used)
        and (c.kind, *c.evidence_ids) not in still
    ]
    for c in fixed:
        if set(c.evidence_ids) & set(used):
            c.detail += NOTE
    return fixed, cleared


def refresh_checks(svc, app_id: str) -> None:
    """Rule checks shown to the officer follow a correction at once. No file is read again and no
    model is asked; the AI brief is marked as written before the correction."""
    docs: Docs = []
    for r in svc.db.run(
        "SELECT result_json FROM document_extractions WHERE application_id=? AND superseded_at IS "
        "NULL AND pipeline_version=? ORDER BY created_at",
        (app_id, PIPELINE_VERSION),
    ):
        j = json.loads(r["result_json"])
        docs.append(
            (
                ReadDocument.model_validate(j["read"]),
                [ExtractedField.model_validate(f) for f in j["fields"]],
            )
        )
    entity = entity_type_from([f for _, fs in docs for f in fs])
    fixed, _ = checks(
        docs, load(svc.db, app_id), entity_type=entity or svc.row(app_id).get("entity_type")
    )
    svc.db.run(
        "UPDATE ai_case_results SET checks_json=?, status='stale_after_correction' "
        "WHERE application_id=?",
        (json.dumps([c.dump() for c in fixed]), app_id),
    )
