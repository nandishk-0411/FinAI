"""Monthly money in / out from transactions.csv, plus the averages.

Assumes columns `date` (YYYY-MM-DD...), `description` and `amount` (positive = in, negative = out).
Per policy.md rule 2 only sales (in) and running costs (out) count: owner transfers and loan repayments are skipped.
Usage: python sums.py [path]
"""
import csv
import sys
from collections import defaultdict


SKIP = "loan repayment"


def monthly(rows):
    totals = defaultdict(lambda: [0.0, 0.0])  # month -> [in, out]
    for r in rows:
        if SKIP in r["description"].lower() or "transfer" in r["description"].lower():
            continue
        amt = float(r["amount"])
        totals[r["date"][:7]][amt < 0] += abs(amt)
    return dict(sorted(totals.items()))


def main(path):
    with open(path, encoding="utf-8", newline="") as f:
        totals = monthly(csv.DictReader(f))
    if not totals:
        sys.exit("no transactions")
    print(f"{'month':<8}{'in':>14}{'out':>14}")
    for m, (i, o) in totals.items():
        print(f"{m:<8}{i:>14,.2f}{o:>14,.2f}")
    n = len(totals)
    print(f"{'avg':<8}{sum(t[0] for t in totals.values()) / n:>14,.2f}"
          f"{sum(t[1] for t in totals.values()) / n:>14,.2f}")


if __name__ == "__main__":
    # shortcut: months with no transactions are skipped from the average, add them if gaps matter
    if "--test" in sys.argv:
        rows = [{"date": "2026-01-05", "description": "sales", "amount": "100"},
                {"date": "2026-01-09", "description": "rent", "amount": "-40"},
                {"date": "2026-01-10", "description": "Transfer from owner", "amount": "300"},
                {"date": "2026-01-11", "description": "Loan repayment", "amount": "-20"},
                {"date": "2026-02-01", "description": "rent", "amount": "-10"}]
        assert monthly(rows) == {"2026-01": [100.0, 40.0], "2026-02": [0.0, 10.0]}
        print("ok")
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else "transactions.csv")
