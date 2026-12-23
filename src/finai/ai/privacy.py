"""Privacy shield for everything that may reach a model: pseudonyms, schema-aware masking, egress gate.

Layers (any one failing blocks the request, it never "tries its best"):
1. Typed separation: model-visible evidence is `ModelEvidence`, built only here. Internal metadata
   (hashes, storage paths, document ids) lives in the job/doc rows and has no route into a prompt.
   Evidence ids shown to a model are per-case aliases (E1, E2...), not real ids.
2. Schema: each extracted field name has a policy (name, address, identifier, amount, date, text).
3. Patterns: PAN, GSTIN (embeds a PAN), Aadhaar, passport, voter id, phone, email, bank account,
   labelled date of birth, labelled names.
4. Known entities: exact strings from this case (owner, partners, addresses) are compared locally
   and replaced by stable pseudonyms (PERSON_A, ADDRESS_A).
5. Optional Presidio + custom Indian recognisers (FINAI_PRESIDIO=1).
6. Egress gate: the final payload (keys and values, nested) is re-scanned and compared with every
   known raw value. Any hit, or any non-text object, raises PrivacyBlocked.
Uncertainty always means block and send to a human.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import BaseModel

from finai.agent1.redact import AADHAAR, EMAIL, PAN
from finai.agent1.shield import GSTIN_FULL, LABELED_NAME
from finai.ai.fields import ExtractedField
from finai.pii import mask_spans, sensitive_spans
from finai.redaction import safe_field

PASSPORT = re.compile(r"\b[A-PR-WYa-pr-wy][1-9]\d{6}[1-9]\b|\b[A-Z]\d{7}\b")
VOTER = re.compile(r"\b[A-Z]{3}\d{7}\b")
# Indian mobile: 10 digits starting 6-9, optional +91/0 prefix, spaces or dashes inside
IN_PHONE = re.compile(r"(?<![0-9.])(?:\+91[ -]?|0)?[6-9](?:[ -]?\d){9}(?![0-9])")
BANK_ACCT = re.compile(
    r"(?i)\b(?:a/?c|acct|account)(?:\s*(?:no|number|#))?\.?\s*[:\-]?\s*(\d[\d -]{7,20}\d)"
)
DOB = re.compile(r"(?i)\b(?:dob|date of birth|d\.o\.b\.?)\s*[:\-]?\s*[\w /.-]{6,20}")
ADDRESS_LABEL = re.compile(
    r"(?im)^\s*(?:registered\s+|business\s+|principal\s+)?address\s*[:\-]\s*(.+)$"
)
LONG_B64 = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")

NAME_FIELDS = re.compile(
    r"(?:^|_)(name|owner|proprietor|partner|signatory|director|applicant|holder|father)(?:_|$)"
)
ORG_FIELDS = ("business_name", "legal_name", "trade_name", "firm_name", "supplier", "buyer")
ADDRESS_FIELDS = re.compile(r"address|premises|location")
ID_TOKENS = {
    "pan": "[PAN]",
    "gstin": "[GSTIN]",
    "aadhaar": "[AADHAAR]",
    "passport": "[PASSPORT]",
    "voter_id": "[VOTER_ID]",
    "phone": "[PHONE]",
    "email": "[EMAIL]",
    "bank_account": "[BANK_ACCOUNT]",
    "dob": "[DOB]",
}


class PrivacyBlocked(Exception):
    """Redaction is uncertain or failed. The request must not leave; route to a human."""

    def __init__(self, categories: list[str]):
        super().__init__("privacy gate blocked the request: " + ", ".join(sorted(set(categories))))
        self.categories = sorted(set(categories))  # categories only, never values


class EvidenceItem(BaseModel):
    ref: str  # case-scoped alias such as "E3"
    field: str
    text: str  # already sanitised
    document_type: str = "unknown"
    verification: str = "not_verified"


class ModelEvidence(BaseModel):
    """The only evidence shape a model sees."""

    case_alias: str = "CASE_1"
    items: list[EvidenceItem] = []


@dataclass
class Pseudonymizer:
    """Stable per-case labels: the same real value always maps to the same PERSON_A."""

    prefix_for: dict[str, str] = field(
        default_factory=lambda: {"person": "PERSON", "address": "ADDRESS", "org": "ORG"}
    )
    _map: dict[tuple[str, str], str] = field(default_factory=dict)

    @staticmethod
    def _norm(v: str) -> str:
        return re.sub(r"\s+", " ", v.strip().lower())

    def label(self, category: str, value: str) -> str:
        key = (category, self._norm(value))
        if key not in self._map:
            n = sum(1 for k in self._map if k[0] == category)
            suffix = chr(65 + n % 26) * (n // 26 + 1)
            self._map[key] = f"{self.prefix_for[category]}_{suffix}"
        return self._map[key]

    def export(self) -> dict[str, str]:
        return {f"{c}|{v}": lab for (c, v), lab in self._map.items()}

    @classmethod
    def restore(cls, data: dict[str, str]) -> Pseudonymizer:
        p = cls()
        for k, lab in data.items():
            c, v = k.split("|", 1)
            p._map[(c, v)] = lab
        return p


_presidio_engine = None


def _presidio_analyze(text: str) -> list[tuple[str, int, int]]:
    """Presidio with custom Indian recognisers. Raises PrivacyBlocked when asked for but missing."""
    global _presidio_engine
    try:
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
    except ImportError as e:
        raise PrivacyBlocked(["presidio_unavailable"]) from e
    if _presidio_engine is None:
        eng = AnalyzerEngine(supported_languages=["en"])
        for ent, rx in (
            ("IN_PAN", PAN.pattern),
            ("IN_GSTIN", GSTIN_FULL.pattern),
            ("IN_AADHAAR", AADHAAR.pattern),
            ("IN_PASSPORT", PASSPORT.pattern),
            ("IN_VOTER_ID", VOTER.pattern),
            ("IN_PHONE", IN_PHONE.pattern),
        ):
            eng.registry.add_recognizer(
                PatternRecognizer(
                    ent, patterns=[Pattern(ent.lower(), rx, 0.85)], supported_language="en"
                )
            )
        _presidio_engine = eng
    found = _presidio_engine.analyze(text=text, language="en")
    return [(r.entity_type, r.start, r.end) for r in found if r.score >= 0.5]


@dataclass
class PrivacyGate:
    case_alias: str = "CASE_1"
    pseudonyms: Pseudonymizer = field(default_factory=Pseudonymizer)
    known: list[tuple[str, str]] = field(
        default_factory=list
    )  # (category, raw value) for this case only
    use_presidio: bool = False

    # ---- known entities (exact, local) ----
    def learn(self, category: str, value: str) -> None:
        v = value.strip()
        if len(v) >= 3 and not v.startswith("[") and (category, v) not in self.known:
            self.known.append((category, v))

    def learn_from_fields(self, fields: Iterable[ExtractedField]) -> None:
        for f in fields:
            cat = (
                "address"
                if ADDRESS_FIELDS.search(f.name)
                else "person"
                if NAME_FIELDS.search(f.name)
                else None
            )
            if cat and f.name not in ORG_FIELDS:
                self.learn(cat, f.observed)
            elif f.name in ORG_FIELDS:
                self.learn("org", f.observed)

    # ---- text sanitising ----
    def sanitize_text(self, text: str) -> str:
        t = text
        for cat, raw in sorted(self.known, key=lambda x: -len(x[1])):  # longest first
            t = re.sub(re.escape(raw), self.pseudonyms.label(cat, raw), t, flags=re.I)
        t = LABELED_NAME.sub(
            lambda m: f"{m.group(1)}: {self.pseudonyms.label('person', m.group(2))}", t
        )
        t = ADDRESS_LABEL.sub(
            lambda m: m.group(0).replace(m.group(1), self.pseudonyms.label("address", m.group(1))),
            t,
        )
        for key, rx in (
            ("email", EMAIL),
            ("gstin", GSTIN_FULL),
            ("pan", PAN),
            ("aadhaar", AADHAAR),
            ("voter_id", VOTER),
            ("phone", IN_PHONE),
            ("dob", DOB),
        ):
            t = rx.sub(ID_TOKENS[key], t)
        t = BANK_ACCT.sub(lambda m: m.group(0).replace(m.group(1), ID_TOKENS["bank_account"]), t)
        t = PASSPORT.sub(ID_TOKENS["passport"], t)
        t = mask_spans(t)  # what the exact patterns miss: glued, spaced, lower-case, OCR-mangled
        if self.use_presidio:
            for _, a, b in sorted(_presidio_analyze(t), key=lambda s: -s[1]):
                t = t[:a] + "[REDACTED]" + t[b:]
        return t

    def sanitize_fields(
        self, fields: list[ExtractedField], document_type: str = "unknown"
    ) -> tuple[ModelEvidence, dict[str, str]]:
        """Returns (model-visible evidence, alias->real evidence id). The map never leaves the server."""
        self.learn_from_fields(fields)
        items, aliases = [], {}
        for i, f in enumerate(fields, 1):
            alias = f"E{i}"
            aliases[alias] = f.evidence.evidence_id
            if f.observed.startswith("["):  # masked before storage: two are not "the same"
                shown = f"[{f.name} masked]"
            elif f.name in ID_TOKENS or f.name in ("pan", "gstin", "aadhaar_reference"):
                shown = ID_TOKENS.get(
                    f.name, "[AADHAAR]" if f.name == "aadhaar_reference" else "[ID]"
                )
            elif ADDRESS_FIELDS.search(f.name):
                shown = self.pseudonyms.label("address", f.observed)
            elif NAME_FIELDS.search(f.name) and f.name not in ORG_FIELDS:
                shown = self.pseudonyms.label("person", f.observed)
            elif f.name in ORG_FIELDS:
                shown = self.pseudonyms.label("org", f.observed)
            else:
                shown = self.sanitize_text(safe_field(f.name, f.observed))
            items.append(
                EvidenceItem(
                    ref=alias,
                    field=f.name,
                    text=shown,
                    document_type=document_type,
                    verification=f.verification.value,
                )
            )
        ev = ModelEvidence(case_alias=self.case_alias, items=items)
        self.egress_check(ev.model_dump())
        return ev, aliases

    # ---- the final gate ----
    def egress_check(self, payload) -> None:
        """Raise PrivacyBlocked if the payload could carry personal data. Walks keys and values."""
        hits: list[str] = []
        raws = [(c, r.lower()) for c, r in self.known]

        def scan(s: str) -> None:
            for key, rx in (
                ("aadhaar", AADHAAR),
                ("phone", IN_PHONE),
                ("email", EMAIL),
                ("pan", PAN),
                ("gstin", GSTIN_FULL),
                ("voter_id", VOTER),
                ("passport", PASSPORT),
                ("dob", DOB),
            ):
                if rx.search(s):
                    hits.append(key)
            hits.extend(cat for cat, _, _ in sensitive_spans(s))
            if BANK_ACCT.search(s):
                hits.append("bank_account")
            if LABELED_NAME.search(s):
                hits.append("name")
            if LONG_B64.search(s):
                hits.append("binary_or_image_data")
            low = s.lower()
            hits.extend(f"known_{c}" for c, r in raws if r in low)
            if self.use_presidio and _presidio_analyze(s):
                hits.append("presidio")

        def walk(n) -> None:
            if isinstance(n, dict):
                for k, v in n.items():
                    if not isinstance(k, str):
                        hits.append("non_text_key")
                    else:
                        scan(k)
                    walk(v)
            elif isinstance(n, list | tuple):
                for v in n:
                    walk(v)
            elif isinstance(n, str):
                scan(n)
            elif isinstance(n, int | float | bool) or n is None:
                return
            else:
                hits.append("non_text_object")  # bytes, images, objects: never sent

        walk(payload)
        if hits:
            raise PrivacyBlocked(hits)


def redact_image_regions(img, boxes: list[tuple[float, float, float, float]]):
    """Black out normalised boxes (photo, signature, QR, barcode areas) on a copy of the image."""
    from PIL import ImageDraw

    out = img.copy()
    w, h = out.size
    d = ImageDraw.Draw(out)
    for x0, y0, x1, y1 in boxes:
        d.rectangle([x0 * w, y0 * h, x1 * w, y1 * h], fill="black")
    return out
