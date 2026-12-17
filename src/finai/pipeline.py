"""End to end: python -m finai.pipeline <packet_dir> --eval-date YYYY-MM-DD [--out dir]."""

import argparse
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from finai.agent1.cli import NoSupportedFiles, run_agent1
from finai.agent1.ocr_reader import DoclingOcrBackend, OcrBackend
from finai.agent1.schema import SanitizedPacket
from finai.agent1.synthetic import synthetic_client
from finai.agent2.ledger import Ledger
from finai.agent2.registry import MockRegistry, RegistryDataSource
from finai.agent2.verify import verify
from finai.agent3.brief import build_brief
from finai.agent3.llm import BriefLLM
from finai.agent3.models import CaseBrief


@dataclass
class PipelineResult:
    packet: SanitizedPacket
    ledger: Ledger
    brief: CaseBrief


def run_pipeline(
    folder: Path,
    eval_date: date,
    out_dir: Path,
    *,
    ocr: OcrBackend | None = None,
    registry: RegistryDataSource | None = None,
    make_client=synthetic_client,
    brief_llm: BriefLLM | None = None,
) -> PipelineResult:
    packet = run_agent1(folder, make_client, ocr=ocr)
    ledger = verify(packet, eval_date, registry or MockRegistry())
    brief = build_brief(packet, ledger, brief_llm)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, obj in (
        ("sanitized_packet.json", packet),
        ("verification_ledger.json", ledger),
        ("case_brief.json", brief),
    ):
        (out_dir / name).write_bytes((obj.model_dump_json(indent=2) + "\n").encode())
    return PipelineResult(packet, ledger, brief)


def _date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {s}") from None


def main(argv=None, ocr: OcrBackend | None = None, **kw) -> int:
    ap = argparse.ArgumentParser(prog="python -m finai.pipeline")
    ap.add_argument("packet_dir", type=Path)
    ap.add_argument("--eval-date", type=_date, required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if not args.packet_dir.is_dir():
        print(f"error: not a folder: {args.packet_dir}", file=sys.stderr)
        return 2
    out = args.out or Path("out") / args.packet_dir.resolve().name
    if out.resolve().is_relative_to(Path("data").resolve()):
        print("error: refusing to write under data/", file=sys.stderr)
        return 2
    try:
        r = run_pipeline(args.packet_dir, args.eval_date, out, ocr=ocr, **kw)
    except NoSupportedFiles:
        print("error: no supported files", file=sys.stderr)
        return 2
    except Exception as e:  # never print e: it could carry document text
        print(f"error: {type(e).__name__}", file=sys.stderr)
        return 3
    print(f"{r.packet.packet_id} {r.brief.overall} {out}")
    return 0 if r.brief.overall == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(ocr=DoclingOcrBackend()))
