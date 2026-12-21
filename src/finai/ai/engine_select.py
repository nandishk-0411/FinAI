"""OCR engine selection: language support first, then measured accuracy, quality and cost.

Driven by `docs/ocr-benchmark.json` (written by `python -m finai.eval.ocr_bench`). Without a
benchmark file it uses defaults that follow what the engines support: RapidOCR for English-only
Latin text, Tesseract for Hindi and Gujarati (RapidOCR's bundled models are English/Chinese).
No imports of heavy packages here; the Vercel API never needs this module.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ENGINES = ("rapidocr", "tesseract")
# Languages each engine can read at all (hard constraint, never overridden by scores).
SUPPORTED = {"rapidocr": {"en"}, "tesseract": {"en", "hi", "gu"}}
# Relative cost per page (seconds on CPU, rough prior; replaced by measured wall time if present).
DEFAULT_COST = {"rapidocr": 1.0, "tesseract": 1.2}
QUALITIES = ("good", "fair", "poor")
BENCHMARK_PATH = Path(__file__).resolve().parents[3] / "docs" / "ocr-benchmark.json"


@dataclass(frozen=True)
class EngineChoice:
    engine: str
    reason: str
    candidates: tuple[str, ...]


def load_scores(path: Path | None = None) -> dict:
    """`{"engines": {"rapidocr": {"en": {"good": {"field_acc":..,"seconds":..}}}}}` or {}."""
    p = path or Path(os.environ.get("FINAI_OCR_BENCHMARK", BENCHMARK_PATH))
    try:
        return json.loads(p.read_text("utf-8")).get("selection_scores", {})
    except (OSError, ValueError):
        return {}


def select_engine(
    lang: list[str] | str,
    quality: str = "good",
    measured_scores: dict | None = None,
    available: set[str] | None = None,
    cost_weight: float = 0.02,
) -> EngineChoice:
    """Pick an engine able to read every requested language.

    score = measured field accuracy (if any) - cost_weight * seconds. Ties and missing data fall
    back to the language-driven defaults. `available` restricts to installed engines.
    """
    langs = [lang] if isinstance(lang, str) else list(lang or ["en"])
    if quality not in QUALITIES:
        quality = "fair"
    pool = [e for e in ENGINES if all(lg in SUPPORTED[e] for lg in langs)]
    if available is not None:
        pool = [e for e in pool if e in available]
    if not pool:
        raise ValueError(f"no available engine supports languages {langs}")
    if len(pool) == 1:
        return EngineChoice(pool[0], f"only engine supporting {','.join(langs)}", tuple(pool))
    scores = measured_scores if measured_scores is not None else load_scores()
    key = "+".join(sorted(langs)) if len(langs) > 1 else langs[0]

    def entry(e: str) -> dict | None:
        return (scores.get(e) or {}).get(key, {}).get(quality)

    if all(entry(e) for e in pool):
        ranked = sorted(
            pool,
            key=lambda e: -(
                entry(e)["field_acc"]
                - cost_weight * entry(e).get("seconds", DEFAULT_COST[e])
            ),
        )
        best = ranked[0]
        return EngineChoice(
            best,
            f"measured: field_acc={entry(best)['field_acc']:.2f}, "
            f"{entry(best).get('seconds', 0):.1f}s/page for {key}/{quality}",
            tuple(ranked),
        )
    best = pool[0]  # defaults: RapidOCR first for English-only Latin, else Tesseract
    return EngineChoice(best, "default (no benchmark data for this case)", tuple(pool))
