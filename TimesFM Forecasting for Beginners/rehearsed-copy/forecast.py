"""Forecast one column of a csv file with TimesFM 2.5, Google's free forecasting model.

    python forecast.py borrowers.csv yavatmal_cotton --hide 12     hide the last 12 months, forecast them, then compare
    python forecast.py upi.csv upi_payments_million --next 6       forecast the next 6 months

It prints a table and writes result.html, a chart to open in the browser. The numbers stay on this laptop.
"""
import argparse
import csv
import datetime as dt
import json
import re
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
MODEL = "google/timesfm-2.5-200m-pytorch"       # version 2.5: Apache 2.0 licence, also for business use


def read(file, column):
    with open(HERE / file, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if column not in rows[0]:
        raise SystemExit(f"No column called {column}. Columns in {file}: {', '.join(rows[0])}")
    first = next(iter(rows[0]))
    return [r[first] for r in rows], [float(r[column]) for r in rows]


def load():
    import timesfm
    model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(MODEL)
    model.compile(timesfm.ForecastConfig(max_context=512, max_horizon=64, normalize_inputs=True, infer_is_positive=True,
                                         use_continuous_quantile_head=True, force_flip_invariance=True, fix_quantile_crossing=True))
    return model


def forecast(model, past, steps):
    """The expected numbers, and a range that should hold about 8 times in 10."""
    point, quantiles = model.forecast(horizon=steps, inputs=[np.array(past)])
    return [[round(float(v), 1) for v in line] for line in (point[0], quantiles[0][:, 1], quantiles[0][:, 9])]


def odd(real, expected, low, high):
    """Our own rule, in code: outside the range AND more than 20% away."""
    return not low <= real <= high and abs(real - expected) / expected > 0.20


def after(last, steps):
    """Names for the rows after the last one: 2026-12, 2027-01... or the next days. Otherwise +1, +2..."""
    if re.fullmatch(r"\d{4}-\d{2}", last):
        months = int(last[:4]) * 12 + int(last[5:]) - 1
        return [f"{(months + i) // 12}-{(months + i) % 12 + 1:02d}" for i in range(1, steps + 1)]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", last):
        return [(dt.date.fromisoformat(last) + dt.timedelta(days=i)).isoformat() for i in range(1, steps + 1)]
    return [f"+{i}" for i in range(1, steps + 1)]


def write_page(rounds, name):
    page = (HERE / "page.html").read_text(encoding="utf-8")
    data = json.dumps(rounds, ensure_ascii=False).replace("</", "<\\/")
    page = re.sub(r"/\*DATA\*/.*?/\*END\*/", lambda m: f"/*DATA*/{data}/*END*/", page, flags=re.S)
    (HERE / name).write_text(page, encoding="utf-8", newline="\n")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file")
    a.add_argument("column")
    a.add_argument("--hide", type=int, default=0, help="hide this many of the last rows, forecast them, and compare")
    a.add_argument("--next", type=int, default=0, help="forecast this many rows into the future")
    o = a.parse_args()
    steps = o.hide or o.next or 6
    if not 1 <= steps <= 64:
        raise SystemExit("Ask for 1 to 64 steps.")
    when, values = read(o.file, o.column)
    past, real = (values[:-o.hide], values[-o.hide:]) if o.hide else (values, [])
    if len(past) < 24:
        raise SystemExit(f"Only {len(past)} rows to learn the pattern from. Give it at least 24.")
    expected, low, high = forecast(load(), past, steps)
    names = when if real else when + after(when[-1], steps)

    print(f"{'when':>12} {'expected':>10} {'range (8 in 10)':>21}" + (f" {'real':>10}" if real else ""))
    flags = []
    for i in range(steps):
        line = f"{names[len(past) + i]:>12} {expected[i]:>10,.1f} {low[i]:>10,.1f} -{high[i]:>9,.1f}"
        if real:
            flags.append(odd(real[i], expected[i], low[i], high[i]))
            line += f" {real[i]:>10,.1f}" + (f"   LOOK INTO THIS ({(real[i] / expected[i] - 1) * 100:+.0f}%)" if flags[-1] else "")
        print(line)
    write_page([{"title": f"{o.column} ({o.file})", "unit": "", "ask": "TimesFM 2.5, run on this laptop", "when": names, "past": past,
                 "real": real, "expected": expected, "low": low, "high": high, "flags": flags, "show": 60, "done": True}], "result.html")
    print("\nOpen result.html to see the chart.")


if __name__ == "__main__":
    main()
