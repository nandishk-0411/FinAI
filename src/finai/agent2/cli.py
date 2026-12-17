"""python -m finai.agent2 <sanitized_packet.json> --eval-date YYYY-MM-DD --out <dir>

Exit: 0 all pass, 1 flags/hard-fail/unverified, 2 bad usage, 3 schema or internal error.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from finai.agent1.schema import SanitizedPacket
from finai.agent2.registry import DEFAULT_REGISTRY, MockRegistry, RegistryDataSource
from finai.agent2.verify import verify


def _date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {s}") from None


def main(argv=None, registry: RegistryDataSource | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m finai.agent2")
    ap.add_argument("packet_json", type=Path)
    ap.add_argument("--eval-date", type=_date, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    args = ap.parse_args(argv)  # bad usage exits 2 itself
    if not args.packet_json.is_file():
        print(f"error: not a file: {args.packet_json}", file=sys.stderr)
        return 2
    if args.out.resolve().is_relative_to(Path("data").resolve()):
        print("error: refusing to write under data/", file=sys.stderr)
        return 2
    try:
        packet = SanitizedPacket.model_validate_json(args.packet_json.read_bytes())
        reg = registry or MockRegistry(args.registry)
        ledger = verify(packet, args.eval_date, reg)
        data = (ledger.model_dump_json(indent=2) + "\n").encode()
    except (ValidationError, ValueError, OSError, KeyError) as e:
        print(f"error: {type(e).__name__}", file=sys.stderr)  # never print e: it may hold text
        return 3
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "verification_ledger.json"
    path.write_bytes(data)
    print(f"{ledger.packet_id} {ledger.overall} {path}")
    return 0 if ledger.overall == "PASS" else 1
