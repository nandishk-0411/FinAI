"""Default-deny rules for document text that leaves the raw store (masked copies and models).

Looking for sensitive values and painting them out fails open: whatever is not recognised (a name on
its own line, a GSTIN, a date of birth) stays readable. So the rule is the other way round. A word
from a document is shown only if it is form wording, or a figure on a line that is labelled as an
invoice figure. Everything else is hidden.
"""

from __future__ import annotations

import re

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


_MONEY = re.compile(r"(?:Rs\.?|INR)?(?:\d{1,3}(?:,\d{2,3})+|\d{1,7})\.\d\d", re.I)
_LABELLED = re.compile(r"(?:qty|quantity|rate|amount|total)[:.]\d{1,6}(?:\.\d\d)?", re.I)
_FORM_WORDS = frozenset(
    "balance business closing credit debit hsn opening original particulars period recipient sac "
    "statement supply taxable terms withdrawal deposit".split()
)
_COUNT = re.compile(r"\d{1,4}")
_DATE = re.compile(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}")
_BILL_NO = re.compile(r"[A-Z]{0,5}(?:[/\-]?\d{1,6})(?:[/\-]\d{1,6}){1,3}", re.I)
_DATE_LABEL = re.compile(r"(?:\bdated|\b(?:invoice|bill|due|ack|acknowledgement) date)\W*$", re.I)
_NO_LABEL = re.compile(r"\b(?:invoice|bill) (?:no|number)\W*$", re.I)
_BIRTH = re.compile(r"birth|\bdob\b|\bborn\b|जन्म|જન્મ", re.I)


def officer_words(words: list[str]) -> list[bool]:
    """`allowed_words`, plus the figures an officer needs to follow an invoice. For masked copies
    only: a model never gets more than `allowed_words`. None of these shapes fits a PAN, GSTIN,
    Aadhaar, phone or account number, and a date is shown only right after a label that cannot
    mean a birth date."""
    out = allowed_words(words)
    cores = [_CORE.sub("", w) for w in words]
    birth = bool(_BIRTH.search(" ".join(words)))
    money = [bool(_MONEY.fullmatch(c)) for c in cores]
    for i, core in enumerate(cores):
        if out[i] or not core:
            continue
        before = " ".join(words[max(0, i - 3) : i])
        if money[i] or core.lower() in _FORM_WORDS or _LABELLED.fullmatch(core):
            out[i] = True
        elif _DATE.fullmatch(core):
            out[i] = not birth and bool(_DATE_LABEL.search(before))
        elif _NO_LABEL.search(before) and _BILL_NO.fullmatch(core):
            out[i] = sum(c.isdigit() for c in core) <= 9 and not sensitive_spans(core)
        elif any(money) and _COUNT.fullmatch(core):
            # serial number, HSN code, quantity. Longer runs could be a phone or Aadhaar in pieces
            a = b = i
            while a and _COUNT.fullmatch(cores[a - 1]):
                a -= 1
            while b + 1 < len(cores) and _COUNT.fullmatch(cores[b + 1]):
                b += 1
            out[i] = len("".join(cores[a : b + 1])) <= 7
    return out


# extracted fields that are invoice figures, safe to show; every other value goes through the rule
FIGURE_FIELDS = frozenset({"invoice_no", "invoice_date", "qty", "rate", "total", "item"})


def is_figure(name: str, value: str) -> bool:
    """An extracted value a masked copy may show: an invoice figure, or an amount or non-birth date
    that `officer_words` passes behind this field's own label. Words are never figures, so a name
    made of ordinary words stays private."""
    if name in FIGURE_FIELDS:
        return True
    words = value.split()
    ok = officer_words([*name.split("_"), *words])[-len(words) :] if words else [False]
    return all(ok) and all(any(c.isdigit() for c in w) for w in words)


_MASK_TOKEN = re.compile(r"\[(PAN|GSTIN|AADHAAR|PHONE|EMAIL|NAME|WITHHELD)\]")


