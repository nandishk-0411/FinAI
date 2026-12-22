"""The stored report as one printable page to download. It is built only from the payload the person
may already see (after the output gate), so the file can never hold more than the screen does. No
script, no outside link; every value is escaped."""

from __future__ import annotations

from html import escape

from finai.ai.wording import label, sentence

STYLE = (
    "body{font:15px/1.5 system-ui,sans-serif;max-width:800px;margin:2rem auto;padding:0 1rem;"
    "color:#1a1a1a}h1{font-size:1.5rem}h2{font-size:1.1rem;margin-top:1.6rem;border-bottom:1px "
    "solid #bbb}table{border-collapse:collapse;width:100%}th,td{text-align:left;vertical-align:top;"
    "padding:.3rem .5rem;border-bottom:1px solid #ddd}.note{color:#444}"
)
OUTCOME = {
    "APPROVE": "Approved",
    "ESCALATE_HARD_FAIL": "Escalated",
    "REQUEST_RESCAN": "Asked for new documents",
}


def _t(v) -> str:
    return escape("" if v is None else str(v))


def _day(v) -> str:
    return _t(str(v or "")[:16].replace("T", " "))


def _table(heads: list[str], rows: list[list[str]], empty: str) -> str:
    if not rows:
        return f"<p>{_t(empty)}</p>"
    head = "".join(f"<th scope='col'>{_t(h)}</th>" for h in heads)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _list(items: list[str], empty: str) -> str:
    return "<ul>" + "".join(f"<li>{_t(i)}</li>" for i in items) + "</ul>" if items else _t(empty)


def _page(title: str, rep: dict, parts: list[tuple[str, str]]) -> str:
    app = rep["application"]
    body = "".join(f"<h2>{_t(h)}</h2>{html}" for h, html in parts)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
        f"content='width=device-width'><title>{_t(title)} {_t(app['id'])}</title>"
        f"<style>{STYLE}</style></head><body><h1>{_t(title)}</h1>"
        f"<p>{_t(app['business_name'])} ({_t(app['id'])})<br>Report version {_t(rep.get('version'))}, "
        f"{_t(rep.get('status'))}</p>{body}<p class='note'>{_t(rep['note'])}</p></body></html>"
    )


def customer(rep: dict) -> str:
    final = rep["final_summary"]
    docs = [
        [
            _t(d["filename"]),
            _t(d["version"]),
            _t(d["check_outcome"]["label"]),
            _t(d["verification"]),
        ]
        for d in rep["documents"]
    ]
    return _page(
        "Your application",
        rep,
        [
            ("Result", f"<p>{_t(final['message'])} {_t(final.get('next_steps'))}</p>"),
            ("Where it stands", f"<p>{_t(rep['summary'].get('text'))}</p>"),
            ("Documents", _table(["File", "Version", "Check", "Source"], docs, "No documents.")),
            (
                "Still needed from you",
                _list([r["message"] for r in rep["outstanding_requirements"]], "Nothing."),
            ),
        ],
    )


def officer(rep: dict) -> str:
    docs = [
        [
            _t(d["filename"]),
            _t(sentence(label(d["type"]))),
            _t(d["version"]),
            _t(d["check_outcome"]["label"]),
        ]
        for d in rep["documents"]
    ]
    checks = [
        [_t(sentence(label(c["kind"]))), _t(sentence(label(c["status"]))), _t(c["detail"])]
        for c in rep["document_checks"]
    ]
    decided = [
        [_day(d["at"]), _t(OUTCOME.get(d["outcome"], d["outcome"])), _t(d["by"]), _t(d["reason"])]
        for d in rep["decision_history"]
    ]
    issues = rep["issues"]
    return _page(
        "KYC review report",
        rep,
        [
            ("Summary", f"<p>{_t(rep['narrative'].get('text'))}</p>"),
            ("Documents", _table(["File", "Type", "Version", "Check"], docs, "No documents.")),
            ("Checks", _table(["Check", "Result", "Detail"], checks, "No checks have run.")),
            (
                "Open issues",
                _list([i["detail"] for i in issues["unresolved"]], "None."),
            ),
            ("Settled", _list([i["detail"] for i in issues["resolved"]], "None.")),
            (
                "Decisions",
                _table(["When", "Decision", "Officer", "Reason"], decided, "None recorded."),
            ),
        ],
    )
