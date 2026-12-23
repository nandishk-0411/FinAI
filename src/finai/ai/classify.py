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
        ("pan card", "permanent account number card", "pan extract"),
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
        ("partners", "partner", "partnership", "profit sharing", "capital contribution", "clause"),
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
    "address_proof": (
        (
            "service address",
            "supply address",
            "consumer number",
            "consumer no",
            "units consumed",
            "due date",
            "tenant",
            "landlord",
            "licensor",
            "licensee",
            "monthly rent",
        ),
        ("electricity bill", "rent agreement", "leave and licence agreement", "water bill"),
    ),
    # restricted: recognised only so it can be handled specially, never read for its number
    "aadhaar": (("aadhaar", "uidai", "unique identification authority"), ("aadhaar card",)),
}
# The same documents in Hindi and Gujarati: the printed title and the issuing office. Checked first by
# their own rule, because one official title is already clear evidence (weight 2 each).
INDIC: dict[str, tuple[str, ...]] = {
    "gst_certificate": (
        "वस्तु एवं सेवा कर", "वस्तु और सेवा कर", "माल और सेवा कर", "माल एवं सेवा कर",
        "વસ્તુ અને સેવા કર", "માલ અને સેવા કર",
    ),
    "pan_card": (
        "आयकर विभाग", "स्थायी खाता संख्या", "स्थायी लेखा संख्या",
        "આવકવેરા વિભાગ", "કાયમી ખાતા નંબર",
    ),
    "udyam_registration": ("उद्यम पंजीकरण", "उद्यम रजिस्ट्रेशन", "ઉદ્યમ નોંધણી"),
    "tax_invoice": ("कर चालान", "कर बीजक", "टैक्स इनवॉइस", "કર ભરતિયું", "ટેક્સ ઇન્વોઇસ"),
    "bank_statement": (
        "बैंक विवरण", "बैंक स्टेटमेंट", "प्रारंभिक शेष", "अंतिम शेष",
        "બેંક નિવેદન", "બેંક સ્ટેટમેન્ટ", "પ્રારંભિક બાકી", "અંતિમ બાકી",
    ),
    "partnership_deed": ("साझेदारी विलेख", "भागीदारी विलेख", "ભાગીદારી ખત", "ભાગીદારી દસ્તાવેજ"),
    "shop_act_licence": ("दुकान एवं स्थापना", "दुकान और स्थापना", "દુકાન અને સંસ્થા"),
}  # fmt: skip
RESTRICTED = frozenset({"aadhaar"})
MIN_SCORE = 2.0  # one stray word is not a document type


def classify(text: str) -> tuple[str, float, list[str]]:
    """Returns (type, confidence 0..1, matched phrases). `unknown` when unclear or tied."""
    low = re.sub(r"\s+", " ", text.lower())
    scored = []
    for kind, (kw, strong) in RULES.items():
        # whole words: "partnership" must not count as "partners" too
        weak = [k for k in kw if re.search(rf"\b{re.escape(k)}\b", low)]
        titles = [s for s in (*strong, *INDIC.get(kind, ())) if s in low]
        hits = weak + titles
        score = len(weak) + 2.0 * len(titles)
        scored.append((score, kind, hits))
    scored.sort(reverse=True)
    top, second = scored[0], scored[1]
    if top[0] < MIN_SCORE or (second[0] > 0 and top[0] < second[0] * 1.5):
        return "unknown", 0.0, top[2]
    conf = min(1.0, top[0] / 6.0)
    return top[1], round(conf, 2), top[2]