def safe_field(name: str | None, value: str) -> str:
    named = mask_spans(value, frozenset({"pan", "gstin"}))
    if _MASK_TOKEN.fullmatch(named.strip()):  # nothing but an identifier: say which kind it was
        return named.strip()
    return value if name in FIGURE_FIELDS and not sensitive_spans(value) else safe_text(value)


# Words people use when they ask about a case. Not names, places or trades: a word that is missing
# here is hidden from the model, which costs a little meaning and never a person's name.
_EVERYDAY = frozenset(
    """
about above accept accepted across action actual add added after again against age ago agree all
allow allowed almost already also although always among amounts another answer any anybody anyone
anything apart application applied apply approval approve approved are around as ask asked asking at
attach attached available away back bad balance be because become been before began behind being
below best better big blurry both box bring brought business busy but buy calculated call called
came can cannot cant cause change changed changes chat check checked checking checks choose clarify
clean clear cleared clearer close closed come comes coming common company compare compared complete
completed concern concerns confirm confirmed consistent contact contain contains copies copy correct
corrected correction could couple cross current customer cut damaged days dear decide decided
decision delay delete detail did didnt differ difference different differs difficult digital
directly disagree discrepancies discrepancy discuss do document documents does doesnt doing done
dont double doubt down draft due during each earlier early easy edit either else empty english
enough error errors especially even ever every everybody everyone everything evidence exact exactly
example except exception expect expected expire expired expires explain explained explanation extra
face fail failed fair false far fast few field fields figure figures file filed files fill final
finally find finding findings fine finish finished first fix fixed flag flagged follow following
form format found free friday from front full further gave general get gets getting give given gives
go goes going gone good got great group guide had half hand handwritten happen happened happening
happens happy hard has have havent having he hello help helped helpful helping her here hers hi
high him his hold home hope hour hours how however i if image important impossible incomplete
incorrect information inside instead into invoices involved isnt issue issues it its itself join
just keep kept kind know known language large last late later latest least leave left less let
letter level like likely line lines list listed little live local long longer look looked looking
looks lost lot low main make makes making manager many match matched matches matching matter maybe
me mean means meant meet mention mentioned message mine minute minutes miss missed missing mistake
mistakes moment monday money month months more morning most move moved much must my myself near need
needed
needs neither never new next nobody none nor normal not note notes nothing notice now numbers
obvious odd off office officer officers often ok okay old once one online only open opened opinion
option or order original other others our out outstanding over own owner page pages paid paper
papers
part partly past pay payment people per percent perhaps period person photo photos phrase picture
pictures plain please point points possible prepare prepared present previous price print printed
problem problems process processed processing progress proof proper properly prove provide provided
put question questions quick quickly quite read readable reader reading reads ready real really
reason reasons receive received recent recently recommend record records reference refuse rejected
related remain remaining remember reminder remove removed repeat replace replaced replacement reply
report reports request requested requests require required requirement requirements resend resolve
resolved respond response result results return review reviewed reviewing reviews right risk rule
rules said same saturday save saved say says scan scanned scans second see seem seems seen send
sending sent separate serious several shall share shared she short should show showed showing shown
shows side sign signed similar simple since single situation size slow small smaller so some
somebody someone something sometimes soon sorry sort speak specific stage standard start started
status stay step steps still stop such suggest suggested suggestion summarise summarize summary
sunday support supported supports sure system take taken takes taking talk team tell than thank
thanks that thats their them then there therefore these they thing things think third those though
three through thursday time times to today together told tomorrow too took total totals towards
tried true try trying tuesday turn two type under understand unclear unless until unverified up
update updated updates upload uploaded uploading us use used useful using usually valid verified
verify version versions very via view visit visits wait waiting want wanted wants warning was wasnt
way we wednesday week weeks welcome well went were what whats when where whether which while who
whole whose why will wish with within without wont word words work worked working works worry would
write written wrong yes yesterday yet you your yours yourself zero
""".split()
)
# our own markers, exactly as we write them: a name in brackets or with a prefix is not one
_MARK = (
    r"\[(?:HIDDEN|PAN|GSTIN|AADHAAR|PHONE|EMAIL|NAME|ID|WITHHELD|REDACTED)\]"
    r"|doc-[0-9a-f]{6}x[0-9a-f]{6}x[0-9a-f]{6}|(?:FILE|CASE)_\d{1,3}|(?:PERSON|ORG|ADDRESS)_[A-Z]"
)
_KEEP = re.compile(rf"{_MARK}|E\d{{1,3}}|\d{{1,6}}(?:[.,]\d{{1,3}})*%?|(?:INV)-?\d{{1,6}}")
_TOKEN = re.compile(rf"(?:{_MARK})(?!\w)|\w+(?:['\u2019.\-,]\w+)*")
_LONG_NUMBER = re.compile(r"\d(?:[\s.\-/,]?\d){8,}|\b\d{1,2}[\s./-]\d{1,2}[\s./-](?:19|20)\d\d\b")
FILENAME = re.compile(r"[\w.\-]+\.(?:pdf|png|jpe?g|webp|tiff?|txt|json|docx?|xlsx?|csv)\b", re.I)


