"""Redacted excerpt for a citation: only text passed through Agent 1's redactor and re-scan."""

from pathlib import Path

from finai.agent1.ingest import read_packet
from finai.agent1.redact import business_pans, detect, redact_packet
from finai.gates import GateError

CONTEXT = 3


def _locate(lines: list[str], line: int | None, pointer: str | None) -> int:
    if line is not None:
        return min(max(line, 1), len(lines))
    if pointer:
        key = pointer.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
        for i, text in enumerate(lines, 1):
            if text.lstrip().startswith(f'"{key}"'):
                return i
    return 1


def citation_snippet(
    folder: Path, source_file: str, page: int, line: int | None, pointer: str | None
) -> dict:
    root = folder.resolve()
    target = (root / source_file).resolve()
    # strict containment: a bare file name that resolves directly inside the packet folder
    if Path(source_file).name != source_file or target.parent != root or not target.is_file():
        raise GateError("Unknown source file for this packet.")
    ing = read_packet(root)  # text layer only, no OCR
    if source_file not in ing.files:
        raise GateError("No text layer available for this file type.")
    red = redact_packet(ing.lines())
    res = red.files[source_file]
    if res.pages is None:
        raise GateError("This document was withheld: redaction could not be shown complete.")
    if not 1 <= page <= len(res.pages):
        raise GateError("Unknown page.")
    lines = res.pages[page - 1].lines
    at = _locate(lines, line, pointer)
    lo, hi = max(1, at - CONTEXT), min(len(lines), at + CONTEXT)
    excerpt = [{"n": n, "text": lines[n - 1], "cited": n == at} for n in range(lo, hi + 1)]
    keep = business_pans(ing.lines())  # same allowance as the redactor itself
    if any(detect(e["text"], keep) for e in excerpt):
        raise GateError("Excerpt withheld by the re-scan.")
    return {
        "source_file": source_file,
        "page": page,
        "line": at,
        "excerpt": excerpt,
        "note": "Redacted text only; personal identifiers are masked.",
    }
