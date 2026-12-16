"""Instructor only: run TimesFM once on four examples and write beat-the-machine.html, which then needs no internet."""
import numpy as np

from forecast import forecast, load, odd, read, write_page


def lazy_month(past, steps):                    # last year's same month, plus last year's growth
    growth = sum(past[-12:]) / sum(past[-24:-12])
    return [v * growth for v in past[-12:]][:steps]


GAMES = [
    dict(tab="1  UPI payments", file="upi.csv", column="upi_payments_million", hide=12, show=44, lazy=lazy_month,
         lazyName="Lazy guess (last year + growth)", title="UPI payments in India, million a month",
         ask="Real figures from NPCI. The machine was built in 2025: it has never seen the last twelve months.",
         story="Every month landed inside its range. Nobody had told it what UPI is."),
    dict(tab="2  A cotton trader", file="borrowers.csv", column="yavatmal_cotton", hide=12, show=60, lazy=lazy_month,
         lazyName="Lazy guess (last year + growth)", title="Yavatmal Cotton Traders: monthly sales, Rs lakh",
         ask="Made-up borrower. Draw what you expect this year, if business goes on as usual.",
         story="Two months are far above anything the past explains, both at the end of a quarter. That is a question to ask, not a proof."),
    dict(tab="3  A cash machine", file="atm.csv", column="cash_taken_rs_thousand", hide=14, show=62, lazy=lambda p, n: list(np.resize(p[-7:], n)),
         lazyName="Lazy guess (last week again)", title="One cash machine: cash taken out each day, Rs thousand",
         ask="Made-up bank branch. It is the night of 30 November. How much cash will people take?",
         story="It missed the 1st and the 2nd: salary days. It sees only numbers, never a calendar. A person has to add that."),
    dict(tab="4  A share price", file="coin_share.csv", column="price", hide=30, show=120, zoom=True, lazy=lambda p, n: [p[-1]] * n,
         lazyName="Lazy guess (today's price)", title="A share price: what comes next?",
         ask="Made up: every day we tossed a coin, up or down.",
         story="A nearly flat line and a range that grows. It is telling you: I do not know. Nobody can forecast a coin."),
]

if __name__ == "__main__":
    model, rounds = load(), []
    for g in GAMES:
        when, values = read(g["file"], g["column"])
        past, real = values[:-g["hide"]], values[-g["hide"]:]
        expected, low, high = forecast(model, past, g["hide"])
        flags = [odd(*x) for x in zip(real, expected, low, high)] if g["column"] == "yavatmal_cotton" else []
        rounds.append({k: g[k] for k in ("tab", "title", "ask", "story", "lazyName", "show")} |
                      {"zoom": g.get("zoom", False), "when": when, "past": past, "real": real, "expected": expected, "low": low,
                       "high": high, "flags": flags, "lazy": [round(float(v), 1) for v in g["lazy"](past, g["hide"])]})
    write_page(rounds, "beat-the-machine.html")
    print("Wrote beat-the-machine.html with", len(rounds), "rounds.")
