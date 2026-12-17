"""Pure identifier checks: formats and the official GSTIN mod-36 checksum."""

import re

PAN_RX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GSTIN_RX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
UDYAM_RX = re.compile(r"^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$")
STATE_CODES = frozenset(f"{n:02d}" for n in range(1, 39)) | {"97", "99"}
_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# 4th PAN letter -> holder type; the firm letter is what a Partnership Deed implies
ENTITY_CHAR_FIRM = "F"


def gstin_check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        v = _ALPHABET.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _ALPHABET[(36 - total % 36) % 36]


def gstin_format_ok(g: str) -> bool:
    return bool(GSTIN_RX.match(g)) and g[:2] in STATE_CODES


def gstin_checksum_ok(g: str) -> bool:
    return len(g) == 15 and gstin_check_char(g[:14]) == g[14]
