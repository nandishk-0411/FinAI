"""Split files into Documents, then ground every extracted value (ADR-0002)."""

import json
from dataclasses import dataclass, field
from datetime import datetime

from finai.agent1.constants import LEGIBILITY_MIN, MAX_VALUE_LEN
from finai.agent1.ingest import MISSING, Ingested, RawFile, resolve_pointer
from finai.agent1.llm import (
    EXPECTED_FIELDS,
    ExtractionRequest,
    LLMClient,
    RawField,
    RequestPage,
    Scope,
)
from finai.agent1.redact import PageResult, RedactionOutput

DATE_FIELDS = ("issue_date", "expiry_date")
UNREADABLE = "UNREADABLE_NEEDS_RESCAN"


@dataclass
class PageOut:
    page: int
    status: str
    flags: list[str] = field(default_factory=list)


@dataclass
class FieldOut:
    value: str | list[str] | None
    status: str
    citation: dict | None


@dataclass
class DocOut:
    type: str
    source_file: str
    status: str
    pages: list[PageOut]
    fields: dict[str, FieldOut]


def _norm(s: str) -> str:
    return " ".join(s.split()).casefold()


def _iso(s: str) -> str | None:
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None  # numeric non-ISO forms: never guess day vs month or expand 2-digit years


def _redacted_json(raw: RawFile, pages: list[PageResult]):
    """Parse the redacted lines back. Redaction can break JSON (e.g. an unquoted Aadhaar
    number); then None, and every JSON field is UNGROUNDED (fail closed)."""
    try:
        if not raw.paged:
            return json.loads("\n".join(pages[0].lines))
        return {**raw.root, "pages": [json.loads("\n".join(p.lines)) for p in pages]}
    except ValueError:
        return None


def _in_scope(scope: Scope, f: RawField) -> bool:
    if scope.page is not None and f.page != scope.page:
        return False
    if scope.pointer_prefix is not None and f.json_pointer is not None:
        p = scope.pointer_prefix
        if not (p == "" or f.json_pointer == p or f.json_pointer.startswith(p + "/")):
            return False
    if scope.lines is not None and f.line is not None:
        if not scope.lines[0] <= f.line <= scope.lines[1]:
            return False
    return True


def _grounded(f: RawField, raw: RawFile, pages: list[PageResult], jroot) -> bool:
    if not 1 <= f.page <= len(pages):
        return False
    if raw.kind == "json":
        if f.json_pointer is None or f.line is not None or jroot is None:
            return False
        node = resolve_pointer(jroot, f.json_pointer)
        if node is MISSING:
            return False
        text = node if isinstance(node, str) else json.dumps(node, ensure_ascii=False)
    else:
        lines = pages[f.page - 1].lines
        if f.line is None or f.json_pointer is not None or not 1 <= f.line <= len(lines):
            return False
        text = lines[f.line - 1]
    values = f.value if isinstance(f.value, list) else [f.value]
    return all(
        isinstance(v, str) and v and len(v) <= MAX_VALUE_LEN and _norm(v) in _norm(text)
        for v in values
    )


def _cite(src: str, f: RawField) -> dict:
    return {"source_file": src, "page": f.page, "line": f.line, "json_pointer": f.json_pointer}


def _file_docs(src: str, raw: RawFile, pages: list[PageResult], client: LLMClient) -> list[DocOut]:
    request = ExtractionRequest(
        src,
        [
            RequestPage(p.number, [] if p.unreadable else r.lines)
            for p, r in zip(raw.pages, pages, strict=True)
        ],
        EXPECTED_FIELDS,
    )
    resp = client.extract(request)
    # a page with no reported legibility is treated as illegible
    bad0 = {
        p.number
        for p in raw.pages
        if p.unreadable or resp.legibility.get(p.number, 0.0) < LEGIBILITY_MIN
    }
    bad = set(bad0)
    jroot = _redacted_json(raw, pages) if raw.kind == "json" else None

    # pass 1: ground; a grounding failure makes its page unreadable
    plans = []  # (segment, [(name, status, value, rawfield)])
    for seg in resp.segments:
        rows = []
        for name in EXPECTED_FIELDS.get(seg.type, ()):
            f = seg.fields.get(name)
            if f is None or f.value in (None, "", []):
                rows.append((name, "NOT_PRESENT", None, None))
            elif f.page in bad0:
                rows.append((name, "ON_UNREADABLE_PAGE", None, f))
            elif not (_in_scope(seg.scope, f) and _grounded(f, raw, pages, jroot)):
                bad.add(f.page)
                rows.append((name, "UNGROUNDED", None, f))
            elif name in DATE_FIELDS and (iso := _iso(f.value)) is None:
                rows.append((name, "DATE_AS_PRINTED", f.value, f))
            else:
                rows.append((name, "FOUND", iso if name in DATE_FIELDS else f.value, f))
        plans.append((seg, rows))
    if not plans:  # the model returned nothing: keep the file visible
        plans = [(None, [])]

    # pass 2: fields on pages that went bad stay empty
    docs = []
    for seg, rows in plans:
        fields = {}
        for name, st, val, f in rows:
            if st in ("FOUND", "DATE_AS_PRINTED") and f.page in bad:
                st, val = "ON_UNREADABLE_PAGE", None
            fields[name] = FieldOut(
                val, "UNGROUNDED" if st == "DATE_AS_PRINTED" else st, _cite(src, f) if f else None
            )
        scope_page = seg.scope.page if seg else None
        nums = [p.number for p in raw.pages if scope_page in (None, p.number)]
        docs.append(
            DocOut(
                seg.type if seg and seg.type in EXPECTED_FIELDS else "UNKNOWN",
                src,
                "OK",
                [
                    PageOut(n, UNREADABLE if n in bad else "OK", list(pages[n - 1].flags))
                    for n in nums
                ],
                fields,
            )
        )
    return docs


def extract_packet(ing: Ingested, red: RedactionOutput, client: LLMClient) -> list[DocOut]:
    docs: list[DocOut] = []
    for src in sorted(ing.files):
        raw, fr = ing.files[src], red.files[src]
        if fr.status == "REDACTION_FAILED":  # withheld: never sent to the client (ADR-0004)
            pages = [PageOut(p.number, UNREADABLE if p.unreadable else "OK") for p in raw.pages]
            docs.append(DocOut("UNKNOWN", src, "REDACTION_FAILED", pages, {}))
        else:
            docs += _file_docs(src, raw, fr.pages, client)
    return docs
