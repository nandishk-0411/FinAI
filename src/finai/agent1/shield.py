"""Privacy Shield: local masking before anything is saved or handed to another agent or model.

Two layers. Presidio (Indian recognisers, only when `FINAI_PRESIDIO=1` and installed) adds
coverage; the regex gate below is always on and fail-closed: `mask()` re-scans its own output and
raises `ShieldError` if anything identifying is left, so callers withhold instead of leaking.

`strict=False` keeps business identifiers (PAN, GSTIN) that the verification rules need and that
the zero-PII policy (ADR-0012) already allows; `strict=True` masks those too and is what case
memory, chat and every model hand-off use.
"""

import re
from dataclasses import dataclass, field

from finai.agent1.redact import AADHAAR, EMAIL, PAN, PHONE

# "Owner name: Rajesh Kumar", "Proprietor - ...", "Partner 2: ...", "Signatories: A. Rao, V. Shah".
# A name part is a capitalised or all-capitals word or an initial. The next label on the same line
# ends the name ("Partner 1: Vikram Shah Partner 2: ..."), or the second person would stay readable.
_NEXT_LABEL = (
    r"(?!(?i:partners?|proprietors?|owners?|directors?|signator(?:y|ies)|authori[sz]ed|applicants?|"
    r"father|holder|name|pan|gstin?|aadhaar|dob|din|address|date|phone|mobile|email)(?!\w))"
)
_NAME_PART = _NEXT_LABEL + (
    r"(?:[A-Z][a-z][A-Za-z.'\-]*|[A-Z][.'][A-Za-z.'\-]*|[A-Z]{2,}(?!\w)|[A-Z](?=[ \t]+[A-Z]))"
)
_NAME = rf"{_NAME_PART}(?:[ \t]+{_NAME_PART}){{0,3}}"
LABELED_NAME = re.compile(
    r"(?im)\b(owners?(?:'s)?(?:\s+name)?|proprietors?(?:'s)?(?:\s+name)?|partners?(?:\s*\d+)?|"
    r"signator(?:y|ies)|authori[sz]ed\s+signator(?:y|ies)|directors?|applicants?(?:\s+name)?|"
    r"father(?:'s)?\s+name|holder\s+name)\s*[:\-]\s*"
    rf"((?-i:{_NAME}(?:[ \t]*(?:,|&|;|\band\b)[ \t]*{_NAME})*))"
)
GSTIN_FULL = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
TOKENS = {
    "aadhaar": "[AADHAAR]",
    "phone": "[PHONE]",
    "email": "[EMAIL]",
    "pan": "[PAN]",
    "gstin": "[GSTIN]",
    "name": "[NAME]",
}


class ShieldError(ValueError):
    """Something identifying survived masking; the text must be withheld."""


@dataclass
class ShieldResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)


def _presidio(text: str) -> str:
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine
    except ImportError:
        return text
    found = AnalyzerEngine().analyze(
        text=text,
        language="en",
        entities=["PERSON", "IN_PAN", "IN_AADHAAR", "PHONE_NUMBER", "EMAIL_ADDRESS"],
    )
    return AnonymizerEngine().anonymize(text=text, analyzer_results=found).text if found else text


def leaks(text: str, *, strict: bool = True) -> list[str]:
    out = [
        n for n, rx in (("aadhaar", AADHAAR), ("phone", PHONE), ("email", EMAIL)) if rx.search(text)
    ]
    if strict:
        out += [n for n, rx in (("pan", PAN), ("gstin", GSTIN_FULL)) if rx.search(text)]
    if LABELED_NAME.search(text):
        out.append("name")
    return out


def mask(text: str, *, strict: bool = True, presidio: bool = False) -> ShieldResult:
    counts: dict[str, int] = {}

    def sub(cat: str, rx: re.Pattern, s: str, repl=None) -> str:
        s, n = rx.subn(repl or TOKENS[cat], s)
        if n:
            counts[cat] = counts.get(cat, 0) + n
        return s

    text = sub("name", LABELED_NAME, text, lambda m: f"{m.group(1)}: {TOKENS['name']}")
    text = sub("email", EMAIL, text)
    text = sub("aadhaar", AADHAAR, text)
    text = sub("phone", PHONE, text)
    if strict:
        text = sub("gstin", GSTIN_FULL, text)  # before PAN: a GSTIN embeds a PAN
        text = sub("pan", PAN, text)
    else:  # business PANs stay; any PAN-shaped token alone on a person line is handled by agent1
        pass
    if presidio:
        text = _presidio(text)
    if left := leaks(text, strict=strict):
        raise ShieldError(f"masking incomplete ({', '.join(left)})")  # categories only, no value
    return ShieldResult(text, counts)


def assert_clean(text: str, *, strict: bool = True) -> str:
    """Gate for text about to be stored or handed on: raises instead of masking."""
    if left := leaks(text, strict=strict):
        raise ShieldError(f"identifying data present ({', '.join(left)})")
    return text
