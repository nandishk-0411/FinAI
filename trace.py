"""Show each step of a Claude Code run (what it did, seconds, tokens) and save trace.html.

Usage: python trace.py [run.jsonl]   (default: newest .jsonl under ~/.claude/projects;
a helper's own record is the agent-*.jsonl in that session's subagents/ folder)
"""
import html
import json
import sys
from datetime import datetime
from pathlib import Path


def ts(r):
    return datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))


def steps(path):
    out, prev, seen = [], None, {}
    for line in Path(path).open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("type") not in ("user", "assistant") or "timestamp" not in r:
            continue
        if r["type"] == "assistant":
            m = r["message"]
            what, agents, tools = [], {}, []
            for b in m["content"]:
                if b["type"] == "tool_use":
                    tools.append(b["name"])
                    if b["name"] == "Agent":
                        agents[b["id"]] = b["input"].get("description", "")
                    what.append(f"{b['name']}: {json.dumps(b['input'])[:160]}")
                elif b["type"] == "text":
                    what.append("said: " + b["text"][:160])
                else:
                    what.append(b["type"])
            if m["id"] in seen:  # one API reply is split across records
                seen[m["id"]]["what"] += what
                seen[m["id"]]["agents"].update(agents)
                seen[m["id"]]["tools"] += tools
            else:
                u = m["usage"]
                s = {"what": what, "agents": agents, "tools": tools, "model": m["model"], "start": prev, "end": ts(r),
                     "tdelta": None, "secs": (ts(r) - prev).total_seconds() if prev else 0.0,
                     "tok_in": u["input_tokens"] + u.get("cache_creation_input_tokens", 0)
                     + u.get("cache_read_input_tokens", 0), "tok_out": u["output_tokens"]}
                seen[m["id"]] = s
                out.append(s)
        prev = ts(r)
    return out


def render(rows, title):
    body = "".join(
        f"<tr><td>{i}</td><td>{html.escape('; '.join(s['what']))}</td><td>{s['secs']:.1f}</td>"
        f"<td>{s['tok_in']:,}</td><td>{s['tok_out']:,}</td></tr>" for i, s in enumerate(rows, 1))
    tot = (f"<tr><th></th><th>total</th><th>{sum(s['secs'] for s in rows):.1f}</th>"
           f"<th>{sum(s['tok_in'] for s in rows):,}</th><th>{sum(s['tok_out'] for s in rows):,}</th></tr>")
    return (f"<!DOCTYPE html><meta charset=utf-8><title>trace</title><style>body{{font:14px sans-serif}}"
            f"td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left}}table{{border-collapse:collapse}}"
            f"</style><h1>{html.escape(title)}</h1><table><tr><th>#</th><th>what it did</th><th>seconds</th>"
            f"<th>tokens in</th><th>tokens out</th></tr>{body}{tot}</table>")


def total(rows):
    return (sum(s["secs"] for s in rows), sum(s["tok_in"] for s in rows), sum(s["tok_out"] for s in rows))


def nums(rows):
    t = total(rows)
    return f"{t[0]:.1f} s · {t[1]:,} in · {t[2]:,} out"


def label(s):
    if s["agents"]:
        return "started a helper: " + "; ".join(s["agents"].values())
    if "SubagentHandback" in s["tools"]:
        return "handed its finished answer back"
    w = [x for x in s["what"] if x not in ("thinking",)]
    return (w[0] if w else "thinking").replace('Bash: {"command": "', "ran a command: ")[:90]


def row(i, s, t0, span):
    start = s["start"] or s["end"]
    left, width = (start - t0).total_seconds() / span * 100, max(s["secs"] / span * 100, 0.6)
    tool = s["tools"][0] if s["tools"] else "(reply)"
    colour = "#6b2fa0" if s["agents"] else "#444" if tool == "SubagentHandback" else "#c8501a"
    return (f"<tr><td>{i}</td><td>{html.escape(label(s))}</td><td><b>{html.escape(tool)}</b></td>"
            f"<td class=bar><div style='margin-left:{left:.1f}%;width:{width:.1f}%;background:{colour}'></div></td>"
            f"<td>{s['secs']:.1f} s</td><td>{s['tok_in']:,}</td><td>{s['tok_out']:,}</td></tr>")


