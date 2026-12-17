"""Monthly turnover forecast seam: TimesFM 2.5 or a labelled baseline."""

import csv
import importlib.util
import json
import os
from pathlib import Path
from typing import Protocol

DATA = Path(__file__).parents[3] / "data" / "synthetic_forecasts"
REVIEW_MONTHS = 6
OUTSIDE_SURPRISE_PCT = 20.0
BASELINE_LABEL = "baseline_fallback — TimesFM 2.5 weights not installed locally"
TIMESFM_LABEL = "TimesFM 2.5"


class TurnoverForecaster(Protocol):
    method: str
    label: str

    def forecast(self, history: list[float], horizon: int) -> list[tuple[float, float, float]]:
        """(expected, lo, hi) per future month; lo/hi are the 10th/90th percentiles (80% band)."""
        ...


def _quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    pos = q * (len(s) - 1)
    i = int(pos)
    return s[i] + (s[min(i + 1, len(s) - 1)] - s[i]) * (pos - i)


class SeasonalNaiveBand:
    """Honest baseline: same month last year times the YoY trend, with an empirical band."""

    method = "baseline_fallback"
    label = BASELINE_LABEL

    def forecast(self, history, horizon):
        n = len(history)
        if n < 24:
            raise ValueError("need at least 24 months of history")
        trend = sum(history[-12:]) / sum(history[-24:-12])
        ratios = [history[t] / (history[t - 12] * trend) for t in range(n - 12, n)]
        lo_r, hi_r = _quantile(ratios, 0.1), _quantile(ratios, 0.9)
        out = []
        for h in range(horizon):
            base = history[n - 12 + (h % 12)] * trend
            out.append((base, base * min(lo_r, 1.0), base * max(hi_r, 1.0)))
        return out


class TimesFMForecaster:
    """TimesFM 2.5 adapter. Never run in tests: needs the ~1.6 GB weights (explicit opt-in)."""

    method = "timesfm_2_5"
    label = TIMESFM_LABEL

    def __init__(self):
        import numpy as np  # lazy: only with the timesfm extra
        import timesfm

        self._np = np
        self._model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(
            "google/timesfm-2.5-200m-pytorch"
        )
        self._model.compile(
            timesfm.ForecastConfig(
                max_context=1024,
                max_horizon=64,
                normalize_inputs=True,
                use_continuous_quantile_head=True,
                fix_quantile_crossing=True,
            )
        )

    def forecast(self, history, horizon):
        point, q = self._model.forecast(
            horizon=horizon, inputs=[self._np.array(history, dtype=float)]
        )
        # q[..., 0] is the mean, 1..9 are the 0.1..0.9 quantiles
        return [(float(point[0][h]), float(q[0][h][1]), float(q[0][h][9])) for h in range(horizon)]


def get_forecaster() -> TurnoverForecaster:
    """TimesFM only when the package is installed AND FINAI_TIMESFM=1 (it downloads weights)."""
    if os.environ.get("FINAI_TIMESFM") == "1" and importlib.util.find_spec("timesfm"):
        return TimesFMForecaster()
    return SeasonalNaiveBand()


def load_series(name: str, data: Path = DATA) -> list[tuple[str, float]]:
    with (data / f"{name}.csv").open(encoding="utf-8") as f:
        return [(r["month"], float(r["gst_sales_inr_lakh"])) for r in csv.DictReader(f)]


def series_name(packet_id: str, data: Path = DATA) -> str | None:
    m = json.loads((data / "mapping.json").read_text(encoding="utf-8"))
    return m.get(packet_id)


def forecast_packet(
    packet_id: str, forecaster: TurnoverForecaster, data: Path = DATA
) -> dict | None:
    name = series_name(packet_id, data)
    if name is None:
        return None
    series = load_series(name, data)
    hist, review = series[:-REVIEW_MONTHS], series[-REVIEW_MONTHS:]
    band = forecaster.forecast([v for _, v in hist], len(review))
    points = [
        {
            "month": m,
            "actual": v,
            "expected": None,
            "lo": None,
            "hi": None,
            "band": None,
            "deviation_pct": None,
            "outside_pct": None,
            "flag": None,
            "phase": "history",
        }
        for m, v in hist
    ]
    for (m, v), (exp, lo, hi) in zip(review, band, strict=True):
        edge = hi if v > hi else lo if v < lo else None
        outside = abs(v - edge) / edge * 100 if edge else 0.0
        flag = (
            None
            if edge is None
            else "SURPRISE"
            if outside > OUTSIDE_SURPRISE_PCT
            else "OUTSIDE_RANGE"
        )
        points.append(
            {
                "month": m,
                "actual": v,
                "expected": round(exp, 1),
                "lo": round(lo, 1),
                "hi": round(hi, 1),
                "band": round(hi - lo, 1),
                "deviation_pct": round((v - exp) / exp * 100, 1),
                "outside_pct": round(outside, 1),
                "flag": flag,
                "phase": "review",
            }
        )
    return {
        "packet_id": packet_id,
        "series": name,
        "unit": "INR lakh (GST-reported sales)",
        "method": forecaster.method,
        "method_label": forecaster.label,
        "band": "80% (10th to 90th percentile)",
        "synthetic": True,
        "points": points,
        "flagged_months": [p["month"] for p in points if p["flag"]],
        "note": "Advisory only. A flagged month is a prompt for the officer to ask a question, "
        "never a verdict, and is not yet part of the Agent 2 ledger.",
    }
