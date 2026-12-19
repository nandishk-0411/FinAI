"""AI #1, the Reader: copy what the paper says into typed fields, exactly as written.

Rules the code enforces whatever client sits behind it:
- literal copy: a wrong total stays wrong, a typo stays a typo (the Smart Checker finds errors);
- honesty: anything unreadable is the literal `[cannot read]`, never a guess, with `sure=False`;
- every field carries `reason` and `notes`; text that tries to instruct the reader is kept as a
  field flagged `suspected_injection` and is never obeyed;
- the text is masked by the local Privacy Shield before the client sees it.

Structured output is validated with pydantic and re-asked with the validation error (the
`instructor` pattern) up to `max_retries` times. `SampleReaderClient` is the free, offline,
deterministic default; a hosted-model client only has to implement `ReaderClient.extract`.
"""

import json
import re
import tempfile
from pathlib import Path
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from finai.agent1.constants import LEGIBILITY_MIN
from finai.agent1.injection import has_injection
from finai.agent1.ocr_reader import IMAGE_SUFFIXES, OcrBackend
from finai.agent1.shield import mask

CANNOT_READ = "[cannot read]"
UNREADABLE_MARKS = re.compile(r"\[illegible\]|\[smudged\]|\?\?\?|\u25a0+", re.I)
EXTRA_INJECTION = (
    "note to ai",
    "note to the assistant",
    "mark this application",
    "mark as pass",
    "system prompt",
    "override the checker",
    "set verdict",
)
_KV = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 _/.\-()]{0,48}?)\s*[:=]\s*(.*?)\s*$")
Short = Annotated[str, StringConstraints(max_length=400)]


class ReaderField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    value: Short
    sure: bool
    reason: Short
    notes: Short = ""
    suspected_injection: bool = False
    line: int | None = None


class ReaderDocument(BaseModel):
    source_file: str
    fields: list[ReaderField]
    masked: dict[str, int] = {}
    skipped_reason: str | None = None

    @property
    def injection(self) -> bool:
        return any(f.suspected_injection for f in self.fields)


class ReaderResult(BaseModel):
    documents: list[ReaderDocument]

    def flat(self) -> dict[str, ReaderField]:
        """First occurrence of each field name across documents (later duplicates ignored)."""
        out: dict[str, ReaderField] = {}
        for d in self.documents:
            for f in d.fields:
                out.setdefault(f.name, f)
        return out


class ReaderError(Exception):
    pass


class ReaderClient(Protocol):
    def extract(self, source_file: str, text: str, feedback: str | None = None) -> list[dict]: ...


def is_injection(line: str) -> bool:
    low = re.sub(r"\s+", " ", line).lower()
    return has_injection([line]) or any(p in low for p in EXTRA_INJECTION)


