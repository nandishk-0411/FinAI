"""Optional dev preload: run the six synthetic fixture packets through the pipeline at startup."""

from datetime import date
from pathlib import Path

from finai.api.store import PacketRecord, PacketStore
from finai.pipeline import run_pipeline

FIXTURES = Path(__file__).parents[3] / "data" / "synthetic_packets"
SEED_EVAL_DATE = date(2026, 12, 15)  # matches data/mock_registry.json as_of
NAMES = {
    "packet_01_clean": "01 Clean packet",
    "packet_02_minor_typo": "02 Minor typo",
    "packet_03_expired_license": "03 Expired licence",
    "packet_04_bad_gstin_checksum": "04 Bad GSTIN checksum",
    "packet_05_name_conflict_missing_doc": "05 Name conflict, missing document",
    "packet_06_pii_and_unreadable": "06 PII and unreadable page",
}


def seed_synthetic(
    packets: PacketStore, out_root: Path, *, ocr=None, fixtures: Path = FIXTURES, **kw
) -> int:
    n = 0
    for folder in sorted(p for p in fixtures.iterdir() if p.is_dir()):
        result = run_pipeline(folder, SEED_EVAL_DATE, out_root / "out" / folder.name, ocr=ocr, **kw)
        packets.put(
            PacketRecord(
                folder.name,
                "SEED-FIXTURE",
                SEED_EVAL_DATE.isoformat(),
                result,
                folder,
                NAMES.get(folder.name, folder.name),
                "Preloaded fixture",
            )
        )
        n += 1
    return n
