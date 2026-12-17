"""Read a packet folder's text layer into Pages. Text-only: no OCR."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from finai.agent1.constants import LEGIBILITY_MIN, NON_PRINTABLE_MAX_RATIO
from finai.agent1.ocr_reader import IMAGE_SUFFIXES, OcrBackend, OcrPage, OcrUnavailable

MISSING = object()


@dataclass
class RawPage:
    number: int
    lines: list[str]
    unreadable: bool


@dataclass
class RawFile:
    kind: str  # "json" | "text"
    pages: list[RawPage]
    root: Any = None  # parsed JSON, for pointer lookups
    paged: bool = False  # JSON with a top-level `pages` array


@dataclass
class Ingested:
    files: dict[str, RawFile] = field(default_factory=dict)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (file, reason)

    def lines(self) -> dict[str, list[list[str]]]:
        """Shape expected by redact_packet."""
        return {s: [p.lines for p in f.pages] for s, f in self.files.items()}


def resolve_pointer(node: Any, pointer: str) -> Any:
    """RFC 6901 lookup; MISSING when the path does not exist."""
    if pointer == "":
        return node
    if not pointer.startswith("/"):
        return MISSING
    for part in pointer[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        try:
            node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, IndexError, ValueError, TypeError):
            return MISSING
    return node


def _unreadable(lines: list[str], marked: bool = False) -> bool:
    text = "\n".join(lines)
    if marked or not text.strip():
        return True
    bad = sum(c == "�" or (not c.isprintable() and not c.isspace()) for c in text)
    return bad / len(text) > NON_PRINTABLE_MAX_RATIO


def _dump(obj: Any) -> list[str]:
    return json.dumps(obj, indent=2, ensure_ascii=False).splitlines()


def _marked(obj: Any) -> bool:
    return not obj or (
        isinstance(obj, dict)
        and (obj.get("status") == "UNREADABLE" or ("text" in obj and not obj["text"]))
    )


def _read_txt(f: Path) -> RawFile:
    lines = f.read_text(encoding="utf-8-sig").splitlines()
    return RawFile("text", [RawPage(1, lines, _unreadable(lines))])


def _read_json(f: Path) -> RawFile:
    root = json.loads(f.read_text(encoding="utf-8-sig"))
    pg = root.get("pages") if isinstance(root, dict) else None
    if isinstance(pg, list) and pg and all(isinstance(p, dict) and "page" in p for p in pg):
        if [p["page"] for p in pg] != list(range(1, len(pg) + 1)):
            raise ValueError("page numbers must run 1..n")  # redact_packet numbers by position
        pages = [RawPage(p["page"], _dump(p), _unreadable(_dump(p), _marked(p))) for p in pg]
        return RawFile("json", pages, root, paged=True)
    return RawFile("json", [RawPage(1, _dump(root), _unreadable(_dump(root), _marked(root)))], root)


def _ocr_file(ocr_pages: list[OcrPage]) -> RawFile:
    if not ocr_pages:
        raise ValueError("no pages")
    return RawFile(
        "text",
        [
            RawPage(
                n,
                p.lines,
                _unreadable(p.lines)
                or (p.confidence is not None and p.confidence < LEGIBILITY_MIN),
            )
            for n, p in enumerate(ocr_pages, 1)
        ],
    )


def _read_pdf(f: Path, ocr: OcrBackend | None = None) -> RawFile:
    pages = []
    for n, p in enumerate(PdfReader(f).pages, 1):
        lines = (p.extract_text() or "").splitlines()
        pages.append(RawPage(n, lines, _unreadable(lines)))
    if not pages:
        raise ValueError("no pages")
    # image-only PDF: OCR it if a backend is set; without one the pages stay UNREADABLE
    if ocr is not None and all(not "".join(p.lines).strip() for p in pages):
        try:
            return _ocr_file(ocr.read(f))
        except OcrUnavailable:
            pass
    return RawFile("text", pages)


_READERS = {".txt": _read_txt, ".json": _read_json}


def read_packet(folder: Path, ocr: OcrBackend | None = None) -> Ingested:
    """`ocr=None` keeps the reader text-only: images are then an unsupported extension."""
    out = Ingested()
    for f in sorted(folder.iterdir()):
        if f.name.startswith(".") or not f.is_file():
            continue
        suffix = f.suffix.lower()
        if suffix == ".pdf":
            reader = lambda p: _read_pdf(p, ocr)  # noqa: E731
        elif suffix in IMAGE_SUFFIXES and ocr is not None:
            reader = lambda p: _ocr_file(ocr.read(p))  # noqa: E731
        else:
            reader = _READERS.get(suffix)
        if reader is None:
            out.skipped.append((f.name, "UNSUPPORTED_EXTENSION"))
            continue
        try:
            out.files[f.name] = reader(f)
        except OcrUnavailable:
            out.skipped.append((f.name, "OCR_UNAVAILABLE"))
        except Exception:  # any read or parse failure is UNPARSEABLE, never a crash
            out.skipped.append((f.name, "UNPARSEABLE"))
    return out
