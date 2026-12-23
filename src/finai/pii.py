"""One detector for personal identifiers in FREE TEXT (documents, prompts, redaction).

It looks at a normalised copy of the text (compatibility forms, any script's digits, invisible
characters, common OCR confusions inside numbers) and reports spans in the ORIGINAL string.
It deliberately prefers over-masking. It is not for trusted metadata (ids, digests, timestamps):
that must be kept out of free text, never waved through here.
"""

from __future__ import annotations

import re
import unicodedata

_INVISIBLE = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad"}
_CONFUSED = {"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8"}
_SEP = r"[\s.\-\u2010-\u2015]{0,3}"  # what may sit between the digits of one number

# 10+ digits running together: phone, Aadhaar, bank account, with or without prefixes
_NUMBER = re.compile(rf"(?<![0-9])(?:\+\s?)?\(?\+?\d(?:\)?{_SEP}\d){{9,}}(?![0-9])")
_PAN = re.compile(r"(?i)[A-Z015]{5}\s?[0-9OILSB]{4}\s?[A-Z]")
_GSTIN = re.compile(r"(?i)\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_EMAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\s?\.\s?[\w-]+)+")
_VOTER = re.compile(r"(?<![A-Z])[A-Z]{3}\d{7}(?!\d)")
# dates, times and money are blanked before numbers are counted: "2026-12-22 10:15" is not a phone
_NOT_A_NUMBER = re.compile(
    r"(?<!\d)(?:(?:19|20)\d\d-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?"
    r"|\d\d[./-]\d\d[./-](?:19|20)\d\d(?: \d\d:\d\d)?|\d+\.\d{1,2}(?![\d.]))(?!\d)"
)


def _normalise(text: str) -> tuple[str, list[int]]:
    """Returns (copy, index of each copy character in the original)."""
    out, at = [], []
    for i, ch in enumerate(text):
        if ch in _INVISIBLE:
            continue
        digit = unicodedata.digit(ch, None)
        for c in str(digit) if digit is not None else unicodedata.normalize("NFKC", ch):
            out.append(c)
            at.append(i)
    return "".join(out), at


def _unconfuse(s: str) -> str:
    """O, l, I, S, B read as digits, but only inside a token that is mostly digits."""

    def fix(m: re.Match) -> str:
        tok = m.group()
        real = sum(c.isdigit() for c in tok)
        if real < 3 or real * 2 < len(tok):
            return tok
        return "".join(_CONFUSED.get(c, c) for c in tok)

    return re.sub(r"[0-9OoIl|SB]+", fix, s)


def _pan_ok(token: str) -> bool:
    t = re.sub(r"\s", "", token)
    middle = t[5:9]
    head = t[:5]
    return sum(c.isdigit() for c in middle) >= 3 and sum(c.isalpha() for c in head) >= 4


# our own random ids (ids.opaque_id): their hex can look like a PAN, and masking one breaks a link
_OWN_ID = re.compile(r"\b[a-z]{2,10}-[0-9a-f]{6}x[0-9a-f]{6}x[0-9a-f]{6}(?![0-9a-z])")


def sensitive_spans(text: str) -> list[tuple[str, int, int]]:
    norm, at = _normalise(text)
    digits = _unconfuse(norm)
    found: list[tuple[str, int, int]] = []

    own = [m.span() for m in _OWN_ID.finditer(text)]

    def add(cat: str, a: int, b: int) -> None:
        if b > a and not any(x <= at[a] and at[b - 1] < y for x, y in own):
            found.append((cat, at[a], at[b - 1] + 1))

    for m in _GSTIN.finditer(norm):
        add("gstin", *m.span())
    for m in _PAN.finditer(norm):
        inside_gstin = any(c == "gstin" and a <= at[m.start()] < b for c, a, b in found)
        if not inside_gstin and _pan_ok(m.group()):
            add("pan", *m.span())
    blanked = _NOT_A_NUMBER.sub(lambda m: "#" * len(m.group()), digits)  # same length
    for m in _NUMBER.finditer(blanked):
        add("number", *m.span())
    for m in _EMAIL.finditer(norm):
        add("email", *m.span())
    for m in _VOTER.finditer(norm):
        add("voter_id", *m.span())
    return sorted(found, key=lambda s: (s[1], -s[2]))


def mask_spans(text: str, categories: frozenset[str] | None = None) -> str:
    """Replace every detected span with a token naming its kind."""
    spans = [s for s in sensitive_spans(text) if categories is None or s[0] in categories]
    merged: list[list] = []
    for cat, a, b in spans:
        if merged and a < merged[-1][2]:
            merged[-1][2] = max(merged[-1][2], b)
        else:
            merged.append([cat, a, b])
    for cat, a, b in reversed(merged):
        text = text[:a] + f"[{cat.upper()}]" + text[b:]
    return text
