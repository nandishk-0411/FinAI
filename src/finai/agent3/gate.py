"""Python gates over whatever the drafting client returns (ADR-0007)."""

import re

from finai.agent1.redact import detect
from finai.agent1.schema import Citation, SanitizedPacket
from finai.agent3.llm import DraftClaim
from finai.agent3.models import BriefClaim, FlaggedClaim

_FID = re.compile(r"^F-\d{3}$")
APPROVAL = re.compile(
    r"\b(is|are|was|been|be|hereby|recommend(?:ed|s)?|we)\s+(?:now\s+|hereby\s+)?"
    r"(approved?|cleared|accepted)\b|\bapprove (?:the|this|your)\b|\ball clear\b",
    re.I,
)
# Words a client must never read: internal rule names, formulas, fraud talk, internal notes.
_LEAK = re.compile(
    r"\bF-\d{3}\b|(?-i:\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b)|check ?sum|check digit|mod[ -]?36|formula|"
    r"algorithm|fraud|forg(?:ed|ery)|fake|suspicio|tamper|launder|blacklist|red flag|"
    r"hard[ -]?fail|soft[ -]?flag|officer note|internal|registry|rule\b|ledger|"
    r"\bGSTIN\b|\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    re.I,
)


def client_safe(text: str) -> bool:
    return not (
        _LEAK.search(text)
        or re.search(r"\bapproved?\b", text, re.I)
        or detect(text, frozenset())
        or APPROVAL.search(text)
    )


class Gate:
    def __init__(self, packet: SanitizedPacket, finding_ids: set[str]):
        self.ids = finding_ids
        self.pages = {(d.source_file, p.page) for d in packet.documents for p in d.pages}
        self.located = {
            (f.citation.source_file, f.citation.page, f.citation.line, f.citation.json_pointer)
            for d in packet.documents
            for f in d.fields.values()
            if f.citation
        }

    def _cite(self, c) -> Citation | str | None:
        """A finding id or a real citation, else None."""
        if isinstance(c, str):
            return c if _FID.match(c) and c in self.ids else None
        if not isinstance(c, dict):
            return None
        try:
            cit = Citation(**c)
        except (TypeError, ValueError):
            return None
        if cit.line is None and cit.json_pointer is None:
            ok = (cit.source_file, cit.page) in self.pages
        else:
            ok = (cit.source_file, cit.page, cit.line, cit.json_pointer) in self.located
        return cit if ok else None

    def claims(self, audience, drafts: list[DraftClaim], *, client=False):
        kept, flagged = [], []
        for d in drafts:
            cites = [self._cite(c) for c in d.citations]
            if not cites or None in cites:
                reason = "UNCITED" if not d.citations else "INVALID_CITATION"
            elif APPROVAL.search(d.text):
                reason = "APPROVAL_LANGUAGE"
            elif client and not client_safe(d.text):
                reason = "CLIENT_TEXT_LEAK"
            else:
                kept.append(
                    BriefClaim(
                        text=d.text,
                        refs=[c for c in cites if isinstance(c, str)],
                        citations=[c for c in cites if isinstance(c, Citation)],
                    )
                )
                continue
            flagged.append(FlaggedClaim(audience=audience, text=d.text, reason=reason))
        return kept, flagged