def _known_word(word: str) -> bool:
    w = word.lower().replace("\u2019", "'")
    base = w.removesuffix("'s").replace("'", "")
    return base in _EVERYDAY or base in VOCAB or base.isdigit()


def typed_text(text: str, keep: frozenset[str] = frozenset()) -> str:
    """What a person typed in a chat, for a model. Default deny, like document text: a name needs no
    label, capital letter or known language to stay hidden. `keep` holds filenames that the caller
    replaces with an alias before anything is sent."""

    def show(m: re.Match) -> str:
        t = m[0]
        if _KEEP.fullmatch(t) or t in keep:
            return t
        if any(c.isdigit() for c in t):
            return HIDDEN
        return t if all(_known_word(w) for w in re.split(r"[.\-,]", t)) else HIDDEN

    text = _LONG_NUMBER.sub(HIDDEN, text)  # an account number or a birth date typed in pieces
    # Hindi and Gujarati vowel signs are not word characters: hide such words whole
    text = re.sub(
        r"\S*[\u0300-\uffff]\S*", lambda m: m[0] if m[0].isascii() else _foreign(m[0]), text
    )
    return re.sub(
        rf"{re.escape(HIDDEN)}(?:\s+{re.escape(HIDDEN)})+", HIDDEN, _TOKEN.sub(show, text)
    )


def _walk(obj, fn):
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list | tuple):
        return [_walk(x, fn) for x in obj]
    if isinstance(obj, dict):
        return {k: _walk(v, fn) for k, v in obj.items()}
    return obj


def hide_files(obj) -> tuple[object, dict[str, str]]:
    """A filename often holds a person's name. Each one becomes FILE_1, FILE_2 ... for the model."""
    names: dict[str, str] = {}
    out = _walk(
        obj,
        lambda s: FILENAME.sub(lambda m: names.setdefault(m[0], f"FILE_{len(names) + 1}"), s),
    )
    return out, {alias: name for name, alias in names.items()}


def hide_typed(obj, typed: list[str]):
    """Sentences that a person typed (an officer's reason, for example) inside longer texts."""
    pairs = [(t, typed_text(t)) for t in sorted(set(filter(None, typed)), key=len, reverse=True)]

    def swap(s: str) -> str:
        for raw, shown in pairs:
            s = s.replace(raw, shown)
        return s

    return _walk(obj, swap)


def restore_files(obj, names: dict[str, str]):
    """Puts the real filenames back into the answer. Unknown aliases stay as they are."""
    return _walk(
        obj,
        lambda s: re.sub(r"\bFILE_\d+\b", lambda m: names.get(m[0].upper(), m[0]), s, flags=re.I),
    )


def _foreign(word: str) -> str:
    plain = word.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-"})
    plain = plain.replace("\u2014", " - ").replace("\u2026", "...").replace("\u20b9", "")
    return plain if plain.isascii() else HIDDEN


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
