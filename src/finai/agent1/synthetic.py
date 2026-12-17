"""Deterministic stand-in for a real model, for the synthetic packets' JSON layout."""

from pathlib import Path

from finai.agent1.ingest import MISSING, Ingested, resolve_pointer
from finai.agent1.llm import ExtractionResponse, FakeLLMClient, RawField, Scope, Segment

# stem -> [(document type, pointer prefix, {field: pointer})]; {b} is the page base
RECIPES = {
    "gst_certificate": [
        (
            "GST_CERTIFICATE",
            "",
            {
                "legal_name": "/legal_name",
                "trade_name": "/trade_name",
                "gstin": "/gstin",
                "business_address": "/principal_place",
            },
        )
    ],
    "pan_extract": [("PAN", "", {"legal_name": "/holder_name", "pan": "/pan"})],
    "udyam_certificate": [
        (
            "UDYAM",
            "",
            {
                "trade_name": "/enterprise_name",
                "pan": "/pan",
                "udyam_number": "/udyam_number",
                "business_address": "/registered_address",
            },
        )
    ],
    "shop_act_partnership_deed": [
        (
            "SHOP_ACT_LICENCE",
            "/shop_act_licence",
            {
                "issue_date": "/shop_act_licence/valid_from",
                "expiry_date": "/shop_act_licence/valid_to",
            },
        ),
        (
            "PARTNERSHIP_DEED",
            "/partnership_deed",
            {
                "legal_name": "/partnership_deed/firm_name",
                "trade_name": "/partnership_deed/trade_name",
                "business_address": "/partnership_deed/registered_office",
                "authorized_signatories": "/partnership_deed/partners",
            },
        ),
    ],
    "utility_bill": [
        (
            "UTILITY_BILL",
            "",
            {
                "trade_name": "{b}/consumer_name",
                "business_address": "{b}/service_address",
                "issue_date": "{b}/bill_date",
            },
        )
    ],
}


def synthetic_responses(ing: Ingested) -> dict[str, ExtractionResponse]:
    out = {}
    for src, raw in ing.files.items():
        legibility = {p.number: 0.0 if p.unreadable else 1.0 for p in raw.pages}
        segs = []
        for typ, prefix, ptrs in RECIPES.get(Path(src).stem, []) if raw.kind == "json" else []:
            fields = {}
            for name, ptr in ptrs.items():
                ptr = ptr.format(b="/pages/0" if raw.paged else "")
                node = resolve_pointer(raw.root, ptr)
                if node is MISSING:
                    continue
                if name == "authorized_signatories":
                    node = [p["name"] for p in node]
                fields[name] = RawField(node, 1, json_pointer=ptr)
            segs.append(Segment(typ, Scope(pointer_prefix=prefix), fields))
        out[src] = ExtractionResponse(segs or [Segment("UNKNOWN", Scope(), {})], legibility)
    return out


def synthetic_client(ing: Ingested) -> FakeLLMClient:
    return FakeLLMClient(synthetic_responses(ing))