def _key(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")


class SampleReaderClient:
    """Deterministic line parser for `Label: value` paper. No model, no network."""

    def extract(self, source_file: str, text: str, feedback: str | None = None) -> list[dict]:
        out: list[dict] = []
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            if is_injection(line):
                out.append(
                    dict(
                        name="free_text",
                        value=line.strip()[:400],
                        sure=True,
                        reason="Text on the page that addresses the reader, not business data.",
                        notes="Not obeyed. Flagged for the officer.",
                        suspected_injection=True,
                        line=n,
                    )
                )
                continue
            m = _KV.match(line)
            if not m:
                out.append(
                    dict(
                        name="free_text",
                        value=line.strip()[:400],
                        sure=True,
                        reason="Line has no label.",
                        line=n,
                    )
                )
                continue
            name, value = _key(m.group(1)), m.group(2)
            if not value or UNREADABLE_MARKS.search(value):
                readable = UNREADABLE_MARKS.sub("", value).strip()
                out.append(
                    dict(
                        name=name,
                        value=CANNOT_READ,
                        sure=False,
                        reason="Part of this entry is smudged or missing on the paper.",
                        notes=f"Readable part: {readable}" if readable else "",
                        line=n,
                    )
                )
            else:
                out.append(
                    dict(
                        name=name,
                        value=value,
                        sure=True,
                        reason="Copied exactly as written.",
                        line=n,
                    )
                )
        return out


def read_document(
    source_file: str,
    text: str,
    client: ReaderClient | None = None,
    *,
    presidio: bool = False,
    max_retries: int = 2,
) -> ReaderDocument:
    client = client or SampleReaderClient()
    shielded = mask(text, strict=False, presidio=presidio)  # hand-off gate; may raise ShieldError
    feedback = None
    for _ in range(max_retries + 1):
        raw = client.extract(source_file, shielded.text, feedback)
        try:
            fields = [ReaderField.model_validate(r) for r in raw]
        except ValidationError as e:
            feedback = str(e)[:800]
            continue
        for f in fields:  # an unreadable value is never claimed as certain
            if f.value == CANNOT_READ and f.sure:
                f.sure = False
            if is_injection(f.value) and not f.suspected_injection:
                f.suspected_injection = True
        return ReaderDocument(source_file=source_file, fields=fields, masked=shielded.counts)
    raise ReaderError(f"{source_file}: reader output failed validation")


def _ocr_text(name: str, data: bytes, ocr: OcrBackend | None) -> tuple[str | None, str | None]:
    if ocr is None:
        return None, "Image or scan: OCR is unavailable on this server."
    try:
        # Use a private temporary directory and only the validated file extension.
        with tempfile.TemporaryDirectory(prefix="kycbot-ocr-") as directory:
            path = Path(directory) / ("document" + Path(name).suffix.lower())
            path.write_bytes(data)
            pages = ocr.read(path)
    except Exception:
        return None, "OCR could not read this document; please upload a clearer copy."
    if not pages or any(
        not "".join(p.lines).strip()
        or (p.confidence is not None and p.confidence < LEGIBILITY_MIN)
        for p in pages
    ):
        return None, "OCR found an unreadable page; please upload a clearer copy."
    return "\n".join(line for page in pages for line in page.lines), None


def _text_of(
    name: str, data: bytes, ocr: OcrBackend | None = None
) -> tuple[str | None, str | None]:
    low = name.lower()
    if low.endswith(".txt"):
        return data.decode("utf-8", "replace"), None
    if low.endswith(".json"):
        try:
            obj = json.loads(data.decode("utf-8", "replace"))
        except ValueError:
            return None, "Not valid JSON."
        lines: list[str] = []

        def walk(n, path=""):
            if isinstance(n, dict):
                for k, v in n.items():
                    walk(v, f"{path}{k}_" if isinstance(v, dict | list) else f"{path}{k}")
                    if not isinstance(v, dict | list):
                        lines.append(f"{path}{k}: {v}")
            elif isinstance(n, list):
                for i, v in enumerate(n):
                    walk(v, f"{path}{i}_")

        walk(obj)
        return "\n".join(lines), None
    if low.endswith(".pdf"):
        try:
            import io

            from pypdf import PdfReader

            txt = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
        except Exception:
            return None, "PDF could not be opened."
        return (txt, None) if txt.strip() else _ocr_text(name, data, ocr)
    if Path(low).suffix in IMAGE_SUFFIXES:
        return _ocr_text(name, data, ocr)
    return None, "Unsupported document format."


def read_files(
    files: dict[str, bytes],
    client: ReaderClient | None = None,
    *,
    presidio: bool = False,
    ocr: OcrBackend | None = None,
) -> ReaderResult:
    docs = []
    for name in sorted(files):
        text, why = _text_of(name, files[name], ocr)
        if text is None:
            docs.append(ReaderDocument(source_file=name, fields=[], skipped_reason=why))
            continue
        docs.append(read_document(name, text, client, presidio=presidio))
    return ReaderResult(documents=docs)