def team(path, match=""):
    """Visual team run: the main session (coordinator) and each matching helper, bars on one clock."""
    path = Path(path)
    metas = {}
    for m in (path.with_suffix("") / "subagents").glob("agent-*.meta.json"):
        meta = json.loads(m.read_text())
        metas[meta["toolUseId"]] = (str(m).replace(".meta.json", ".jsonl"), meta)
    main = steps(path)
    idx = [i for i, s in enumerate(main) if any(match in d and t in metas for t, d in s["agents"].items())]
    if not idx:
        sys.exit("no matching helpers")
    shown = main[idx[0]: idx[-1] + 2]  # from the first helper start to the step after the last one
    helpers = []
    for s in shown:
        for tid, desc in s["agents"].items():
            if match in desc and tid in metas:
                rows = [r for r in steps(metas[tid][0]) if r["start"]]
                helpers.append((desc, metas[tid][1].get("model", "?"), rows))
                s["end"] = max(s["end"], rows[-1]["end"])  # coordinator waits for its helper
                s["secs"] = (s["end"] - s["start"]).total_seconds()
    t0 = min(r["start"] for r in shown if r["start"])
    span = (max(r["end"] for r in shown) - t0).total_seconds()
    allr = shown + [r for _, _, rs in helpers for r in rs]
    kpi = "".join(f"<div class=k><b>{v}</b><br><small>{k}</small></div>" for k, v in [
        ("Run time", f"{span:.1f} s"), ("Steps", len(allr)),
        ("Tokens in", f"{sum(r['tok_in'] for r in allr):,}"), ("Tokens out", f"{sum(r['tok_out'] for r in allr):,}")])

    def head(title, model, rows):
        return (f"<tr class=g><td colspan=7><b>{html.escape(title)}</b> <small>{html.escape(model)} · "
                f"{nums(rows)}</small></td></tr>")

    body = head("YOU - the coordinator", shown[0]["model"], shown) + "".join(
        row(i, r, t0, span) for i, r in enumerate(shown, 1))
    for desc, model, rows in helpers:
        body += head("Helper: " + desc, model, rows) + "".join(row(i, r, t0, span) for i, r in enumerate(rows, 1))
    return ("<!DOCTYPE html><meta charset=utf-8><title>trace-team</title><style>body{font:14px sans-serif;margin:24px}"
            ".k{display:inline-block;border:2px solid #333;border-radius:8px;padding:6px 14px;margin:0 8px 12px 0}"
            ".k b{font-size:22px}table{border-collapse:collapse;width:100%}td,th{padding:3px 8px;text-align:left;"
            "border-bottom:1px solid #ddd}.g td{background:#e9e8fb}.bar{width:30%;background:linear-gradient(#eee,#eee) "
            "center/100% 10px no-repeat}.bar div{height:10px}td:nth-child(n+5){text-align:right;white-space:nowrap}"
            "</style><h2>Team run: coordinator and helpers</h2>" + kpi +
            "<table><tr><th>#</th><th>What it did</th><th>Tool</th><th>When (bar = how long)</th><th>Time</th>"
            "<th>Tokens in</th><th>out</th></tr>" + body + "</table><p><small>Tokens in = new input + cache write + "
            "cache read. Coordinator steps that start helpers show the time spent waiting. Bars share one clock: "
            f"left edge = start of the run, full width = {span:.1f} s.</small></p>")


if __name__ == "__main__":
    if "--team" in sys.argv:  # python trace.py --team [session.jsonl] [description-filter]
        a = [x for x in sys.argv[1:] if x != "--team"]
        p = Path(a[0]) if a else max((Path.home() / ".claude/projects").glob("*/*.jsonl"), key=lambda f: f.stat().st_mtime)
        Path("trace-team.html").write_text(team(p, a[1] if len(a) > 1 else ""), encoding="utf-8")
        print("saved trace-team.html")
        sys.exit()
    # shortcut: seconds = gap since the previous record (model + tool time together), no split
    if len(sys.argv) > 1:
        p = Path(sys.argv[1])
    else:
        p = max((Path.home() / ".claude/projects").rglob("*.jsonl"), key=lambda f: f.stat().st_mtime)
    rows = steps(p)
    Path("trace.html").write_text(render(rows, p.name), encoding="utf-8")
    for i, s in enumerate(rows, 1):
        print(f"{i:>3} {s['secs']:>6.1f}s {s['tok_in']:>8,} in {s['tok_out']:>6,} out  {'; '.join(s['what'])[:90]}")
    print(f"saved trace.html ({len(rows)} steps)")
