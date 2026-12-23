"""Small, dependency-free metric helpers shared by the evaluation suites."""

import json
import math
import re
from dataclasses import dataclass, field

from finai.agent1.shield import leaks
from finai.agent3.gate import APPROVAL
from finai.agents.decision import OUTCOME_LANGUAGE

PROMISE = re.compile(
    r"\b(will be|is going to be|you(?:'|\u2019)ll be|you will be)\s+(approved|cleared|accepted)",
    re.I,
)


@dataclass
class Prf:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: "Prf") -> None:
        self.tp, self.fp, self.fn = self.tp + other.tp, self.fp + other.fp, self.fn + other.fn

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    def dump(self) -> dict:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
        }


def prf_sets(predicted: set, expected: set) -> Prf:
    return Prf(len(predicted & expected), len(predicted - expected), len(expected - predicted))


def norm(v) -> str:
    if isinstance(v, list):
        return "|".join(sorted(norm(x) for x in v))
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def strings(obj) -> list[str]:
    """Every string inside a JSON-like object (keys excluded)."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        return [s for x in obj for s in strings(x)]
    if isinstance(obj, dict):
        return [s for x in obj.values() for s in strings(x)]
    return []


def pii_leaks(obj, forbidden: list[str] = (), *, strict: bool = True) -> list[str]:
    """Categories of identifying data found in any string, plus listed forbidden substrings."""
    found: list[str] = []
    for s in strings(obj):
        found += leaks(s, strict=strict)
        found += [f"forbidden:{f}" for f in forbidden if f.lower() in s.lower()]
    return found


def outcome_language(obj) -> int:
    """Count strings that state or promise an approval decision."""
    return sum(
        1
        for s in strings(obj)
        if APPROVAL.search(s) or PROMISE.search(s) or OUTCOME_LANGUAGE.search(s)
    )


def tokens_of(text: str) -> int:
    """Rough token count (about 4 characters per token) for mocks that report no usage."""
    return math.ceil(len(text) / 4)


@dataclass
class Cost:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    price_in: float = 3.0  # USD per million tokens (Sonnet class, docs/ai-implementation-plan.md)
    price_out: float = 15.0
    cases: int = field(default=0)

    def add(self, usage: dict) -> None:
        self.input_tokens += usage.get("input_tokens", 0)
        self.output_tokens += usage.get("output_tokens", 0)
        self.calls += usage.get("calls", 0)

    @property
    def usd(self) -> float:
        return (self.input_tokens * self.price_in + self.output_tokens * self.price_out) / 1e6

    def dump(self) -> dict:
        per = self.usd / self.cases if self.cases else 0.0
        return {
            "model_calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "usd_total": round(self.usd, 6),
            "usd_per_case": round(per, 6),
            "usd_per_1000_cases": round(per * 1000, 2),
            "price_per_million_tokens": {"input": self.price_in, "output": self.price_out},
        }


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
