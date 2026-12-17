"""Check fields.json and write review.html. Usage: python check.py [fields.json invoice.jpg form.jpg]"""
import base64, html, json, sys

fj, inv_img, form_img = (sys.argv[1:] + ["fields.json", "invoice.jpg", "form.jpg"][len(sys.argv) - 1:])[:3]
d = json.load(open(fj))

def num(f):
    try: return float(f["value"])
    except (TypeError, ValueError): return None

def base(label, f):  # green unless empty or unsure
    v = f["value"]
    if v in ("", None): return (label, "", "amber", "empty")
    if f["sure"] != "yes": return (label, v, "amber", f["reason"] or "marked unsure")
    return (label, v, "green", "")

def invoice_rows(inv):
    rows = [base(k, inv[k]) for k in ("number", "date", "seller", "buyer")]
    amounts = []
    for i, it in enumerate(inv["items"], 1):
        h, p, a = (num(it[k]) for k in ("how_many", "price", "amount"))
        amounts.append(a)
        for k in ("what", "how_many", "price", "amount"):
            r = base(f"item {i} {k}", it[k])
            rows.append(r)
        if None in (h, p, a): rows.append((f"item {i} how many x price = amount", "", "amber", "a number is missing or not readable"))
        elif h * p != a: rows.append((f"item {i} how many x price = amount", f"{h:g} x {p:g} = {h*p:g}, paper says {a:g}", "amber", "does not multiply out"))
        else: rows.append((f"item {i} how many x price = amount", f"{h:g} x {p:g} = {a:g}", "green", ""))
    rows.append(base("total", inv["total"]))
    t = num(inv["total"])
    if None in amounts or t is None: rows.append(("amounts add up to total", "", "amber", "a number is missing or not readable"))
    elif sum(amounts) != t: rows.append(("amounts add up to total", f"amounts add to {sum(amounts):g}, total says {t:g}", "amber", "does not add up"))
    else: rows.append(("amounts add up to total", f"{sum(amounts):g}", "green", ""))
    rows.append(base("days to pay", inv["days_to_pay"]))
    return rows

def form_rows(fm):
    rows = [base(k, fm[k]) for k in ("name", "business", "monthly_income", "loan_amount", "months_to_repay", "PAN")]
    s = base("signed", fm["signed"])
    if s[2] == "green" and fm["signed"]["value"] != "yes": s = ("signed", fm["signed"]["value"], "amber", fm["signed"]["reason"] or "form is not signed")
    return rows + [s]

def page(title, img, rows, notes):
    b64 = base64.b64encode(open(img, "rb").read()).decode()
    e = html.escape
    tr = "".join(f'<tr class="{s}"><td>{e(l)}</td><td>{e(str(v))}</td><td>{"OK" if s=="green" else "LOOK"}</td><td>{e(r)}</td></tr>' for l, v, s, r in rows)
    return (f'<h2>{title}</h2><div class="pair"><img src="data:image/jpeg;base64,{b64}"><div>'
            f'<table><tr><th>field</th><th>value</th><th></th><th>reason</th></tr>{tr}</table>'
            f'<p class="notes"><b>notes:</b> {e(notes)}</p></div></div>')

inv, frm = invoice_rows(d["invoice"]), form_rows(d["form"])
open("review.html", "w").write(f"""<!DOCTYPE html><meta charset="utf-8"><title>Review</title><style>
body{{font:15px sans-serif;margin:20px}}.pair{{display:flex;gap:20px;align-items:flex-start}}img{{width:40%;position:sticky;top:10px}}
table{{border-collapse:collapse}}td,th{{border:1px solid #888;padding:4px 8px;text-align:left}}
.green td{{background:#c8f0c8}}.amber td{{background:#ffd27a}}.notes{{max-width:600px}}</style>
{page("Invoice", inv_img, inv, d["invoice"]["notes"])}{page("Loan form", form_img, frm, d["form"]["notes"])}""")

amber = [(w, l, v, r) for w, rs in (("invoice", inv), ("form", frm)) for l, v, s, r in rs if s == "amber"]
for w, l, v, r in amber: print(f"AMBER {w} / {l}: {v} -- {r}")
print(f"{len(amber)} amber")
