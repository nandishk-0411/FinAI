"""Internal ids must never look like a phone or Aadhaar number to the privacy gate."""

import re
import uuid
from pathlib import Path

from finai import ids
from finai.gates import output_gate

SRC = Path(__file__).resolve().parents[1] / "src" / "finai"


class AllDigits:
    hex = "9876543210" * 4


def test_worst_case_random_ids_pass_the_gate(monkeypatch):
    monkeypatch.setattr(uuid, "uuid4", lambda: AllDigits())
    for value in (ids.opaque_id("asg"), ids.letters_only_id()):
        assert output_gate({"id": value})["id"] == value, value


def test_no_module_builds_ids_from_raw_hex():
    # APP-/PKT-/REQ- take eight characters, too few to read as a ten-digit number.
    raw = re.compile(r"uuid4\(\)\.hex(?!\[:[1-8]\])|token_hex\(")
    allowed = {"ids.py", "memory.py"}
    hits = [
        f"{p.relative_to(SRC)}:{n}"
        for p in SRC.rglob("*.py")
        if p.name not in allowed
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if raw.search(line) and "PD-" not in line
    ]
    assert not hits, hits


def test_invite_codes_never_contain_a_phone_length_digit_run(monkeypatch):
    import secrets

    draws = iter(["9876543210", "9876543abc"])
    monkeypatch.setattr(secrets, "token_hex", lambda n: next(draws))
    assert ids.invite_code() == "PD-9876543ABC"
