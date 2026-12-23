"""Local, offline, fail-closed PII redaction. Logs hold counts and locations, never values."""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from finai.agent1.injection import has_injection

Packet = dict[str, list[list[str]]]  # {source_file: [page: [line, ...]]}
Span = tuple[str, int, int]  # (category, start, end)
Detector = Callable[[str, frozenset[str]], list[Span]]  # (line, business_pans) -> spans

AADHAAR = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")
PHONE = re.compile(r"(?<!\d)(?:\+91|0)?[ -]?\d(?:[ -]?\d){9}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# No boundaries at all: `UTRABCDE1234F` or `ABCDE1234F_copy` must not hide a PAN, so over-masking a
# look-alike token is preferred to leaking. The one exception is the PAN inside a GSTIN (two digits
# before, "1Z5"-style suffix after), which is a business identifier.
PAN = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z](?!(?<=[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z])[1-9A-Z]Z[0-9A-Z])")
GSTIN = re.compile(r"\b\d{2}([A-Z]{5}[0-9]{4}[A-Z])[1-9A-Z]Z[0-9A-Z]\b")
PRE_MASKED = re.compile(r"\[Aadhaar Redacted\]|\[SENSITIVE_ID_TEST_PATTERN\]")

CATEGORIES = ("aadhaar", "phone", "email", "non_business_pan")


def detect(line: str, business_pans: frozenset[str]) -> list[Span]:
    spans: list[Span] = []
    taken = [False] * len(line)  # earlier wins overlaps: email first, aadhaar before phone
    rules = (("email", EMAIL), ("aadhaar", AADHAAR), ("phone", PHONE), ("non_business_pan", PAN))
    for cat, rx in rules:
        for m in rx.finditer(line):
            if cat == "non_business_pan" and m.group() in business_pans:
                continue
            if any(taken[m.start() : m.end()]):
                continue
            taken[m.start() : m.end()] = [True] * (m.end() - m.start())
            spans.append((cat, m.start(), m.end()))
    return sorted(spans, key=lambda s: s[1])


@dataclass
class PageResult:
    lines: list[str]
    flags: list[str] = field(default_factory=list)


@dataclass
class FileResult:
    status: str  # "OK" | "REDACTION_FAILED"
    pages: list[PageResult] | None  # None when withheld


@dataclass
class RedactionOutput:
    files: dict[str, FileResult]
    log: dict


def business_pans(packet: Packet) -> frozenset[str]:
    in_files: Counter[str] = Counter()
    from_gstin: set[str] = set()
    for pages in packet.values():
        text = "\n".join(line for page in pages for line in page)
        from_gstin.update(GSTIN.findall(text))
        in_files.update(set(PAN.findall(text)))
    return frozenset(from_gstin | {p for p, n in in_files.items() if n >= 2})


def _loc(source_file: str, page: int, line: int) -> dict:
    return {"source_file": source_file, "page": page, "line": line}


def redact_packet(
    packet: Packet, *, detector: Detector = detect, rescanner: Detector = detect
) -> RedactionOutput:
    """`detector` masks, `rescanner` re-checks; injectable so tests can break either."""
    keep = business_pans(packet)
    files: dict[str, FileResult] = {}
    totals: Counter[str] = Counter()
    pre_total = 0
    page_logs: list[dict] = []
    hits: list[dict] = []

    for src in sorted(packet):
        file_hits: list[dict] = []
        file_totals: Counter[str] = Counter()
        file_pre = 0
        file_pages: list[dict] = []
        out_pages: list[PageResult] = []
        failed = False
        try:
            for p, lines in enumerate(packet[src], 1):
                counts: Counter[str] = Counter()
                pre = 0
                new_lines: list[str] = []
                for n, line in enumerate(lines, 1):
                    pre_n = len(PRE_MASKED.findall(line))
                    pre += pre_n
                    if pre_n:
                        file_hits.append({"category": "pre_masked", **_loc(src, p, n)})
                    for cat, a, b in reversed(detector(line, keep)):
                        line = f"{line[:a]}[REDACTED:{cat.upper()}]{line[b:]}"
                    for cat, _, _ in detector(lines[n - 1], keep):
                        counts[cat] += 1
                        file_hits.append({"category": cat, **_loc(src, p, n)})
                    for _ in rescanner(line, keep):
                        failed = True
                        file_hits.append({"category": "rescan_hit", **_loc(src, p, n)})
                    new_lines.append(line)
                out_pages.append(PageResult(new_lines))
                file_totals.update(counts)
                file_pre += pre
                file_pages.append(
                    {"source_file": src, "page": p, "counts": dict(counts), "pre_masked": pre}
                )
        except Exception:  # fail closed: any detector crash withholds the file
            failed = True
        hits.extend(file_hits)
        totals.update(file_totals)
        pre_total += file_pre
        page_logs.extend(file_pages)
        if failed:
            files[src] = FileResult("REDACTION_FAILED", None)
            continue
        for page in out_pages:
            if has_injection(page.lines):
                page.flags.append("SUSPECTED_INJECTION")
        files[src] = FileResult("OK", out_pages)

    log = {
        "counts": {c: totals[c] for c in CATEGORIES},
        "pre_masked": pre_total,
        "pages": page_logs,
        "hits": sorted(hits, key=lambda h: (h["source_file"], h["page"], h["line"])),
    }
    return RedactionOutput(files, log)
