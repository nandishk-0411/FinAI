"""The Smart Checker: plain Python rules, no AI anywhere in this file.

It reads the Reader's literal fields and decides pass or fail with arithmetic, checksums, dates
and a registry lookup. It is the only place a mismatch is declared (ADR-0003); the AI agents that
follow explain and prioritise what it found but cannot change it.

PAN has no public check digit, so it gets a format check; GSTIN gets format + the official
mod-36 check character + a cross-check that its embedded PAN equals the PAN on file.
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from finai.agent1.reader import CANNOT_READ, ReaderResult
from finai.agent2.identifiers import PAN_RX, gstin_check_char, gstin_checksum_ok, gstin_format_ok
from finai.agent2.ledger import RANK, worst
from finai.agent2.registry import MockRegistry, RegistryDataSource
from finai.forecast import TurnoverForecaster, forecast_packet, get_forecaster

QTY = ("qty", "quantity", "invoice_qty", "invoice_quantity")
PRICE = ("rate", "unit_price", "price", "invoice_rate", "invoice_unit_price")
TOTAL = ("total", "invoice_total", "amount", "grand_total", "invoice_amount")
EXPIRY = (
    "valid_to",
    "valid_until",
    "expiry_date",
    "expires_on",
    "shop_act_licence_valid_to",
    "shop_act_licence_expiry_date",
)


@dataclass
class Check:
    id: str
    kind: str  # pan | gstin | invoice_math | expiry | registry | sales_trend
    status: str  # PASS | SOFT_FLAG | HARD_FAIL | SKIPPED
    detail: str
    source_file: str | None = None
    line: int | None = None
    data: dict = field(default_factory=dict)


@dataclass
class SmartResult:
    overall: str
    checks: list[Check]

    def dump(self) -> dict:
        return {"overall": self.overall, "checks": [asdict(c) for c in self.checks]}


def _num(s: str) -> Decimal | None:
    t = re.sub(r"(?i)rs\.?|inr|\u20b9|,|/-|\s", "", s)
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _date(s: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    return None


def _pick(fields: dict, names) -> tuple[str, object] | None:
    for n in names:
        if n in fields:
            return n, fields[n]
    # allow a prefixed name such as "invoice_1_total"
    for k, v in fields.items():
        if any(k.endswith("_" + n) for n in names):
            return k, v
    return None


def run_smart_checks(
    reader: ReaderResult,
    eval_date: date,
    *,
    registry: RegistryDataSource | None = None,
    forecaster: TurnoverForecaster | None = None,
    series_key: str | None = None,
) -> SmartResult:
    registry = registry or MockRegistry()
    checks: list[Check] = []

    def add(kind, status, detail, doc=None, line=None, **data):
        checks.append(Check(f"S-{len(checks) + 1:03d}", kind, status, detail, doc, line, data))

    pans: list[str] = []
    for d in reader.documents:
        if d.skipped_reason:
            add(
                "unreadable",
                "SOFT_FLAG",
                "Document could not be read; request a clearer copy before relying on its contents.",
                d.source_file,
            )
            continue
        by = {f.name: f for f in d.fields if f.name != "free_text"}
        for name in ("pan", "gstin"):
            f = by.get(name)
            if f is None:
                continue
            if f.value == CANNOT_READ:
                add(
                    name,
                    "SOFT_FLAG",
                    f"The {name.upper()} could not be read, so it is unchecked.",
                    d.source_file,
                    f.line,
                    field=name,
                )
            elif name == "pan":
                ok = bool(PAN_RX.match(f.value))
                pans += [f.value] if ok else []
                add(
                    "pan",
                    "PASS" if ok else "HARD_FAIL",
                    "PAN has a valid format." if ok else "PAN is not in the 10-character format.",
                    d.source_file,
                    f.line,
                )
            else:
                g = f.value
                fmt = gstin_format_ok(g)
                if not fmt:
                    add(
                        "gstin",
                        "HARD_FAIL",
                        "GSTIN is not in the valid 15-character format.",
                        d.source_file,
                        f.line,
                    )
                elif not gstin_checksum_ok(g):
                    add(
                        "gstin",
                        "HARD_FAIL",
                        "GSTIN check character is wrong (mod-36): the number was mistyped or altered.",
                        d.source_file,
                        f.line,
                        expected_check_char=gstin_check_char(g[:14]),
                    )
                else:
                    add(
                        "gstin",
                        "PASS",
                        "GSTIN format and mod-36 check character are valid.",
                        d.source_file,
                        f.line,
                    )
                    if (
                        by.get("pan")
                        and by["pan"].value != CANNOT_READ
                        and g[2:12] != by["pan"].value
                    ):
                        add(
                            "gstin",
                            "HARD_FAIL",
                            "GSTIN does not contain the PAN on file.",
                            d.source_file,
                            f.line,
                        )

        # invoice arithmetic, per document: qty x rate must equal the written total
        q, p, t = _pick(by, QTY), _pick(by, PRICE), _pick(by, TOTAL)
        if q and p and t:
            vals = [_num(x[1].value) if x[1].value != CANNOT_READ else None for x in (q, p, t)]
            if None in vals:
                add(
                    "invoice_math",
                    "SOFT_FLAG",
                    "Quantity, rate or total could not be read, so the invoice maths is unchecked.",
                    d.source_file,
                    t[1].line,
                )
            else:
                qty, rate, total = vals  # type: ignore[misc]
                calc = qty * rate
                if calc == total:
                    add(
                        "invoice_math",
                        "PASS",
                        "Quantity x rate equals the written total.",
                        d.source_file,
                        t[1].line,
                        written=str(total),
                        calculated=str(calc),
                    )
                else:
                    add(
                        "invoice_math",
                        "HARD_FAIL",
                        f"Written total {total} does not equal quantity x rate = {calc} "
                        f"(difference {total - calc}).",
                        d.source_file,
                        t[1].line,
                        written=str(total),
                        calculated=str(calc),
                        difference=str(total - calc),
                    )
        e = _pick(by, EXPIRY)
        if e:
            if e[1].value == CANNOT_READ:
                add(
                    "expiry",
                    "SOFT_FLAG",
                    "Expiry date could not be read.",
                    d.source_file,
                    e[1].line,
                )
            elif (dt := _date(e[1].value)) is None:
                add(
                    "expiry",
                    "SOFT_FLAG",
                    "Expiry date is not in a recognised format.",
                    d.source_file,
                    e[1].line,
                )
            elif dt < eval_date:
                add(
                    "expiry",
                    "HARD_FAIL",
                    f"Document expired on {dt.isoformat()}.",
                    d.source_file,
                    e[1].line,
                    expired_on=dt.isoformat(),
                )
            else:
                add("expiry", "PASS", f"Valid until {dt.isoformat()}.", d.source_file, e[1].line)

    for pan in dict.fromkeys(pans):
        try:
            rec = registry.lookup(pan)
        except Exception:
            add("registry", "SOFT_FLAG", "Registry did not answer; status unverified.")
            continue
        if rec is None:
            add(
                "registry", "SOFT_FLAG", "Business not found in the mock registry (synthetic data)."
            )
        else:
            st = rec.get("entity_status")
            add(
                "registry",
                "PASS"
                if st == "Active"
                else "HARD_FAIL"
                if st in ("Cancelled", "Expired")
                else "SOFT_FLAG",
                f"Registry status: {st}.",
            )

    if series_key:
        fc = forecast_packet(series_key, forecaster or get_forecaster())
        if fc is None:
            add("sales_trend", "SKIPPED", "No monthly sales series for this business.")
        else:
            n = len(fc["flagged_months"])
            add(
                "sales_trend",
                "SOFT_FLAG" if n else "PASS",
                f"{n} month(s) outside the expected range ({fc['method_label']})."
                if n
                else f"Sales within the expected range ({fc['method_label']}).",
                method=fc["method"],
                flagged_months=fc["flagged_months"],
            )
    else:
        add("sales_trend", "SKIPPED", "No monthly sales series for this business.")

    scored = [c.status for c in checks if c.status in RANK]
    return SmartResult(worst(scored), checks)
