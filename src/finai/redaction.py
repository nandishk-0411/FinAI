"""Default-deny rules for document text that leaves the raw store (masked copies and models).

Looking for sensitive values and painting them out fails open: whatever is not recognised (a name on
its own line, a GSTIN, a date of birth) stays readable. So the rule is the other way round. A word
from a document is shown only if it is form wording, or a figure on a line that is labelled as an
invoice figure. Everything else is hidden.
"""

from __future__ import annotations

import re

from finai.agent1.shield import PERSON_LABEL
from finai.pii import mask_spans, sensitive_spans

HIDDEN = "[HIDDEN]"
_WORDS = """
a account aadhaar address agreement amount an and authority authorised bank bales between bill
birth branch buyer by card certificate cgst clause constitution date day deed department
description details document email enterprise establishment father firm for from goods govt
government gst gstin holder ifsc igst in income india invoice is issued item legal licence license
made mobile msme name no number of on owner partner partners partnership permanent phone pin place
principal profit proprietor qty quantity rate receipt registered registration remarks rent revised
sample services sgst sharing shop signature signatory signed specimen state subtotal supplier
synthetic tax test data the this to total trade type udyam value witness
""".split()
VOCAB = frozenset(_WORDS)
# a figure is shown only on a line that STARTS with one of these labels
_FIGURE_LINE = re.compile(
    r"^\W*(?:sub\s?total|grand total|total(?: amount)?|amount|qty|quantity|rate|cgst|sgst|igst|"
    r"invoice (?:no|number|date))\b",
    re.I,
)
_ITEM_LINE = re.compile(r"^\W*(?:item|description)\b", re.I)
_CORE = re.compile(r"^[\W_]+|[\W_]+$")


def allowed_words(words: list[str]) -> list[bool]:
    """One flag per word of a single printed line."""
    line = " ".join(words)
    figures = bool(_FIGURE_LINE.match(line))
    item = bool(_ITEM_LINE.match(line))
    out = []
    for w in words:
        core = _CORE.sub("", w)
        if not core:
            out.append(True)  # punctuation only
        elif core.lower().rstrip("'s") in VOCAB or core.lower() in VOCAB:
            out.append(True)
        elif sensitive_spans(core):
            out.append(False)
        elif any(c.isdigit() for c in core):
            # at most 9 digits: longer runs are account or phone numbers
            ok = figures and sum(c.isdigit() for c in core) <= 9
            out.append(ok and bool(re.fullmatch(r"(?:INV[-/]?)?[\d.,/\-]+", core, re.I)))
        else:
            out.append(item and core.isascii() and core.isalpha())
    return out


# extracted fields that are invoice figures, safe to show; every other value goes through the rule
FIGURE_FIELDS = frozenset({"invoice_no", "invoice_date", "qty", "rate", "total", "item"})


_MASK_TOKEN = re.compile(r"\[(PAN|GSTIN|AADHAAR|PHONE|EMAIL|NAME|WITHHELD)\]")


def safe_field(name: str | None, value: str) -> str:
    named = mask_spans(value, frozenset({"pan", "gstin"}))
    if _MASK_TOKEN.fullmatch(named.strip()):  # nothing but an identifier: say which kind it was
        return named.strip()
    return value if name in FIGURE_FIELDS and not sensitive_spans(value) else safe_text(value)


_TYPED = r"[^\s\[.?!,;:]+"
_AFTER_LABEL = re.compile(
    rf"(?i){PERSON_LABEL}:[ \t]*((?:\[NAME\][ \t]+)?)({_TYPED}(?:[ \t]+{_TYPED}){{0,3}})"
)


def hide_labelled(text: str) -> str:
    """Typed chat: up to four words after "Owner:" are hidden unless they are everyday words, so a
    name in small letters does not reach a model either."""
    return _AFTER_LABEL.sub(lambda m: f"{m[1]}: {m[2]}{safe_text(m[3])}", text)


def safe_text(text: str) -> str:
    """The same rule for text: hidden words collapse into one marker per run."""
    lines = []
    for line in text.splitlines() or [""]:
        words = line.split()
        out: list[str] = []
        for w, ok in zip(words, allowed_words(words), strict=True):
            if ok:
                out.append(w)
            elif not out or out[-1] != HIDDEN:
                out.append(HIDDEN)
        lines.append(" ".join(out))
    return "\n".join(lines)
