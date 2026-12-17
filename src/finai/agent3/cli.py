"""python -m finai.agent3 <sanitized_packet.json> <verification_ledger.json> --out <dir>

Exit: 0 overall PASS, 1 anything else, 2 bad usage, 3 schema or internal error.
"""

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from finai.agent1.schema import SanitizedPacket
from finai.agent2.ledger import Ledger
from finai.agent3.brief import build_brief
from finai.agent3.llm import BriefLLM


def main(argv=None, llm: BriefLLM | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m finai.agent3")
    ap.add_argument("packet_json", type=Path)
    ap.add_argument("ledger_json", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    for p in (args.packet_json, args.ledger_json):
        if not p.is_file():
            print(f"error: not a file: {p}", file=sys.stderr)
            return 2
    if args.out.resolve().is_relative_to(Path("data").resolve()):
        print("error: refusing to write under data/", file=sys.stderr)
        return 2
    try:
        packet = SanitizedPacket.model_validate_json(args.packet_json.read_bytes())
        ledger = Ledger.model_validate_json(args.ledger_json.read_bytes())
        brief = build_brief(packet, ledger, llm)
        data = (brief.model_dump_json(indent=2) + "\n").encode()
    except (ValidationError, ValueError, OSError) as e:
        print(f"error: {type(e).__name__}", file=sys.stderr)
        return 3
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "case_brief.json"
    path.write_bytes(data)
    print(f"{brief.packet_id} {brief.overall} {path}")
    return 0 if brief.overall == "PASS" else 1
