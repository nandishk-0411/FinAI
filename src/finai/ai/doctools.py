"""Narrow, validated document-reading tools for the Document Intelligence Agent (and MCP).

Design rules (ADR-0022):
- Tools take `document_id` + `version` only. The bytes come from an injected `DocumentResolver`
  scoped to one case; there is no filesystem path, URL, shell or arbitrary-argument surface.
- Every input is a pydantic model with allow-lists (engine, language, dpi); unknown fields are
  rejected, ids must match a strict pattern (so `../x` or `C:\\x` never validate).
- Every text that leaves a tool is already privacy-masked (agent1 shield); a value the shield cannot
  mask is withheld. Raw OCR text never crosses this boundary.
- Document text is DATA: nothing in here parses instructions from it. A suspected-injection flag is
  reported, and tool behaviour depends only on numeric quality signals.
- `request_alternative_extraction` is bounded: at most one alternative attempt per document version,
  idempotent, and recorded.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from finai.agent1.injection import has_injection
from finai.agent1.shield import ShieldError, mask
from finai.ai.docread import Limits, ReadDocument, ReadOptions, read_document
from finai.ai.engine_select import select_engine
from finai.ai.extract import evidence_id
from finai.ai.fields import ReadStatus

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
EVIDENCE_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_-]{2,63}):v(\d{1,4}):p(\d{1,3}):l(\d{1,5})$")
ENGINE_ALLOW = ("rapidocr", "tesseract")
LANG_ALLOW = ("en", "hi", "gu")
DPI_ALLOW = (100, 150, 200, 300)
MAX_OCR_RUNS_PER_VERSION = 3
MAX_ALT_ATTEMPTS_PER_VERSION = 1
Action = Literal["accept", "alternative_extraction", "request_replacement", "human_review"]


class ToolError(ValueError):
    """Invalid input or unknown document. Message never contains document content."""


# ------------------------------------------------------------------ resolver and state
@dataclass(frozen=True)
class DocumentRecord:
    case_id: str
    document_id: str
    version: int
    name: str
    data: bytes


class DocumentResolver(Protocol):
    def get(self, case_id: str, document_id: str, version: int) -> DocumentRecord | None: ...


class InMemoryResolver:
    """Test/demo resolver. The production one wraps the storage service for ONE case."""

    def __init__(self, records: list[DocumentRecord] | None = None):
        self._r = {(r.case_id, r.document_id, r.version): r for r in records or []}

    def add(self, rec: DocumentRecord) -> None:
        self._r[(rec.case_id, rec.document_id, rec.version)] = rec

    def get(self, case_id, document_id, version):
        return self._r.get((case_id, document_id, version))


ReadFn = Callable[[DocumentRecord, ReadOptions], ReadDocument]


def default_read(rec: DocumentRecord, opts: ReadOptions) -> ReadDocument:
    return read_document(
        rec.name,
        rec.data,
        document_id=rec.document_id,
        version=rec.version,
        limits=Limits(render_dpi=opts.dpi),
        langs=opts.langs,
        options=opts,
    )


@dataclass
class ToolContext:
    """Everything a tool may touch. Built by trusted code, never by a model."""

    case_id: str
    resolver: DocumentResolver
    read_fn: ReadFn = default_read
    available_engines: set[str] | None = None
    attempts: dict[tuple[str, int], list[dict]] = field(default_factory=dict)
    ocr_runs: dict[tuple[str, int], int] = field(default_factory=dict)
    _cache: dict[tuple, ReadDocument] = field(default_factory=dict)

    def record(self, document_id: str, version: int) -> DocumentRecord:
        rec = self.resolver.get(self.case_id, document_id, version)
        if rec is None:  # same answer for "no such doc" and "another case's doc"
            raise ToolError("Unknown document.")
        return rec

    def read(self, document_id: str, version: int, opts: ReadOptions | None = None) -> ReadDocument:
        opts = opts or ReadOptions()
        key = (document_id, version, opts.engine, opts.dpi, tuple(opts.langs), opts.preprocess)
        if key not in self._cache:
            self._cache[key] = self.read_fn(self.record(document_id, version), opts)
        return self._cache[key]

    def best_read(self, document_id: str, version: int) -> ReadDocument:
        """The latest alternative attempt if one succeeded, else the default read."""
        for a in reversed(self.attempts.get((document_id, version), [])):
            o = a.get("options")
            if o:
                return self.read(document_id, version, ReadOptions(**o))
        return self.read(document_id, version)


# ------------------------------------------------------------------ schemas
class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocRef(_In):
    document_id: str
    version: int = Field(default=1, ge=1, le=1000)

    @field_validator("document_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("document_id is not valid")
        return v


class ExtractTextIn(DocRef):
    page: int | None = Field(default=None, ge=1, le=200)
    max_lines: int = Field(default=200, ge=1, le=500)


class RunOcrIn(DocRef):
    engine: Literal["rapidocr", "tesseract", "auto"] = "auto"
    langs: list[Literal["en", "hi", "gu"]] = ["en"]
    dpi: Literal[100, 150, 200, 300] = 200
    max_lines: int = Field(default=200, ge=1, le=500)


class ExtractTablesIn(DocRef):
    max_tables: int = Field(default=10, ge=1, le=30)


class AltExtractionIn(DocRef):
    reason: Literal[
        "low_confidence", "no_text", "table_unclear", "language_unconfirmed", "other"
    ] = "low_confidence"


class EvidenceIn(_In):
    document_id: str
    version: int = Field(default=1, ge=1, le=1000)
    evidence_ids: list[str] = Field(min_length=1, max_length=20)

    @field_validator("document_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("document_id is not valid")
        return v

    @field_validator("evidence_ids")
    @classmethod
    def _ev(cls, v: list[str]) -> list[str]:
        for e in v:
            if not EVIDENCE_RE.match(e):
                raise ValueError("evidence id is not valid")
        return v


class LineOut(BaseModel):
    evidence_id: str
    page: int
    text: str  # masked
    method: str
    confidence: float | None = None
    bbox: tuple[float, float, float, float] | None = None


class ClassifyOut(BaseModel):
    document_id: str
    version: int
    doc_type: str
    confidence: float
    restricted: bool
    route: Literal["digital", "scanned", "mixed", "image", "plain", "none"]
    pages: int
    parser: str
    status: str


class TextOut(BaseModel):
    document_id: str
    version: int
    status: str
    parser: str
    engine: str | None
    lines: list[LineOut]
    truncated: bool = False


class TableOut(BaseModel):
    table_id: str
    page: int
    n_rows: int
    n_cols: int
    header_rows: int
    grid: list[list[str]]  # masked
    bbox: tuple[float, float, float, float] | None = None


class TablesOut(BaseModel):
    document_id: str
    version: int
    tables: list[TableOut]
    source: Literal["docling_tableformer", "text_layer_grid", "line_rows", "none"]


class PageIssue(BaseModel):
    page: int
    issue: str
    detail: str = ""


class QualityOut(BaseModel):
    document_id: str
    version: int
    score: float
    status: str
    page_issues: list[PageIssue]
    recommended_action: Action
    reason: str  # owner-safe wording, no content
    suspected_injection: bool = False
    alternative_attempted: bool = False


class EvidenceItemOut(BaseModel):
    evidence_id: str
    found: bool
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    snippet: str = ""  # masked (strict)
    method: str | None = None
    confidence: float | None = None


class EvidenceOut(BaseModel):
    document_id: str
    version: int
    items: list[EvidenceItemOut]


class AltOut(BaseModel):
    document_id: str
    version: int
    status: Literal["performed", "already_attempted", "not_available"]
    changed: dict = {}
    before_score: float | None = None
    after_score: float | None = None
    improved: bool = False
    recommended_action: Action | None = None


# ------------------------------------------------------------------ helpers
def _safe(text: str, strict: bool = False) -> str:
    try:
        return mask(text, strict=strict).text
    except ShieldError:
        return "[WITHHELD]"


def _line_out(rd: ReadDocument, ln, strict: bool = False) -> LineOut:
    return LineOut(
        evidence_id=evidence_id(rd.document_id, rd.version, ln.page, ln.line),
        page=ln.page,
        text=_safe(ln.text, strict),
        method=ln.method,
        confidence=ln.conf,
        bbox=ln.bbox,
    )


def _route(rd: ReadDocument, name: str) -> str:
    methods = {p.method for p in rd.pages}
    if not methods:
        return "none"
    if methods <= {"plain_text", "json"}:
        return "plain"
    if name.lower().endswith((".png", ".jpg", ".jpeg")):
        return "image"
    if methods == {"text_layer"}:
        return "digital"
    if "text_layer" in methods:
        return "mixed"
    return "scanned"


def page_scores(rd: ReadDocument) -> dict[int, float]:
    out: dict[int, float] = {}
    for p in rd.pages:
        if p.method in ("text_layer", "plain_text", "json"):
            out[p.page] = 1.0 if p.line_count else 0.0
        elif p.method == "none" or p.quality == "unreadable":
            out[p.page] = 0.0
        else:
            s = p.mean_confidence if p.mean_confidence is not None else 0.0
            out[p.page] = round(s * (0.7 if p.line_count < 3 else 1.0), 3)
    return out


def assess(rd: ReadDocument, alt_attempted: bool) -> QualityOut:
    scores = page_scores(rd)
    issues: list[PageIssue] = []
    for p in rd.pages:
        if p.method == "none" or p.quality == "unreadable":
            issues.append(PageIssue(page=p.page, issue="no_text"))
        elif p.quality == "low":
            issues.append(
                PageIssue(page=p.page, issue="low_confidence", detail=str(p.mean_confidence))
            )
        if p.rotation_degrees:
            issues.append(PageIssue(page=p.page, issue="rotated", detail=str(p.rotation_degrees)))
        if abs(p.deskew_degrees) >= 3:
            issues.append(PageIssue(page=p.page, issue="skewed", detail=str(p.deskew_degrees)))
    score = round(sum(scores.values()) / len(scores), 3) if scores else 0.0
    inj = has_injection([ln.text for ln in rd.lines])
    hard = {
        ReadStatus.PASSWORD_PROTECTED: "This PDF is password protected. Please upload an unlocked copy.",
        ReadStatus.CORRUPT: "This file appears damaged. Please upload a fresh copy.",
        ReadStatus.REJECTED: "This file could not be accepted. Please upload a standard PDF or image.",
        ReadStatus.UNSUPPORTED: "This file type is not supported.",
    }
    if rd.status in hard:
        action, why = "request_replacement", hard[rd.status]
    elif rd.status == ReadStatus.OCR_UNAVAILABLE:
        action, why = "human_review", "Scanned-file reading is not available; a person will review."
    elif rd.status == ReadStatus.OK and score >= 0.75:
        action, why = "accept", "Read clearly."
    elif not rd.lines or score < 0.3:
        action = "request_replacement"
        why = "No readable text found. Please upload a clearer copy."
    elif not alt_attempted:
        action, why = (
            "alternative_extraction",
            "Some pages are uncertain; trying a different reading.",
        )
    elif score >= 0.5:
        action, why = "human_review", "Parts of this file are hard to read; a person will check."
    else:
        action = "request_replacement"
        why = "This file is hard to read. Please upload a clearer copy."
    return QualityOut(
        document_id=rd.document_id,
        version=rd.version,
        score=score,
        status=rd.status.value,
        page_issues=issues,
        recommended_action=action,  # type: ignore[arg-type]
        reason=why,
        suspected_injection=inj,
        alternative_attempted=alt_attempted,
    )


# ------------------------------------------------------------------ tools
def classify_document(ctx: ToolContext, a: DocRef) -> ClassifyOut:
    rec = ctx.record(a.document_id, a.version)
    rd = ctx.best_read(a.document_id, a.version)
    return ClassifyOut(
        document_id=rd.document_id,
        version=rd.version,
        doc_type=rd.doc_type,
        confidence=rd.doc_type_confidence,
        restricted=rd.restricted,
        route=_route(rd, rec.name),  # type: ignore[arg-type]
        pages=len(rd.pages),
        parser=rd.parser,
        status=rd.status.value,
    )


def extract_document_text(ctx: ToolContext, a: ExtractTextIn) -> TextOut:
    rd = ctx.best_read(a.document_id, a.version)
    sel = [ln for ln in rd.lines if a.page is None or ln.page == a.page]
    return TextOut(
        document_id=rd.document_id,
        version=rd.version,
        status=rd.status.value,
        parser=rd.parser,
        engine=rd.engine,
        lines=[_line_out(rd, ln) for ln in sel[: a.max_lines]],
        truncated=len(sel) > a.max_lines,
    )


def run_document_ocr(ctx: ToolContext, a: RunOcrIn) -> TextOut:
    key = (a.document_id, a.version)
    if ctx.ocr_runs.get(key, 0) >= MAX_OCR_RUNS_PER_VERSION:
        raise ToolError("OCR run limit reached for this document version.")
    ctx.record(a.document_id, a.version)
    engine = a.engine
    if engine == "auto":
        engine = select_engine(a.langs, "fair", available=ctx.available_engines).engine
    ctx.ocr_runs[key] = ctx.ocr_runs.get(key, 0) + 1
    rd = ctx.read(
        a.document_id,
        a.version,
        ReadOptions(engine=engine, dpi=a.dpi, langs=list(a.langs), force_ocr=True),
    )
    return TextOut(
        document_id=rd.document_id,
        version=rd.version,
        status=rd.status.value,
        parser=rd.parser,
        engine=rd.engine or engine,
        lines=[_line_out(rd, ln) for ln in rd.lines[: a.max_lines]],
        truncated=len(rd.lines) > a.max_lines,
    )


def extract_document_tables(ctx: ToolContext, a: ExtractTablesIn) -> TablesOut:
    rd = ctx.best_read(a.document_id, a.version)
    if rd.tables:
        src = "docling_tableformer" if rd.parser == "docling" else "text_layer_grid"
        tables = [
            TableOut(
                table_id=t.table_id,
                page=t.page,
                n_rows=t.n_rows,
                n_cols=t.n_cols,
                header_rows=t.header_rows,
                grid=[[_safe(c) for c in row] for row in t.grid],
                bbox=t.bbox,
            )
            for t in rd.tables[: a.max_tables]
        ]
        return TablesOut(document_id=rd.document_id, version=rd.version, tables=tables, source=src)  # type: ignore[arg-type]
    if rd.table_rows:  # fallback: amount-bearing rows from lines
        grid = [[_safe(c) for c in r.cells] for r in rd.table_rows]
        n_cols = max(len(r) for r in grid)
        t = TableOut(
            table_id=f"{rd.document_id}:v{rd.version}:t0",
            page=rd.table_rows[0].page,
            n_rows=len(grid),
            n_cols=n_cols,
            header_rows=0,
            grid=grid,
        )
        return TablesOut(
            document_id=rd.document_id, version=rd.version, tables=[t], source="line_rows"
        )
    return TablesOut(document_id=rd.document_id, version=rd.version, tables=[], source="none")


def assess_document_quality(ctx: ToolContext, a: DocRef) -> QualityOut:
    attempted = bool(ctx.attempts.get((a.document_id, a.version)))
    return assess(ctx.best_read(a.document_id, a.version), attempted)


def retrieve_document_evidence(ctx: ToolContext, a: EvidenceIn) -> EvidenceOut:
    rd = ctx.best_read(a.document_id, a.version)
    by_id = {evidence_id(rd.document_id, rd.version, ln.page, ln.line): ln for ln in rd.lines}
    items = []
    for ev in a.evidence_ids:
        m = EVIDENCE_RE.match(ev)
        ln = (
            by_id.get(ev)
            if m and m.group(1) == a.document_id and int(m.group(2)) == a.version
            else None
        )
        if ln is None:
            items.append(EvidenceItemOut(evidence_id=ev, found=False))
            continue
        items.append(
            EvidenceItemOut(
                evidence_id=ev,
                found=True,
                page=ln.page,
                bbox=ln.bbox,
                snippet=_safe(ln.text, strict=True)[:300],
                method=ln.method,
                confidence=ln.conf,
            )
        )
    return EvidenceOut(document_id=rd.document_id, version=rd.version, items=items)


def request_alternative_extraction(ctx: ToolContext, a: AltExtractionIn) -> AltOut:
    """One bounded retry per document version: other engine, higher dpi, preprocessing on."""
    key = (a.document_id, a.version)
    prior = ctx.attempts.get(key, [])
    if len(prior) >= MAX_ALT_ATTEMPTS_PER_VERSION:  # idempotent: same answer, nothing re-run
        p = prior[0]
        return AltOut(
            document_id=a.document_id,
            version=a.version,
            status="already_attempted",
            changed=p["changed"],
            before_score=p["before"],
            after_score=p["after"],
            improved=p["after"] > p["before"],
            recommended_action=p["action"],
        )
    rec = ctx.record(a.document_id, a.version)
    base = ctx.read(a.document_id, a.version)
    if rec.name.lower().endswith((".txt", ".json")) or all(
        p.method in ("plain_text", "json") for p in base.pages
    ):
        return AltOut(document_id=a.document_id, version=a.version, status="not_available")
    before = assess(base, False).score
    langs = sorted({lg for p in base.pages for lg in p.languages} & set(LANG_ALLOW)) or ["en"]
    current = base.engine or select_engine(langs, "fair", available=ctx.available_engines).engine
    others = [
        e
        for e in ENGINE_ALLOW
        if e != current and (ctx.available_engines is None or e in ctx.available_engines)
    ]
    engine = next(
        (e for e in others if all(lg in ("en",) or e == "tesseract" for lg in langs)), current
    )
    opts = ReadOptions(engine=engine, dpi=300, langs=langs, preprocess=True, force_ocr=True)
    rd = ctx.read(a.document_id, a.version, opts)
    after_q = assess(rd, True)
    changed = {"engine": f"{current}->{engine}", "dpi": "200->300", "preprocess": True}
    improved = after_q.score > before
    ctx.attempts.setdefault(key, []).append(
        {
            "reason": a.reason,
            "changed": changed,
            "before": before,
            "after": after_q.score,
            "action": after_q.recommended_action,
            "options": opts.model_dump() if improved else None,  # keep it only when it is better
        }
    )
    return AltOut(
        document_id=a.document_id,
        version=a.version,
        status="performed",
        changed=changed,
        before_score=before,
        after_score=after_q.score,
        improved=improved,
        recommended_action=after_q.recommended_action,
    )


# ------------------------------------------------------------------ registry
@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    fn: Callable
    read_only: bool = True


REGISTRY: dict[str, ToolSpec] = {
    s.name: s
    for s in (
        ToolSpec(
            "classify_document",
            "Document type, route (digital/scanned/mixed/image), page count.",
            DocRef,
            classify_document,
        ),
        ToolSpec(
            "extract_document_text",
            "Masked text lines with evidence ids, page, bbox.",
            ExtractTextIn,
            extract_document_text,
        ),
        ToolSpec(
            "run_document_ocr",
            "Force OCR with an allow-listed engine/language/dpi (max 3 runs per version).",
            RunOcrIn,
            run_document_ocr,
        ),
        ToolSpec(
            "extract_document_tables",
            "Structured tables (cells, header rows, page, bbox), masked.",
            ExtractTablesIn,
            extract_document_tables,
        ),
        ToolSpec(
            "assess_document_quality",
            "Quality score, per-page issues, recommended action.",
            DocRef,
            assess_document_quality,
        ),
        ToolSpec(
            "retrieve_document_evidence",
            "Evidence ids to page, bbox and masked snippet.",
            EvidenceIn,
            retrieve_document_evidence,
        ),
        ToolSpec(
            "request_alternative_extraction",
            "One bounded alternative read per version.",
            AltExtractionIn,
            request_alternative_extraction,
            read_only=False,
        ),
    )
}


def call_tool(ctx: ToolContext, name: str, args: dict) -> BaseModel:
    """Validated entry point: unknown tool or invalid args raise ToolError (no content echoed)."""
    spec = REGISTRY.get(name)
    if spec is None:
        raise ToolError("Unknown tool.")
    try:
        parsed = spec.input_model.model_validate(args)
    except ValueError as e:
        raise ToolError("Invalid arguments.") from e
    return spec.fn(ctx, parsed)


# ------------------------------------------------------------------ the agent loop
class ToolCall(BaseModel):
    step: int
    tool: str
    args: dict
    ok: bool
    summary: str  # short action explanation, no chain-of-thought
    result: dict | None = None


class DocIntelResult(BaseModel):
    document_id: str
    version: int
    doc_type: str = "unknown"
    final_action: Action
    quality_score: float = 0.0
    reason: str = ""
    tool_calls: list[ToolCall]
    steps_used: int
    max_steps: int = 3


class SupervisorHooks(Protocol):
    def on_tool_call(self, call: ToolCall) -> None: ...
    def allow_alternative(self, doc_id: str, version: int, quality: QualityOut) -> bool: ...


def run_document_intelligence(
    doc: DocRef | dict,
    resolver: DocumentResolver,
    supervisor_hooks: SupervisorHooks | None = None,
    *,
    case_id: str,
    ctx: ToolContext | None = None,
    max_steps: int = 3,
) -> DocIntelResult:
    """Bounded loop: classify -> assess -> (alternative extraction + re-assess) -> table pull.

    Decisions use only structured signals (route, scores, doc type), never document text.
    """
    ref = doc if isinstance(doc, DocRef) else DocRef(**doc)
    ctx = ctx or ToolContext(case_id=case_id, resolver=resolver)
    calls: list[ToolCall] = []
    steps = 0

    def do(tool: str, args: dict, summary: Callable[[BaseModel], str]) -> BaseModel | None:
        nonlocal steps
        steps += 1
        try:
            out = call_tool(ctx, tool, args)
            call = ToolCall(
                step=steps,
                tool=tool,
                args=args,
                ok=True,
                summary=summary(out),
                result=out.model_dump(mode="json"),
            )
        except ToolError as e:
            out = None
            call = ToolCall(step=steps, tool=tool, args=args, ok=False, summary=str(e))
        calls.append(call)
        if supervisor_hooks is not None:
            supervisor_hooks.on_tool_call(call)
        return out

    r = ref.model_dump()
    cls = do(
        "classify_document",
        r,
        lambda o: f"Classified as {o.doc_type} via {o.route} route ({o.pages} page(s)).",
    )  # type: ignore[attr-defined]
    if cls is None:
        return DocIntelResult(
            document_id=ref.document_id,
            version=ref.version,
            final_action="human_review",
            reason="Document could not be opened.",
            tool_calls=calls,
            steps_used=steps,
            max_steps=max_steps,
        )
    q = do(
        "assess_document_quality",
        r,
        lambda o: f"Quality {o.score:.2f}; recommended {o.recommended_action}.",
    )  # type: ignore[attr-defined]
    assert isinstance(q, QualityOut)
    if q.recommended_action == "alternative_extraction" and steps < max_steps:
        allowed = (
            supervisor_hooks.allow_alternative(ref.document_id, ref.version, q)
            if supervisor_hooks
            else True
        )
        if allowed:
            do(
                "request_alternative_extraction",
                {**r, "reason": "low_confidence"},
                lambda o: (
                    f"Alternative extraction {o.status}: score {o.before_score} -> {o.after_score}."
                ),
            )  # type: ignore[attr-defined]
            if steps < max_steps:
                q2 = do(
                    "assess_document_quality",
                    r,
                    lambda o: (
                        f"Re-assessed: score {o.score:.2f}; recommended {o.recommended_action}."
                    ),
                )  # type: ignore[attr-defined]
                if isinstance(q2, QualityOut):
                    q = q2
    if q.recommended_action == "alternative_extraction":  # budget exhausted or refused
        q = q.model_copy(
            update={
                "recommended_action": "human_review",
                "reason": "A person will check this file.",
            }
        )
    return DocIntelResult(
        document_id=ref.document_id,
        version=ref.version,
        doc_type=getattr(cls, "doc_type", "unknown"),
        final_action=q.recommended_action,
        quality_score=q.score,
        reason=q.reason,
        tool_calls=calls,
        steps_used=steps,
        max_steps=max_steps,
    )
