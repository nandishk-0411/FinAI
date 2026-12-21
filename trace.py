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
            what = []
            for b in m["content"]:
                if b["type"] == "tool_use":
                    what.append(f"{b['name']}: {json.dumps(b['input'])[:160]}")
                elif b["type"] == "text":
                    what.append("said: " + b["text"][:160])
                else:
                    what.append(b["type"])
            if m["id"] in seen:  # one API reply is split across records
                seen[m["id"]]["what"] += what
            else:
                u = m["usage"]
                s = {"what": what, "secs": (ts(r) - prev).total_seconds() if prev else 0.0,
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


if __name__ == "__main__":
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
