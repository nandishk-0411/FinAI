"""Make a fresh set of SYNTHETIC KYC documents as image-only scans, with random names and figures.

    python scripts/make_demo_documents.py [out_dir] [--seed N]

Every run differs, so nothing can be tuned to particular examples. Nothing here is a real person,
business or identifier. The first invoice has a wrong total and a smudged GSTIN; the second is its
corrected replacement.
"""

import argparse
import random
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from finai.agent2.identifiers import gstin_check_char

FIRST = ["Asha", "Vikram", "Neha", "Rohan", "Kavya", "Imran", "Divya", "Harsh"]
LAST = ["Mehta", "Iyer", "Shah", "Das", "Nair", "Khan", "Patel", "Rao"]
PLACE = ["Riverside", "Hilltop", "Meadow", "Cedar", "Sunrise", "Northgate", "Lotus", "Harbour"]
TRADE = ["Foods", "Textiles", "Hardware", "Stationers", "Pumps", "Ceramics"]
ITEMS = ["Steel rods 12mm", "Cotton bales", "Ceramic tiles", "Copper wire", "Paper reams"]


def scan(lines: list[str], path: Path) -> None:
    img = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except OSError:
        font = ImageFont.load_default(size=34)
    y = 120
    for line in (w for ln in lines for w in textwrap.wrap(ln, 62) or [""]):
        draw.text((110, y), line, fill=(25, 25, 25), font=font)
        y += 62
    img.save(path, resolution=150)


def make(out: Path, seed: int | None = None) -> dict:
    r = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    business = f"{r.choice(PLACE)} Sample {r.choice(TRADE)}"
    owner, partner = (f"{r.choice(FIRST)} {r.choice(LAST)}" for _ in range(2))
    pan = f"SYNTF{r.randrange(1000, 9999)}R"
    body = f"29{pan}1Z"
    gstin = body + gstin_check_char(body)
    qty, rate = r.randrange(10, 90), r.choice([250, 400, 750, 1250])
    supplier, item = f"{r.choice(PLACE)} Sample Traders", r.choice(ITEMS)
    number = f"INV-{r.randrange(100, 999)}"
    invoice = [
        "TAX INVOICE",
        f"Invoice No: {number}",
        "Invoice Date: 12/10/2026",
        f"Supplier: {supplier}",
        f"Buyer: {business}",
        f"Item: {item}",
        f"Qty: {qty}",
        f"Rate: {rate}",
    ]
    scan(
        invoice + [f"Total: {qty * rate + 1000}", f"GSTIN: {gstin[:-1]}[illegible]"],
        out / "invoice_with_problems.png",
    )
    scan(invoice + [f"Total: {qty * rate}", f"GSTIN: {gstin}"], out / "invoice_corrected.png")
    scan(
        [
            "PARTNERSHIP DEED",
            f"Firm Name: {business}",
            f"Partner 1: {owner}",
            f"Partner 2: {partner}",
            f"PAN: {pan}",
            "Profit sharing: equal between the partners.",
            "Clause 9: No partner may sign any loan document alone.",
        ],
        out / "partnership_deed.pdf",
    )
    return {"business": business, "files": sorted(p.name for p in out.iterdir())}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out", nargs="?", default="demo_documents")
    a.add_argument("--seed", type=int)
    args = a.parse_args()
    print(make(Path(args.out), args.seed))
