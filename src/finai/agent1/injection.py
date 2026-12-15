import re

from finai.agent1.constants import INJECTION_PATTERNS


def has_injection(lines: list[str]) -> bool:
    text = re.sub(r"\s+", " ", " ".join(lines)).lower()
    return any(p in text for p in INJECTION_PATTERNS)
