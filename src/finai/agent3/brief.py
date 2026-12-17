"""Agent 3: reconcile, draft, gate, and lock. It adds explanation; it never changes a verdict."""

from finai.agent1.schema import SanitizedPacket
from finai.agent2.ledger import Ledger, worst
from finai.agent3.gate import Gate, client_safe
from finai.agent3.llm import (
    GENERIC_ITEM,
    BriefLLM,
    BriefRequest,
    DeterministicBriefClient,
    DraftClaim,
    FindingView,
    client_text,
)
from finai.agent3.models import CaseBrief, ClientChecklist
from finai.agent3.reconcile import reconcile

SAFE_MESSAGE = "Thank you for your documents. Your branch officer will be in touch."


def build_brief(packet: SanitizedPacket, ledger: Ledger, llm: BriefLLM | None = None) -> CaseBrief:
    if packet.packet_id != ledger.packet_id:
        raise ValueError("ledger belongs to a different packet")
    llm = llm or DeterministicBriefClient()
    recon = reconcile(packet, ledger)
    overall = worst([ledger.overall, *(r.status for r in recon)])  # can only get worse
    allf = [*ledger.findings, *recon]
    by_id = {f.id: f for f in allf}
    req = BriefRequest(
        packet.packet_id,
        overall,
        [FindingView(f.id, f.rule_id, f.status, f.message, f.details) for f in allf],
        [
            (d.source_file, p.page)
            for d in packet.documents
            for p in d.pages
            if p.status == "UNREADABLE_NEEDS_RESCAN"
        ],
        [d.source_file for d in packet.documents if d.status == "REDACTION_FAILED"],
    )
    draft = llm.draft(req)
    gate = Gate(packet, set(by_id))
    officer, flagged = gate.claims("officer", draft.officer_claims)
    items, flagged_c = gate.claims("client", draft.client_items, client=True)
    flagged += flagged_c
    # a client item that leaked is not lost: fall back to the fixed wording for its finding
    for fc in flagged_c:
        if fc.reason == "CLIENT_TEXT_LEAK":
            for d in draft.client_items:
                if d.text == fc.text:
                    f = next(
                        (by_id[c] for c in d.citations if isinstance(c, str) and c in by_id), None
                    )
                    text = f and client_text(f.rule_id, f.status, f.details)
                    kept, _ = gate.claims("client", [DraftClaim(text or GENERIC_ITEM, d.citations)])
                    items += kept
    msg = draft.client_message if client_safe(draft.client_message) else SAFE_MESSAGE
    return CaseBrief(
        packet_id=packet.packet_id,
        overall=overall,
        packet_status=packet.status,
        hard_fail_ids=[f.id for f in ledger.findings if f.status == "HARD_FAIL"],
        reconciliation=recon,
        officer_brief=officer,
        client_checklist=ClientChecklist(message=msg, items=items),
        flagged_claims=flagged,
    )
