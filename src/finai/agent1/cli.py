"""Pipeline and CLI: read, redact, re-scan, injection scan, extract, ground, validate, write."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

from finai.agent1.extract import extract_packet
from finai.agent1.ingest import Ingested, read_packet
from finai.agent1.ocr_reader import OcrBackend
from finai.agent1.redact import CATEGORIES, Detector, RedactionOutput, detect, redact_packet
from finai.agent1.schema import SanitizedPacket
from finai.agent1.synthetic import synthetic_client


def _log(red: RedactionOutput) -> dict:
    full = lambda counts: {c: counts.get(c, 0) for c in CATEGORIES}  # noqa: E731
    return {
        "counts": red.log["counts"],
        "pre_masked": red.log["pre_masked"],
        "pages": [{**p, "counts": full(p["counts"])} for p in red.log["pages"]],
        "hits": [
            {
                "category": h["category"],
                "citation": {k: h[k] for k in ("source_file", "page", "line")},
            }
            for h in red.log["hits"]
        ],
    }


def build_packet(
    packet_id: str, ing: Ingested, red: RedactionOutput, docs: list
) -> SanitizedPacket:
    parts = {
        "schema_version": "1.0",
        "packet_id": packet_id,
        "documents": [asdict(d) for d in docs],
        "skipped_files": [{"source_file": s, "reason": r} for s, r in sorted(ing.skipped)],
        "redaction_log": _log(red),
    }
    try:  # status is derived by the schema: COMPLETE only if the contents allow it
        return SanitizedPacket(status="COMPLETE", **parts)
    except ValidationError:
        return SanitizedPacket(status="NEEDS_ATTENTION", **parts)


class NoSupportedFiles(Exception):
    pass


_UNREAD = ("UNSUPPORTED_EXTENSION", "OCR_UNAVAILABLE")


def run_agent1(
    folder: Path,
    make_client=synthetic_client,
    detector: Detector = detect,
    ocr: OcrBackend | None = None,
) -> SanitizedPacket:
    """Read, redact, extract. OCR text goes through the same redaction as any other text."""
    ing = read_packet(folder, ocr)
    if not ing.files and all(r in _UNREAD for _, r in ing.skipped):
        raise NoSupportedFiles
    red = redact_packet(ing.lines(), detector=detector)
    docs = extract_packet(ing, red, make_client(ing))
    return build_packet(folder.resolve().name, ing, red, docs)


def main(
    argv=None,
    make_client=synthetic_client,
    detector: Detector = detect,
    ocr: OcrBackend | None = None,
) -> int:
    ap = argparse.ArgumentParser(prog="python -m finai.agent1")
    ap.add_argument("packet_dir", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)  # bad usage exits 2 itself

    folder = args.packet_dir
    if not folder.is_dir():
        print(f"error: not a folder: {folder}", file=sys.stderr)
        return 2
    packet_id = folder.resolve().name
    out_dir = args.out or Path("out") / packet_id
    if out_dir.resolve().is_relative_to(Path("data").resolve()):
        print("error: refusing to write under data/", file=sys.stderr)
        return 2
    try:
        packet = run_agent1(folder, make_client, detector, ocr)
        data = (packet.model_dump_json(indent=2) + "\n").encode()
    except NoSupportedFiles:
        print("error: no supported files", file=sys.stderr)
        return 2
    except Exception as e:  # never print e: it could carry document text
        print(f"error: {type(e).__name__}", file=sys.stderr)
        return 3
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "sanitized_packet.json"
    path.write_bytes(data)
    print(f"{packet_id} {packet.status} {path}")
    return 0 if packet.status == "COMPLETE" else 1
