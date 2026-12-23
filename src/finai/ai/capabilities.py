"""Startup capability and readiness report for the document-processing worker.

    python -m finai.ai.capabilities            # print the JSON report
    python -m finai.ai.capabilities --check    # exit 0 when ready, 1 when not (container HEALTHCHECK)
    python -m finai.ai.capabilities --check --smoke   # also convert a tiny built-in sample

"Ready" means the worker can read digital PDFs and run OCR for the configured languages. Optional
parts (Presidio, extra languages) lower the status to `degraded`, they do not fail the check.
Heavy imports happen lazily inside each probe, and no probe reads customer data.
"""

from __future__ import annotations

import importlib.metadata as md
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path


def _ver(pkg: str) -> str | None:
    try:
        return md.version(pkg)
    except md.PackageNotFoundError:
        return None


def _has(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def artifacts_path() -> Path | None:
    v = os.environ.get("DOCLING_ARTIFACTS_PATH", "").strip()
    return Path(v) if v else None


def model_files_present() -> dict:
    """Which Docling model families exist locally (layout, tableformer, rapidocr models)."""
    out: dict = {
        "artifacts_path": None,
        "layout": False,
        "tableformer": False,
        "rapidocr_models": False,
    }
    ap = artifacts_path()
    roots: list[Path] = []
    if ap and ap.is_dir():
        out["artifacts_path"] = str(ap)
        roots.append(ap)
    hf = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    if hf.is_dir():
        roots.append(hf)
    for r in roots:
        names = " ".join(p.name.lower() for p in r.glob("*") if p.is_dir())
        out["layout"] |= "layout" in names or "docling-layout" in names
        out["tableformer"] |= "tableformer" in names or "docling-models" in names
    if _has("rapidocr"):
        try:
            import rapidocr

            mdir = Path(rapidocr.__file__).parent / "models"
            out["rapidocr_models"] = mdir.is_dir() and any(mdir.glob("*.onnx"))
        except Exception:  # noqa: BLE001
            pass
    return out


def tesseract_info() -> dict:
    from finai.ai.ocr import TesseractEngine, find_tesseract, tessdata_dir

    b = find_tesseract()
    td = tessdata_dir()
    info: dict = {
        "binary": b,
        "tessdata_dir": td,
        "languages": [],
        "tsv_config": bool(td and (Path(td) / "configs" / "tsv").exists()) if td else None,
    }
    if b:
        try:
            info["languages"] = sorted(TesseractEngine(b).languages())
        except Exception as e:  # noqa: BLE001
            info["error"] = type(e).__name__
    return info


def cache_dir_writable() -> dict:
    cands = [
        artifacts_path(),
        Path(os.environ.get("HF_HOME", "")) if os.environ.get("HF_HOME") else None,
        Path(tempfile.gettempdir()),
    ]
    res = {}
    for c in cands:
        if c is None:
            continue
        try:
            c.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=c):
                pass
            res[str(c)] = True
        except OSError:
            res[str(c)] = False
    return res


def memory_info() -> dict:
    try:
        import psutil

        vm = psutil.virtual_memory()
        return {
            "total_mb": round(vm.total / 2**20),
            "available_mb": round(vm.available / 2**20),
            "process_rss_mb": round(psutil.Process().memory_info().rss / 2**20),
        }
    except ImportError:
        return {}


def smoke_convert() -> dict:
    """Convert a tiny built-in digital PDF through Docling, and OCR a tiny image if an engine exists."""
    t0 = time.perf_counter()
    res: dict = {"docling_pdf": False, "ocr": False}
    try:
        from PIL import Image, ImageDraw

        from finai.ai.docread import ReadOptions, read_document

        pdf = _tiny_pdf()
        r = read_document("smoke.pdf", pdf, document_id="smoke-doc", parser="docling")
        res["docling_pdf"] = r.parser == "docling" and "Capability" in r.text()
        res["docling_text_layer_no_ocr"] = all(p.method == "text_layer" for p in r.pages)
        im = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(im).text((30, 60), "Capability Check 12345", fill="black")
        b = io.BytesIO()
        im.save(b, "PNG")
        r2 = read_document(
            "smoke.png",
            b.getvalue(),
            document_id="smoke-img",
            parser="docling",
            options=ReadOptions(preprocess=False),
        )
        res["ocr"] = "12345" in r2.text().replace(" ", "")
        res["ocr_engine"] = r2.engine
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {str(e)[:120]}"
    res["seconds"] = round(time.perf_counter() - t0, 2)
    return res


def _tiny_pdf() -> bytes:
    body = "BT /F1 18 Tf 72 720 Td (Capability check page one. Synthetic text for readiness.) Tj ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()
    return bytes(out)


def capability_report(*, smoke: bool = False) -> dict:
    wanted = [
        x.strip() for x in os.environ.get("FINAI_OCR_LANGS", "en,hi,gu").split(",") if x.strip()
    ]
    tess = tesseract_info()
    rapid = _has("rapidocr") or _has("rapidocr_onnxruntime")
    models = model_files_present()
    docling_ok = _has("docling")
    cache = cache_dir_writable()
    engines = []
    if rapid:
        engines.append("rapidocr")
    if tess["binary"] and tess["languages"]:
        engines.append("tesseract")
    langs = set()
    if rapid:
        langs.add("en")
    langs |= set(tess["languages"])
    problems, degraded = [], []
    if not docling_ok:
        problems.append("docling_not_installed")
    if not engines:
        problems.append("no_ocr_engine")
    if docling_ok and not (models["layout"] and models["tableformer"]):
        degraded.append("docling_models_not_found_locally_will_download_on_first_use")
    for lg in wanted:
        if lg not in langs:
            degraded.append(f"language_{lg}_unavailable")
    if tess["tsv_config"] is False:
        degraded.append("tessdata_missing_configs_tsv_docling_tesseract_will_fail")
    if not _has("presidio_analyzer"):
        degraded.append("presidio_missing")
    if not any(cache.values()):
        problems.append("no_writable_cache_dir")
    rep = {
        "python": sys.version.split()[0],
        "docling": _ver("docling"),
        "docling_core": _ver("docling-core"),
        "docling_ibm_models": _ver("docling-ibm-models"),
        "rapidocr": _ver("rapidocr") or _ver("rapidocr-onnxruntime"),
        "onnxruntime": _ver("onnxruntime"),
        "torch": _ver("torch"),
        "pypdfium2": _ver("pypdfium2"),
        "presidio": _ver("presidio-analyzer"),
        "tesseract": tess,
        "ocr_engines": engines,
        "languages_available": sorted(langs),
        "languages_wanted": wanted,
        "models": models,
        "writable_dirs": cache,
        "memory": memory_info(),
        "parser_mode": os.environ.get("FINAI_PARSER", "auto"),
        "problems": problems,
        "degraded": degraded,
    }
    if smoke and not problems:
        rep["smoke"] = smoke_convert()
        if not rep["smoke"].get("docling_pdf"):
            problems.append("smoke_conversion_failed")
    rep["status"] = "not_ready" if problems else ("degraded" if degraded else "ready")
    return rep


def summary(rep: dict | None = None) -> str:
    """One short string for the worker heartbeat's `ocr_engine` column."""
    r = rep or capability_report()
    return (
        f"docling={r['docling'] or 'no'};engines={'+'.join(r['ocr_engines']) or 'none'};"
        f"langs={','.join(r['languages_available'])};{r['status']}"[:200]
    )


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    rep = capability_report(smoke="--smoke" in argv)
    print(json.dumps(rep, indent=2, default=str))
    if "--check" in argv:
        return 0 if rep["status"] in ("ready", "degraded") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
