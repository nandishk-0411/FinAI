"""Pluggable drafting client. v1 ships the interface and an offline deterministic fake only."""

from dataclasses import dataclass, field
from typing import Protocol

DOC_LABEL = {
    "PAN": "PAN card copy",
    "GST_CERTIFICATE": "GST registration certificate",
    "UDYAM": "Udyam registration certificate",
    "SHOP_ACT_LICENCE": "Shop and Establishment licence",
    "PARTNERSHIP_DEED": "partnership deed",
    "UTILITY_BILL": "recent utility bill",
}
_GST = "The GST number on your GST certificate could not be confirmed. Please upload a current copy of your GST registration certificate."  # noqa: E501
_NAME = "Please make sure your business name is written the same way on all your documents."
GENERIC_ITEM = "Please contact your branch officer about one of your documents."
# rule id -> client wording. No formulas, no internal notes, no values. Missing rule = no client ask.  # noqa: E501
CLIENT_TEXT = {
    "PAN_FORMAT": "The PAN on your PAN copy could not be confirmed. Please upload a clear copy of your PAN card.",  # noqa: E501
    "PAN_CROSS_DOC": "Please check that the PAN shown on your PAN copy and your Udyam certificate is the same.",  # noqa: E501
    "GSTIN_FORMAT": _GST,
    "GSTIN_CHECKSUM": _GST,
    "GSTIN_PAN_MATCH": _GST,
    "UDYAM_FORMAT": "Please check the Udyam number on your Udyam certificate and upload a clear copy.",  # noqa: E501
    "LICENCE_EXPIRY": "Your Shop and Establishment licence appears to be past its validity date. Please upload the renewed licence.",  # noqa: E501
    "REGISTRY_STATUS": "We could not confirm that all your registrations are currently active. Your branch officer will contact you.",  # noqa: E501
    "REGISTRY_LEGAL_NAME": _NAME,
    "REGISTRY_TRADE_NAME": _NAME,
    "NAME_LEGAL": _NAME,
    "NAME_TRADE": _NAME,
    "ADDRESS": "Please make sure your business address is written the same way on all your documents.",  # noqa: E501
    "SIGNATORIES": "Please upload a clear copy of the partnership deed showing all partners.",
}


def client_text(rule_id: str, status: str, details: dict[str, str]) -> str | None:
    if status in ("PASS", "UNVERIFIED_TIMEOUT"):
        return None
    doc = DOC_LABEL.get(details.get("doc", ""), "document")
    if rule_id == "REQUIRED_DOC":
        return f"Please upload your {doc}."
    if rule_id == "REQUIRED_FIELD":
        return f"Some details on your {doc} could not be read. Please upload a clearer copy."
    return CLIENT_TEXT.get(rule_id)


@dataclass(frozen=True)
class FindingView:
    id: str
    rule_id: str
    status: str
    message: str
    details: dict[str, str]


@dataclass(frozen=True)
class BriefRequest:
    packet_id: str
    overall: str
    findings: list[FindingView]  # ledger plus reconciliation; no document text, no values
    rescans: list[tuple[str, int]]  # (source_file, page) the client must re-scan
    withheld: list[str]  # source files that could not be processed


@dataclass(frozen=True)
class DraftClaim:
    text: str
    citations: list[str | dict]  # "F-012" or {"source_file","page","line"|"json_pointer"}


@dataclass(frozen=True)
class BriefDraft:
    officer_claims: list[DraftClaim]
    client_message: str
    client_items: list[DraftClaim]


class BriefLLM(Protocol):
    def draft(self, request: BriefRequest) -> BriefDraft: ...


class DeterministicBriefClient:
    """Offline stand-in: templates only, every claim cites the finding it came from."""

    def draft(self, req: BriefRequest) -> BriefDraft:
        bad = [f for f in req.findings if f.status != "PASS"]
        claims = [
            DraftClaim(
                f"Automated verdict: {req.overall}. {len(bad)} of {len(req.findings)} checks need "
                "attention. This is not an approval; the decision is the officer's.",
                [f.id for f in (bad or req.findings)],
            )
        ]
        claims += [DraftClaim(f"{f.message} [{f.rule_id}]", [f.id]) for f in bad]
        items: dict[str, list[str]] = {}
        for f in bad:
            if (t := client_text(f.rule_id, f.status, f.details)) is not None:
                items.setdefault(t, []).append(f.id)
        out = [DraftClaim(t, ids) for t, ids in items.items()]
        out += [
            DraftClaim(
                f"Please re-scan page {p} of '{src}'. It was too unclear to read.",
                [{"source_file": src, "page": p}],
            )
            for src, p in req.rescans
        ]
        out += [
            DraftClaim(
                f"We could not process '{src}'. Please upload a clearer copy.",
                [{"source_file": src, "page": 1}],
            )
            for src in req.withheld
        ]
        msg = (
            "Thank you for your documents. To continue, we need the following from you:"
            if out
            else "Thank you. Your documents are with the branch team for review."
        )
        return BriefDraft(claims, msg, out)


@dataclass
class FakeBriefClient:
    """Returns a canned draft and records requests, for testing the gates."""

    draft_: BriefDraft
    calls: list[BriefRequest] = field(default_factory=list)

    def draft(self, request: BriefRequest) -> BriefDraft:
        self.calls.append(request)
        return self.draft_
