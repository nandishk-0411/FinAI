"""Document classification by plain keyword evidence. Ambiguous means "unknown", never a guess."""

import re

# type -> (keywords, weight each). A strong anchor phrase counts double.
RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "gst_certificate": (
        ("gstin", "goods and services tax", "registration certificate", "date of liability"),
        ("certificate of registration", "form gst reg-06"),
    ),
    "pan_card": (
        ("permanent account number", "income tax department"),
        ("pan card", "permanent account number card"),
    ),
    "udyam_registration": (
        ("udyam", "msme", "enterprise name", "type of enterprise", "ministry of micro"),
        ("udyam registration certificate", "udyam registration number"),
    ),
    "tax_invoice": (
        ("invoice no", "invoice number", "invoice date", "hsn", "bill to", "qty", "rate"),
        ("tax invoice",),
    ),
    "bank_statement": (
        ("opening balance", "closing balance", "withdrawal", "deposit", "statement of account"),
        ("account statement", "bank statement"),
    ),
    "shop_act_licence": (
        ("shops and establishment", "shop act", "establishment", "valid to", "licence"),
        ("shops & establishments", "shops and establishments act"),
    ),
    "partnership_deed": (
        ("partners", "partnership", "firm", "profit sharing", "capital contribution"),
        ("partnership deed", "deed of partnership"),
    ),
    "balance_sheet": (
        ("total assets", "total liabilities", "current assets", "reserves"),
        ("balance sheet",),
    ),
    "profit_and_loss": (
        ("net profit", "gross profit", "total income", "total expenses"),
        ("profit and loss", "profit & loss", "income statement"),
    ),
    "incorporation_certificate": (
        ("corporate identity number", "registrar of companies", "incorporated"),
        ("certificate of incorporation",),
    ),
    "itr": (("assessment year", "total income", "acknowledgement"), ("income tax return", "itr-")),
    # restricted: recognised only so it can be handled specially, never read for its number
    "aadhaar": (("aadhaar", "uidai", "unique identification authority"), ("aadhaar card",)),
}
RESTRICTED = frozenset({"aadhaar"})
MIN_SCORE = 2.0  # one stray word is not a document type


def classify(text: str) -> tuple[str, float, list[str]]:
    """Returns (type, confidence 0..1, matched phrases). `unknown` when unclear or tied."""
    low = re.sub(r"\s+", " ", text.lower())
    scored = []
    for kind, (kw, strong) in RULES.items():
        hits = [k for k in kw if k in low] + [s for s in strong if s in low]
        score = sum(1.0 for k in kw if k in low) + sum(2.0 for s in strong if s in low)
        scored.append((score, kind, hits))
    scored.sort(reverse=True)
    top, second = scored[0], scored[1]
    if top[0] < MIN_SCORE or (second[0] > 0 and top[0] < second[0] * 1.5):
        return "unknown", 0.0, top[2]
    conf = min(1.0, top[0] / 6.0)
    return top[1], round(conf, 2), top[2]
