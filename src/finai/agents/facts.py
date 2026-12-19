"""Turn stored Reader + Smart Checker output into the masked facts the agents are given."""

from finai.agent1.shield import mask


def _m(v: str) -> str:
    try:
        return mask(v, strict=True).text
    except ValueError:
        return "[WITHHELD]"


def build_facts(reader: dict, smart: dict) -> dict:
    fields, clauses, refs = {}, [], [c["id"] for c in smart.get("checks", [])]
    for d in reader.get("documents", []):
        for f in d["fields"]:
            ref = f"{d['source_file']}:{f['line']}"
            refs.append(ref)
            val = _m(f["value"])
            if f["name"] == "free_text" or "clause" in f["name"]:
                clauses.append({"ref": ref, "text": val})
            if f["name"] != "free_text":
                fields[f["name"]] = {
                    "value": val,
                    "sure": f["sure"],
                    "injection": f["suspected_injection"],
                    "source_file": d["source_file"],
                    "line": f["line"],
                }
            elif f["suspected_injection"]:
                fields[f"injection@{ref}"] = {
                    "value": "[text addressed to the AI]",
                    "sure": True,
                    "injection": True,
                    "source_file": d["source_file"],
                    "line": f["line"],
                }
    checks = [
        {k: c[k] for k in ("id", "kind", "status", "detail")} for c in smart.get("checks", [])
    ]
    return {"checks": checks, "fields": fields, "clauses": clauses, "refs": refs}
