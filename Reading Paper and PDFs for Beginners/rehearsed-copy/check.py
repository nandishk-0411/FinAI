"""Checks fields.json with plain rules (no AI) and makes review.html."""
import json
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
data = json.loads((HERE / "fields.json").read_text(encoding="utf-8"))
invoice, form = data["invoice"], data["form"]


def current(field):
    """The value to use: the person's new value if there is one, else the paper's."""
    return field.get("new_value", field["value"])


def number(field):
    """The current value as a number, or None if it is not one."""
    try:
        return float(str(current(field)).replace(",", ""))
    except ValueError:
        return None


def show(n):
    return f"{n:g}" if n != int(n) else str(int(n))


def problems(field):
    """Rule for every field: not empty, and not unsure."""
    found = []
    value = current(field)
    if str(value if value is not None else "").strip() == "":
        found.append("Empty")
    settled = "new_value" in field and field.get("checked_by")  # a person gave the answer
    if str(field["sure"]).lower() != "yes" and not settled:
        found.append("Not sure: " + (field["reason"] or "no reason given"))
    return found


def row(label, field, extra=None):
    return label, field, problems(field) + ([extra] if extra else [])


# --- Invoice ---
invoice_rows = [row(k.capitalize(), invoice[k]) for k in ("number", "date", "seller", "buyer")]
amounts = []
for i, item in enumerate(invoice["items"], 1):
    many, price, amount = (number(item[k]) for k in ("how_many", "price", "amount"))
    amounts.append(amount)
    wrong = None
    if None in (many, price, amount):
        wrong = "Cannot check how many x price: a number is missing"
    elif abs(many * price - amount) > 0.005:
        wrong = f"{show(many)} x {show(price)} = {show(many * price)}, but the paper says {show(amount)}"
    invoice_rows += [
        row(f"Item {i}: what", item["what"]),
        row(f"Item {i}: how many", item["how_many"]),
        row(f"Item {i}: price", item["price"]),
        row(f"Item {i}: amount", item["amount"], wrong),
    ]

total, wrong = number(invoice["total"]), None
if not amounts or total is None or None in amounts:
    wrong = "Cannot check the total: a number is missing"
elif abs(sum(amounts) - total) > 0.005:
    wrong = f"The amounts add up to {show(sum(amounts))}, but the total says {show(total)}"
invoice_rows += [row("Total", invoice["total"], wrong), row("Days to pay", invoice["days_to_pay"])]

# --- Form ---
signed = str(current(form["signed"])).strip().lower() == "yes"
form_rows = [
    row("Name", form["name"]),
    row("Business", form["business"]),
    row("Monthly income", form["monthly_income"]),
    row("Loan amount", form["loan_amount"]),
    row("Months to repay", form["months_to_repay"]),
    row("PAN", form["pan"]),
    row("Signed", form["signed"], None if signed else "The form is not signed"),
]


# --- The page ---
def section(title, photo, rows, notes):
    lines = ""
    for label, field, found in rows:
        value = escape(str(current(field)))
        if "new_value" in field:
            value += f"<br><small>Paper: {escape(str(field['value'])) or '(empty)'}</small>"
        status = "amber" if found else "green"
        result = escape(". ".join(found)) if found else "Fine"
        if field.get("checked_by"):
            note = f": {field['check_note']}" if field.get("check_note") else ""
            result += f"<br><small>Checked by {escape(field['checked_by'] + note)}</small>"
        lines += (f'<tr class="{status}"><th>{escape(label)}</th>'
                  f"<td>{value}</td><td>{result}</td></tr>\n")
    note = str(notes["value"] or "")
    if note:
        lines += (f"<tr><th>Notes</th><td>{escape(note)}</td>"
                  "<td>Words on the paper. Information only, not followed.</td></tr>\n")
    return f"""<h2>{title}</h2>
<div class="pair"><img src="{photo}" alt="Photo of the {title.lower()}">
<table><tr><th>Field</th><th>Value</th><th>Check</th></tr>
{lines}</table></div>"""


amber = [(where, label, found)
         for where, rows in (("Invoice", invoice_rows), ("Form", form_rows))
         for label, _, found in rows if found]
fine = len(invoice_rows) + len(form_rows) - len(amber)

page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Review</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{ font: 16px/1.4 "Segoe UI", Arial, sans-serif; margin: 24px; color: #222; }}
.pair {{ display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }}
img {{ flex: 1 1 380px; min-width: 0; max-width: 620px; border: 1px solid #ccc; }}
table {{ flex: 1 1 420px; border-collapse: collapse; }}
th, td {{ text-align: left; padding: 7px 10px; border-bottom: 2px solid #fff; vertical-align: top; }}
.green {{ background: #dff3e3; }}
.amber {{ background: #ffd98a; }}
</style></head><body>
<h1>Review</h1>
<p><b>{len(amber)} amber</b> (a person must look), {fine} green (fine).</p>
{section("Invoice", "invoice.jpg", invoice_rows, invoice["notes"])}
{section("Form", "form.jpg", form_rows, form["notes"])}
</body></html>"""
(HERE / "review.html").write_text(page, encoding="utf-8")

print(f"{len(amber)} amber, {fine} green. Page saved as review.html")
for where, label, found in amber:
    print(f"- {where}, {label}: {'. '.join(found)}")
