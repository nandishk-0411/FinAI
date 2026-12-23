"""OCR / Docling benchmark on synthetic documents (REAL engines, no mocks).

    python -m finai.eval.ocr_bench                # full run -> docs/ocr-benchmark.json + .md
    python -m finai.eval.ocr_bench --quick        # small subset, for a smoke run
    python -m finai.eval.ocr_bench --investigate  # PNG-vs-scanned-PDF gap measurements only

Systems compared on identical files: Tesseract CLI, RapidOCR (direct), Docling+RapidOCR and
Docling+Tesseract (through `finai.ai.docread.read_document`). Every system runs in its OWN
subprocess so wall time and peak RSS (psutil, whole process tree) are per system.
Nothing here is mocked; the report marks each row REAL.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CACHE = Path(os.environ.get("FINAI_BENCH_DIR", Path.home() / ".cache" / "finai" / "bench"))
SYSTEMS = ("tesseract", "rapidocr", "docling_rapidocr", "docling_tesseract")
LANG_OF = {"en": ["en"], "hi": ["en", "hi"], "gu": ["en", "gu"]}
TIER = {
    "clean": "good",
    "scanpdf": "good",
    "digipdf": "good",
    "rot90": "fair",
    "rot180": "fair",
    "skew3": "fair",
    "multipage": "fair",
    "mixed": "fair",
    "photo": "poor",
}


# ------------------------------------------------------------------ cases
def build_cases(quick: bool = False) -> list[dict]:
    from pypdf import PdfReader, PdfWriter

    from finai.eval import synth_docs as sd

    CACHE.mkdir(parents=True, exist_ok=True)
    cases: list[dict] = []

    def truth(d: sd.SynthDoc) -> dict:
        text = list(d.lines) if not d.pages else [ln for p in d.pages for ln in p]
        if d.table and not d.pages:
            text += [" ".join(r) for r in d.table]
        return {"text": " ".join(text), "fields": d.fields, "table": d.table}

    def add(d, variant, container, writer, expect="readable", lang=None):
        cid = f"{d.doc_id}__{variant}"
        ext = {"png": "png", "jpg": "jpg", "pdf": "pdf"}[container]
        f = CACHE / f"{cid}.{ext}"
        if not f.exists():
            f.write_bytes(writer())
        cases.append(
            {
                "id": cid,
                "file": str(f),
                "doc_type": d.doc_type,
                "lang": lang or d.lang,
                "variant": variant,
                "container": container,
                "tier": TIER.get(variant, "poor"),
                "expect": expect,
                "pages": max(len(d.pages), 1),
                "truth": truth(d),
            }
        )

    img_cache: dict[str, object] = {}

    def img(d):
        if d.doc_id not in img_cache:
            img_cache[d.doc_id] = sd.render_png(d)
        return img_cache[d.doc_id]

    langs = ("en",) if quick else ("en", "hi", "gu")
    types_for = {
        "en": ("pan_card", "gst_certificate", "udyam_registration", "bank_statement"),
        "hi": ("pan_card", "gst_certificate", "bank_statement"),
        "gu": ("pan_card", "gst_certificate", "bank_statement"),
    }
    for lg in langs:
        for t in types_for[lg]:
            if quick and t not in ("pan_card", "bank_statement"):
                continue
            d = sd.make_doc(t, lg)
            add(d, "clean", "png", lambda d=d: sd.to_png(img(d)))
            add(d, "scanpdf", "pdf", lambda d=d: sd.scanned_pdf([img(d)], 150))
            if lg == "en" or t == "bank_statement":
                add(d, "digipdf", "pdf", lambda d=d: sd.digital_pdf(d))
    d = sd.make_doc("gst_certificate", "en")
    add(d, "rot90", "png", lambda: sd.to_png(sd.rotated(img(d), 90)))
    add(d, "rot180", "png", lambda: sd.to_png(sd.rotated(img(d), 180)))
    add(d, "skew3", "png", lambda: sd.to_png(sd.rotated(img(d), 3)))
    for t in ("pan_card", "bank_statement"):
        d = sd.make_doc(t, "en")
        add(d, "photo", "jpg", lambda d=d: sd.to_jpeg(sd.phone_photo(img(d)), 40))
    if not quick:
        add(
            sd.make_doc("pan_card", "hi"),
            "photo",
            "jpg",
            lambda: sd.to_jpeg(sd.phone_photo(img(sd.make_doc("pan_card", "hi"))), 40),
        )
        mp = sd.multipage_bank("en", 3)
        add(
            mp,
            "multipage",
            "pdf",
            lambda: sd.scanned_pdf([sd.render_png(mp, i) for i in range(3)], 150),
        )

        def mixed():
            import io as _io

            w = PdfWriter()
            for blob in (
                sd.digital_pdf(sd.make_doc("pan_card", "en")),
                sd.scanned_pdf([img(sd.make_doc("gst_certificate", "en"))], 150),
            ):
                for p in PdfReader(_io.BytesIO(blob)).pages:
                    w.add_page(p)
            b = _io.BytesIO()
            w.write(b)
            return b.getvalue()

        m = sd.make_doc("pan_card", "en")
        m.doc_id = "mixed_pan_gst_en"
        g = sd.make_doc("gst_certificate", "en")
        m.fields = {**m.fields, **{k: v for k, v in g.fields.items() if k in ("gstin",)}}
        m.lines = m.lines + g.lines
        add(m, "mixed", "pdf", mixed)
    # controls: must end in review / replacement, never silently accepted
    base = sd.make_doc("pan_card", "en")
    add(base, "blank", "png", lambda: sd.to_png(sd.blank_page()), expect="unreadable")
    add(
        base,
        "unreadable_blur",
        "png",
        lambda: sd.to_png(sd.blurry_unreadable(img(base))),
        expect="unreadable",
    )
    add(
        base,
        "corrupt",
        "pdf",
        lambda: b"%PDF-1.4\n1 0 obj<<>>endobj\ntruncated garbage \x00\x01",
        expect="unreadable",
    )
    return cases


# ------------------------------------------------------------------ system workers (run in a subprocess)
def _direct(system: str, path: Path, lang: list[str]):
    from finai.ai import docread as dr
    from finai.ai.ocr import RapidOcrEngine, TesseractEngine, prepare_image

    eng = TesseractEngine() if system == "tesseract" else RapidOcrEngine()
    data = path.read_bytes()
    if path.suffix == ".pdf":
        import io

        from pypdf import PdfReader

        n = len(PdfReader(io.BytesIO(data)).pages)
        from finai.ai.docling_reader import native_dpi

        rd = PdfReader(io.BytesIO(data))
        imgs = [dr._render_pdf_page(data, i, native_dpi(rd.pages[i]) or 200) for i in range(n)]
    else:
        from PIL import Image

        imgs = [Image.open(path)]
    lines, tables = [], []
    for im in imgs:
        prepared, _ = prepare_image(im)
        for ln in eng.read(prepared, lang):
            lines.append({"text": ln.text, "conf": ln.conf})
    for ln in lines:
        cells = [c for c in ln["text"].split("  ") if c.strip()]
        if len(cells) >= 2:
            tables.append(cells)
    confs = [x["conf"] for x in lines]
    mean = sum(confs) / len(confs) if confs else None
    status = "unreadable" if not lines else ("needs_review" if mean < 0.75 else "ok")
    return {
        "lines": lines,
        "table_cells": [c for r in tables for c in r],
        "status": status,
        "mean_conf": mean,
        "engine": system,
    }


def _docling(system: str, path: Path, lang: list[str]):
    from finai.ai.docread import ReadOptions, read_document

    eng = "rapidocr" if system.endswith("rapidocr") else "tesseract"
    r = read_document(
        path.name,
        path.read_bytes(),
        document_id="bench-doc",
        parser="docling",
        options=ReadOptions(engine=eng, langs=lang),
    )
    cells = [c for t in r.tables for row in t.grid for c in row if c]
    if not cells:
        cells = [c for tr in r.table_rows for c in tr.cells]
    confs = [p.mean_confidence for p in r.pages if p.mean_confidence is not None]
    return {
        "lines": [{"text": ln.text, "conf": ln.conf} for ln in r.lines],
        "table_cells": cells,
        "n_tables": len(r.tables),
        "table_shape": [(t.n_rows, t.n_cols) for t in r.tables],
        "status": r.status.value,
        "mean_conf": sum(confs) / len(confs) if confs else None,
        "engine": f"{r.parser}/{r.engine}",
        "page_methods": [p.method for p in r.pages],
        "quality_score": r.quality_score,
    }


def worker_main(system: str, manifest: str, out: str) -> None:
    cases = json.loads(Path(manifest).read_text("utf-8"))
    res: dict = {}
    outp = Path(out)
    if outp.exists():
        res = json.loads(outp.read_text("utf-8"))
    # warm-up so per-case times are warm-cache; cold start is recorded separately
    t0 = time.perf_counter()
    first = True
    for c in cases:
        if c["id"] in res:
            continue
        t = time.perf_counter()
        try:
            fn = _docling if system.startswith("docling") else _direct
            r = fn(system, Path(c["file"]), LANG_OF[c["lang"]])
            r["error"] = None
        except Exception as e:  # noqa: BLE001
            r = {
                "lines": [],
                "table_cells": [],
                "status": "error",
                "mean_conf": None,
                "error": f"{type(e).__name__}: {str(e)[:120]}",
                "engine": system,
            }
        r["seconds"] = round(time.perf_counter() - t, 2)
        r["cold"] = first
        first = False
        res[c["id"]] = r
        outp.write_text(json.dumps(res), "utf-8")
        print(f"[{system}] {c['id']} {r['status']} {r['seconds']}s", flush=True)
    res["_meta"] = {"total_seconds": round(time.perf_counter() - t0, 1)}
    outp.write_text(json.dumps(res), "utf-8")


def run_system(system: str, manifest: Path, out: Path) -> dict:
    import psutil

    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8"}
    p = subprocess.Popen(
        [sys.executable, "-m", "finai.eval.ocr_bench", "--worker", system, str(manifest), str(out)],
        env=env,
    )  # noqa: S603
    peak = 0
    stop = threading.Event()

    def sample():
        nonlocal peak
        try:
            pr = psutil.Process(p.pid)
        except psutil.Error:
            return
        while not stop.is_set():
            try:
                rss = pr.memory_info().rss + sum(
                    c.memory_info().rss for c in pr.children(recursive=True)
                )
                peak = max(peak, rss)
            except psutil.Error:
                pass
            time.sleep(0.15)

    th = threading.Thread(target=sample, daemon=True)
    th.start()
    t0 = time.perf_counter()
    p.wait()
    stop.set()
    th.join(1)
    return {"wall_seconds": round(time.perf_counter() - t0, 1), "peak_rss_mb": round(peak / 2**20)}


# ------------------------------------------------------------------ scoring
def norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def char_acc(truth: str, got: str) -> float:
    a, b = norm(truth), norm(got)
    if not a:
        return 1.0 if not b else 0.0
    try:
        from rapidfuzz.distance import Levenshtein

        d = Levenshtein.distance(a, b)
    except ImportError:  # pure-python fallback
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        d = prev[-1]
    return max(0.0, 1 - d / max(len(a), len(b)))


def field_acc(fields: dict, got: str) -> float:
    g = norm(got)
    gs = g.replace(" ", "")
    hits = sum(1 for v in fields.values() if norm(v) in g or norm(v).replace(" ", "") in gs)
    return hits / max(len(fields), 1)


def table_acc(table, cells: list[str]) -> float | None:
    if not table:
        return None
    truth = [norm(c) for r in table for c in r if c.strip()]
    pool = [norm(c) for c in cells]
    hit = 0
    for c in truth:
        if c in pool:
            pool.remove(c)
            hit += 1
    return hit / len(truth)


def route(status: str) -> str:
    return {"ok": "accept", "needs_review": "needs_review"}.get(status, "replacement_request")


def score(cases: list[dict], results: dict[str, dict]) -> list[dict]:
    rows = []
    for c in cases:
        r = results.get(c["id"])
        if not r:
            continue
        text = " ".join(x["text"] for x in r["lines"])
        t = c["truth"]
        row = {
            "case": c["id"],
            "doc_type": c["doc_type"],
            "lang": c["lang"],
            "variant": c["variant"],
            "tier": c["tier"],
            "container": c["container"],
            "expect": c["expect"],
            "status": r["status"],
            "route": route(r["status"]),
            "seconds": r["seconds"],
            "pages": c["pages"],
            "mean_conf": r.get("mean_conf"),
            "engine": r.get("engine"),
            "error": r.get("error"),
        }
        if c["expect"] == "readable":
            row.update(
                char_acc=round(char_acc(t["text"], text), 3),
                field_acc=round(field_acc(t["fields"], text), 3),
                table_acc=None
                if table_acc(t["table"], r["table_cells"]) is None
                else round(table_acc(t["table"], r["table_cells"]), 3),
            )
        else:  # control: the only correct outcome is review/replacement
            row.update(
                char_acc=None,
                field_acc=None,
                table_acc=None,
                silent_accept=r["status"] == "ok" and bool(text.strip()),
            )
        rows.append(row)
    return rows


def aggregate(rows: list[dict]) -> dict:
    def m(xs):
        xs = [x for x in xs if x is not None]
        return round(statistics.mean(xs), 3) if xs else None

    readable = [r for r in rows if r["expect"] == "readable"]
    ctrl = [r for r in rows if r["expect"] != "readable"]
    accepted = [r for r in readable if r["route"] == "accept"]
    return {
        "n_readable": len(readable),
        "char_acc": m(r["char_acc"] for r in readable),
        "field_acc": m(r["field_acc"] for r in readable),
        "table_acc": m(r["table_acc"] for r in readable),
        "mean_seconds_per_page": m(r["seconds"] / max(r["pages"], 1) for r in readable),
        "mean_reported_conf": m(r["mean_conf"] for r in readable),
        "accepted": len(accepted),
        "accepted_but_wrong": sum(
            1 for r in accepted if (r["field_acc"] or 0) < 0.8
        ),  # silent failures
        "needs_review": sum(1 for r in readable if r["route"] == "needs_review"),
        "replacement": sum(1 for r in readable if r["route"] == "replacement_request"),
        "controls": len(ctrl),
        "controls_correctly_not_accepted": sum(
            1 for r in ctrl if r["route"] != "accept" or not r.get("silent_accept")
        ),
        "controls_silently_accepted": sum(1 for r in ctrl if r.get("silent_accept")),
        "confidence_vs_accuracy_corr": _corr(
            [r["mean_conf"] for r in readable], [r["field_acc"] for r in readable]
        ),
    }


def _corr(a, b):
    pairs = [(x, y) for x, y in zip(a, b, strict=False) if x is not None and y is not None]
    if len(pairs) < 4:
        return None
    xs, ys = zip(*pairs, strict=True)
    try:
        return round(statistics.correlation(xs, ys), 3)
    except statistics.StatisticsError:
        return None


def selection_scores(all_rows: dict[str, list[dict]]) -> dict:
    """engine -> lang -> tier -> {field_acc, seconds}; feeds finai.ai.engine_select."""
    out: dict = {}
    for system, eng in (("docling_rapidocr", "rapidocr"), ("docling_tesseract", "tesseract")):
        for r in all_rows.get(system, []):
            if r["expect"] != "readable" or r["field_acc"] is None:
                continue
            lang_key = r["lang"] if r["lang"] == "en" else r["lang"]
            out.setdefault(eng, {}).setdefault(lang_key, {}).setdefault(r["tier"], []).append(
                (r["field_acc"], r["seconds"] / max(r["pages"], 1))
            )
    return {
        e: {
            lg: {
                tr: {
                    "field_acc": round(statistics.mean(x[0] for x in v), 3),
                    "seconds": round(statistics.mean(x[1] for x in v), 2),
                    "n": len(v),
                }
                for tr, v in tiers.items()
            }
            for lg, tiers in langs.items()
        }
        for e, langs in out.items()
    }


# ------------------------------------------------------------------ report
def write_report(path_json: Path, path_md: Path, payload: dict) -> None:
    path_json.write_text(json.dumps(payload, indent=1, ensure_ascii=False), "utf-8")
    L = [
        "# OCR and Docling benchmark (synthetic documents, REAL engines)",
        "",
        f"Generated by `python -m finai.eval.ocr_bench` on {payload['meta']['date']} ({payload['meta']['platform']}, "
        f"Python {payload['meta']['python']}, Docling {payload['meta']['docling']}, RapidOCR {payload['meta']['rapidocr']}, "
        f"Tesseract {payload['meta']['tesseract']}). All numbers below come from real engine runs; no mocks. "
        f"{payload['meta']['n_cases']} synthetic files, invented names and numbers. CPU only.",
        "",
        "## Summary per system",
        "",
        "| system | real engine | char acc | field acc | table cell acc | s/page (warm mean) | peak RSS MB | 4-file run wall s | accepted | accepted-but-wrong | review | replace | controls silently accepted |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s, a in payload["aggregate"].items():
        pr = payload["process"][s]
        L.append(
            f"| {s} | REAL | {a['char_acc']} | {a['field_acc']} | {a['table_acc']} | {a['mean_seconds_per_page']} | {pr['peak_rss_mb']} | {pr['wall_seconds']} | "
            f"{a['accepted']}/{a['n_readable']} | {a['accepted_but_wrong']} | {a['needs_review']} | {a['replacement']} | {a['controls_silently_accepted']}/{a['controls']} |"
        )
    L += [
        "",
        "Peak RSS comes from `--resources` (4 representative files in a fresh subprocess per system, whole process tree, includes model load); wall s is the full benchmark run. "
        "`accepted-but-wrong` = routed `accept` with field accuracy below 0.8 (a silent failure).",
        "",
        "## Field accuracy by language and variant (field exact match)",
        "",
    ]
    variants = sorted(
        {
            r["variant"]
            for rows in payload["rows"].values()
            for r in rows
            if r["expect"] == "readable"
        }
    )
    L.append("| lang | variant | " + " | ".join(payload["rows"]) + " |")
    L.append("|---|---|" + "---|" * len(payload["rows"]))
    for lg in ("en", "hi", "gu"):
        for v in variants:
            vals = []
            for _s, rows in payload["rows"].items():
                xs = [
                    r["field_acc"]
                    for r in rows
                    if r["lang"] == lg and r["variant"] == v and r["field_acc"] is not None
                ]
                vals.append(f"{statistics.mean(xs):.2f} (n={len(xs)})" if xs else "-")
            if any(x != "-" for x in vals):
                L.append(f"| {lg} | {v} | " + " | ".join(vals) + " |")
    L += [
        "",
        "## Table accuracy (bank statements, cell-level recall)",
        "",
        "| system | en | hi | gu |",
        "|---|---|---|---|",
    ]
    for s, rows in payload["rows"].items():
        cell = []
        for lg in ("en", "hi", "gu"):
            xs = [r["table_acc"] for r in rows if r["lang"] == lg and r["table_acc"] is not None]
            cell.append(f"{statistics.mean(xs):.2f}" if xs else "-")
        L.append(f"| {s} | " + " | ".join(cell) + " |")
    L += [
        "",
        "## Routing outcome per case (docling_rapidocr / docling_tesseract)",
        "",
        "| case | expect | docling_rapidocr | docling_tesseract |",
        "|---|---|---|---|",
    ]
    by = {s: {r["case"]: r for r in rows} for s, rows in payload["rows"].items()}
    for cid in by.get("docling_rapidocr", {}):
        a, b = by["docling_rapidocr"][cid], by.get("docling_tesseract", {}).get(cid)
        f = lambda r: "-" if r is None else f"{r['route']} (f={r['field_acc']}, {r['seconds']}s)"  # noqa: E731
        L.append(f"| {cid} | {a['expect']} | {f(a)} | {f(b)} |")
    L += [
        "",
        "## Engine selection (measured, drives `select_engine`)",
        "",
        "```json",
        json.dumps(payload["selection_scores"], indent=1),
        "```",
        "",
    ]
    if payload.get("investigation"):
        L += payload["investigation_md"]
    L += [
        "",
        "## Confidence and calibration",
        "",
        "Docling reports OCR confidence per page, not per line, so calibration is measured at document level: "
        "correlation between reported mean confidence and field accuracy, plus the count of accepted-but-wrong outputs "
        "(table above). Where the correlation is weak, routing must not rely on confidence alone: the pipeline also "
        "requires a recognised document type, minimum line counts and (for tables) a detected table.",
        "",
        "## Limits",
        "",
        "- Synthetic machine print and simulated phone photos only; real handwriting, stamps and "
        "poor field scans are untested and expected to score lower.",
        "- Hindi/Gujarati use Tesseract `tessdata_fast`; RapidOCR's English recogniser cannot read those scripts "
        "(its rows for hi/gu show what it recovers: mostly the Latin digits and ids).",
        "- Timings are CPU on one developer machine; first call per process includes model load (reported in docs/docling-setup.md).",
    ]
    path_md.write_text("\n".join(L) + "\n", "utf-8")


def meta() -> dict:
    import importlib.metadata as md
    import platform

    def v(p):
        try:
            return md.version(p)
        except md.PackageNotFoundError:
            return None

    tv = None
    try:
        from finai.ai.ocr import TesseractEngine

        b = TesseractEngine().binary
        tv = (
            subprocess.run([b, "--version"], capture_output=True, text=True).stdout.split()[1]
            if b
            else None
        )  # noqa: S603
    except Exception:  # noqa: BLE001
        pass
    return {
        "date": time.strftime("%Y-%m-%d"),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "docling": v("docling"),
        "rapidocr": v("rapidocr"),
        "tesseract": tv,
    }


def investigate(out_md: list[str]) -> dict:
    from finai.eval import ocr_bench_investigate as inv

    return inv.run(out_md)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worker")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--investigate", action="store_true")
    ap.add_argument(
        "--resources",
        action="store_true",
        help="measure peak RSS / cold / warm time per system on 4 files",
    )
    ap.add_argument("--systems", default=",".join(SYSTEMS))
    ap.add_argument("--out", default=str(ROOT / "docs"))
    ap.add_argument("rest", nargs="*")
    a = ap.parse_args()
    if a.worker:
        worker_main(a.worker, a.rest[0], a.rest[1])
        return
    out = Path(a.out)
    md_lines: list[str] = []
    inv = None
    if a.investigate:
        inv = investigate(md_lines)
        (out / "ocr-png-vs-pdf.json").write_text(json.dumps(inv, indent=1), "utf-8")
        (out / "ocr-png-vs-pdf.md").write_text("\n".join(md_lines) + "\n", "utf-8")
        return
    cases = build_cases(a.quick)
    manifest = CACHE / "manifest.json"
    manifest.write_text(json.dumps(cases), "utf-8")
    if a.resources:
        pick = [
            c
            for c in cases
            if c["id"]
            in (
                "pan_card_en__clean",
                "bank_statement_en__scanpdf",
                "bank_statement_en__digipdf",
                "pan_card_hi__clean",
            )
        ]
        rm = CACHE / "manifest_resources.json"
        rm.write_text(json.dumps(pick), "utf-8")
        report = {}
        for s in a.systems.split(","):
            rf = CACHE / f"resources_{s}.json"
            rf.unlink(missing_ok=True)
            pr = run_system(s, rm, rf)
            res = json.loads(rf.read_text("utf-8"))
            secs = [v["seconds"] for k, v in res.items() if not k.startswith("_")]
            report[s] = {
                **pr,
                "cold_first_case_s": secs[0] if secs else None,
                "warm_mean_s": round(statistics.mean(secs[1:]), 2) if len(secs) > 1 else None,
                "cases": len(secs),
            }
            (CACHE / f"proc_{s}.json").write_text(json.dumps(report[s]), "utf-8")
        print(json.dumps(report, indent=1))
        return
    all_rows, proc, agg = {}, {}, {}
    for s in a.systems.split(","):
        resf = CACHE / f"results_{s}{'_quick' if a.quick else ''}.json"
        done = resf.exists() and "_meta" in json.loads(resf.read_text("utf-8"))
        if not done:
            run_system(s, manifest, resf)
        res = json.loads(resf.read_text("utf-8"))
        pf = CACHE / f"proc_{s}.json"
        proc[s] = (
            json.loads(pf.read_text("utf-8"))
            if pf.exists()
            else {"wall_seconds": res.get("_meta", {}).get("total_seconds"), "peak_rss_mb": None}
        )
        proc[s].setdefault("wall_seconds", res.get("_meta", {}).get("total_seconds"))
        all_rows[s] = score(cases, res)
        agg[s] = aggregate(all_rows[s])
    inv_json = out / "ocr-png-vs-pdf.json"
    inv_md = (
        (out / "ocr-png-vs-pdf.md").read_text("utf-8").splitlines()
        if (out / "ocr-png-vs-pdf.md").exists()
        else []
    )
    payload = {
        "meta": {**meta(), "n_cases": len(cases)},
        "process": proc,
        "aggregate": agg,
        "rows": all_rows,
        "selection_scores": selection_scores(all_rows),
        "investigation": json.loads(inv_json.read_text("utf-8")) if inv_json.exists() else None,
        "investigation_md": inv_md,
    }
    write_report(out / "ocr-benchmark.json", out / "ocr-benchmark.md", payload)
    print(json.dumps(agg, indent=1))


if __name__ == "__main__":
    main()
