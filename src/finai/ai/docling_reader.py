"""Docling as the PRIMARY document parser (ADR-0022). Heavy imports are lazy; the Vercel API never
imports this module (it is only reached from `read_document` inside the worker).

Routes, decided per page from what the file actually contains:
- digital page (text layer): Docling layout + TableFormer over the native text, OCR OFF;
- scanned page: Docling OCR (full-page mode) with an engine chosen by `select_engine`;
- images: preprocess (EXIF, orientation, deskew, contrast) then Docling OCR;
- unreadable or low-confidence output: marked `needs_review` / `unreadable` by `docread._finish`
  with an owner-safe reason.
The result is the existing `ReadDocument`, enriched (tables, headings, regions, key values, parser,
engine). Any Docling failure returns None so `read_document` falls back to the legacy reader.
"""

from __future__ import annotations

import io
import math
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from finai.ai import docread as dr
from finai.ai.engine_select import select_engine
from finai.ai.fields import PageRead, ReadStatus
from finai.ai.ocr import (
    LANG_TESSERACT,
    OcrLine,
    OcrUnavailable,
    find_tesseract,
    group_lines,
    prepare_image,
    tessdata_dir,
)

_CONVERTERS: dict = {}
KV_LINE = re.compile(r"^\s*([A-Za-z][\w /().&-]{1,40}?)\s*:\s*(\S.{0,200})$")


# ------------------------------------------------------------------ switches
def docling_importable() -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec("docling") is not None
    except (ImportError, ValueError):
        return False


def wanted(mode: str | None) -> bool:
    mode = (mode or os.environ.get("FINAI_PARSER", "auto")).lower()
    if mode == "legacy":
        return False
    return docling_importable()


def artifacts_path() -> str | None:
    v = os.environ.get("DOCLING_ARTIFACTS_PATH", "").strip()
    return v if v and Path(v).is_dir() else None


def available_engines() -> set[str]:
    import importlib.util

    out = set()
    if any(importlib.util.find_spec(m) for m in ("rapidocr", "rapidocr_onnxruntime")):
        out.add("rapidocr")
    if find_tesseract():
        out.add("tesseract")
    return out


# Docling draws the page again at this size for OCR. Its default (3) made 58 million pixels of a page we
# already scaled to 3000: too much for a 4 GB reader, and no more accurate (docs/ocr-accuracy.md).
OCR_SCALE = float(os.environ.get("FINAI_OCR_SCALE", "2"))


# ------------------------------------------------------------------ converters (cached: cold start is slow)
def _converter(kind: str, engine: str | None, langs: tuple[str, ...], scale: float):
    key = (kind, engine, langs, round(scale, 2))
    if key in _CONVERTERS:
        return _CONVERTERS[key]
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        OcrMode,
        PdfPipelineOptions,
        RapidOcrOptions,
        TesseractCliOcrOptions,
    )
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    kw = {"artifacts_path": artifacts_path()} if artifacts_path() else {}
    if kind == "digital":  # native text + layout + tables, no OCR
        opts = PdfPipelineOptions(do_ocr=False, do_table_structure=True, images_scale=1.0, **kw)
    else:
        if engine == "tesseract":
            _keep_page_direction()
            td = tessdata_dir()
            ocr = TesseractCliOcrOptions(
                lang=[LANG_TESSERACT[lg] for lg in langs if lg in LANG_TESSERACT] or ["eng"],
                tesseract_cmd=find_tesseract() or "tesseract",
                path=td,
                scale=OCR_SCALE,
                mode=OcrMode.FULL_PAGE,
            )
        else:
            ocr = RapidOcrOptions(lang=["en"], mode=OcrMode.FULL_PAGE)
        opts = PdfPipelineOptions(
            do_ocr=True, ocr_options=ocr, do_table_structure=True, images_scale=scale, **kw
        )
    conv = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=opts),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=opts),
        }
    )
    _CONVERTERS[key] = conv
    return conv


def _keep_page_direction() -> None:
    """Docling turns the page once more on Tesseract's guess, even when Tesseract itself is unsure, and a
    short upright page came out upside down. `orient` has already made the page upright by then."""
    from docling.models.stages.ocr import tesseract_ocr_cli_model as m

    if not hasattr(m, "_parse_orientation"):  # Docling is pinned; a new version needs a new look
        raise RuntimeError("Docling changed how it turns pages: review _keep_page_direction")
    m._parse_orientation = lambda _osd: 0


def _stream(name: str, data: bytes):
    from docling.datamodel.base_models import DocumentStream

    return DocumentStream(name=name, stream=io.BytesIO(data))


# ------------------------------------------------------------------ orientation
def _osd_rotation(img) -> int | None:
    """Tesseract OSD: clockwise degrees needed to make the page upright, None if unsure."""
    b = find_tesseract()
    if not b:
        return None
    td = tessdata_dir()
    with tempfile.TemporaryDirectory(prefix="kycbot-osd-", ignore_cleanup_errors=True) as d:
        p = Path(d) / "p.png"
        img.save(p)
        try:
            out = subprocess.run(  # noqa: S603 - fixed argv
                [
                    b,
                    str(p),
                    "stdout",
                    "--psm",
                    "0",
                    "-l",
                    "osd",
                    *(["--tessdata-dir", td] if td else []),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            return None
    rot = re.search(r"Rotate:\s*(\d+)", out)
    conf = re.search(r"Orientation confidence:\s*([\d.]+)", out)
    if rot and conf and float(conf.group(1)) >= 1.5:
        return int(rot.group(1))
    return None


def orient(img, langs: list[str]):
    """Upright the image: OSD first, else score 4 rotations with the fast direct engine. OSD can be
    sure and wrong on a short page with a slanted watermark, so turning a page is always scored."""
    rot = _osd_rotation(img)
    if rot != 0:
        turns = (0, 90, 180, 270) if rot is None else (0, rot)
        try:
            from finai.ai.ocr import make_engine

            eng = make_engine("auto", langs)
            best = (-1.0, 0)
            small = img.copy()
            small.thumbnail((1400, 1400))
            for r in turns:
                im = small if r == 0 else small.rotate(-r, expand=True, fillcolor=(255, 255, 255))
                lines = eng.read(im, langs)
                mean = sum(ln.conf for ln in lines) / len(lines) if lines else 0.0
                sc = dr._orientation_score(lines, mean)
                if sc > best[0]:
                    best = (sc, r)
            rot = best[1]
        except OcrUnavailable:
            rot = rot or 0
    return (img if not rot else img.rotate(-rot, expand=True, fillcolor=(255, 255, 255))), rot


def page_langs(img, langs: list[str]) -> list[str]:
    """English only for a page that is plainly English. With Hindi and Gujarati switched on as well,
    Tesseract confuses O with 0 and I with 1 on English papers. Any doubt keeps every language."""
    from finai.ai.ocr import TesseractEngine

    if "en" not in langs or len(langs) < 2 or not find_tesseract():
        return langs
    small = img.copy()
    small.thumbnail((1400, 1400))
    try:
        words = [w.text for w in TesseractEngine().read_words(small, langs) if w.conf >= 0.6]
    except OcrUnavailable:
        return langs
    latin = sum(len(re.findall(r"[A-Za-z]", w)) >= 3 for w in words)
    other = any(sum(ord(c) >= 0x0900 for c in w) >= 3 for w in words)
    return langs if other or latin < 10 else ["en"]


# ------------------------------------------------------------------ DoclingDocument -> ReadDocument
def _norm_bbox(bbox, page_size):
    try:
        w, h = page_size.width, page_size.height
        b = bbox.to_top_left_origin(h) if hasattr(bbox, "to_top_left_origin") else bbox
        c = lambda v: max(0.0, min(1.0, v))  # noqa: E731
        return (
            round(c(b.l / w), 4),
            round(c(b.t / h), 4),
            round(c(b.r / w), 4),
            round(c(b.b / h), 4),
        )
    except Exception:  # noqa: BLE001
        return None


def _ingest(
    doc: dr.ReadDocument,
    result,
    method_for_page: dict[int, str],
    page_map: dict[int, int],
    engine: str | None,
    line_state: dict,
) -> None:
    """Add one Docling ConversionResult to `doc`. `page_map` maps Docling page -> real page."""
    from docling_core.types.doc import DocItemLabel

    d = result.document
    scores = getattr(getattr(result, "confidence", None), "pages", None) or {}
    pages_seen = sorted(d.pages)
    for n in pages_seen:
        real = page_map.get(n, n)
        method = method_for_page.get(real, "ocr")
        ocr_score = getattr(scores.get(n), "ocr_score", None)
        ocr_score = (
            None
            if ocr_score is None or (isinstance(ocr_score, float) and math.isnan(ocr_score))
            else float(ocr_score)
        )
        line_state.setdefault("pages", {})[real] = {
            "method": method,
            "conf": ocr_score if method == "ocr" else None,
        }
    tcount = len(doc.tables)
    seen: set[str] = set()
    got_cells: set[int] = set()
    # 1) per-line text with its own bbox and confidence: the clusters keep Docling's original cells,
    #    whereas layout items merge a paragraph into one text block (which breaks field-per-line).
    for pg in getattr(result, "pages", []) or []:
        asm = getattr(pg, "assembled", None)
        if asm is None or pg.size is None:
            continue
        real = page_map.get(pg.page_no, pg.page_no)
        method = method_for_page.get(real, "ocr")
        for el in asm.elements:
            if type(el).__name__ == "Table":
                continue
            for c in getattr(el.cluster, "cells", []) or []:
                t = (c.text or "").strip()
                if not t:
                    continue
                box = c.rect.to_bounding_box()
                nb = _norm_bbox(box, pg.size)
                key = (real, t, tuple(round(v, 2) for v in nb) if nb else None)
                if key in line_state.setdefault("seen_cells", set()):
                    continue  # overlapping layout clusters can carry the same cell twice
                line_state["seen_cells"].add(key)
                cf = getattr(c, "confidence", None)
                conf = (
                    None
                    if method == "text_layer"
                    else (float(cf) if cf is not None else line_state["pages"][real]["conf"])
                )
                got_cells.add(real)
                if engine == "tesseract" and method == "ocr" and nb:  # single words, joined later
                    words = line_state.setdefault("words", {}).setdefault(real, [])
                    words.append(OcrLine(t, conf or 0.0, nb))
                    line_state.setdefault("aspect", {})[real] = pg.size.height / pg.size.width
                    continue
                line_state["lines"].append((real, t, method, conf, nb))
    # 2) tables, headings, regions from the structured items
    for item in [it for it, _ in d.iterate_items()] + list(d.texts):
        ref = getattr(item, "self_ref", None)
        if ref is not None:
            if ref in seen:
                continue
            seen.add(ref)
        prov = getattr(item, "prov", None) or []
        if not prov:
            continue
        n = prov[0].page_no
        real = page_map.get(n, n)
        method = method_for_page.get(real, "ocr")
        size = d.pages[n].size if n in d.pages else None
        bbox = _norm_bbox(prov[0].bbox, size) if size else None
        label = getattr(item, "label", None)
        conf = line_state["pages"][real]["conf"]
        if type(item).__name__ == "TableItem":
            grid = [[(c.text or "").strip() for c in row] for row in item.data.grid]
            hdr = sum(
                1
                for row in item.data.grid
                if row and all(getattr(c, "column_header", False) for c in row)
            )
            cells = [
                dr.TableCell(
                    row=r_i,
                    col=c_i,
                    text=(c.text or "").strip(),
                    header=bool(getattr(c, "column_header", False)),
                )
                for r_i, row in enumerate(item.data.grid)
                for c_i, c in enumerate(row)
            ]
            tid = f"{doc.document_id}:v{doc.version}:t{tcount}"
            tcount += 1
            doc.tables.append(
                dr.Table(
                    table_id=tid,
                    page=real,
                    n_rows=len(grid),
                    n_cols=max((len(r) for r in grid), default=0),
                    header_rows=hdr,
                    grid=grid,
                    cells=cells,
                    bbox=bbox,
                )
            )
            doc.regions.append(
                dr.Region(region_id=f"r{len(doc.regions)}", page=real, kind="table", bbox=bbox)
            )
            y0 = bbox[1] if bbox else 0.0
            for i, row in enumerate(grid):
                if any(row):
                    tb = (bbox[0], y0 + i * 1e-5, bbox[2], bbox[3]) if bbox else None
                    line_state["lines"].append((real, "  ".join(c for c in row), method, conf, tb))
            continue
        text = (getattr(item, "text", "") or "").strip()
        if not text:
            continue
        kind = getattr(label, "value", str(label))
        doc.regions.append(
            dr.Region(
                region_id=f"r{len(doc.regions)}",
                page=real,
                kind=kind,
                bbox=bbox,
                text_preview=text[:40],
            )
        )
        if label in (DocItemLabel.SECTION_HEADER, DocItemLabel.TITLE):
            doc.headings.append(
                dr.Heading(page=real, level=getattr(item, "level", 1) or 1, text=text, bbox=bbox)
            )
        if real not in got_cells:  # no per-line cells for this page: fall back to the item text
            line_state["lines"].append((real, text, method, conf, bbox))


def _finalise(doc: dr.ReadDocument, state: dict, langs: list[str], engine: str | None) -> None:
    per_page_no: dict[int, int] = {}
    for real, words in state.get("words", {}).items():
        for ln in group_lines(words, 1.5 * state["aspect"][real]):
            state["lines"].append((real, ln.text, "ocr", ln.conf, ln.bbox))

    def pos(x):  # page, then top edge (rounded so one row is one band), then left edge
        b = x[4]
        return (x[0], round(b[1], 3) if b else 0.0, b[0] if b else 0.0)

    for real, text, method, conf, bbox in sorted(state["lines"], key=pos):
        per_page_no[real] = per_page_no.get(real, 0) + 1
        doc.lines.append(
            dr.Line(
                page=real,
                line=per_page_no[real],
                text=text,
                method=method,
                conf=None if conf is None else round(conf, 3),
                bbox=bbox,
            )
        )
        m = KV_LINE.match(text)
        if m and method in ("text_layer", "ocr"):
            doc.key_values.append(
                dr.KeyValue(
                    page=real,
                    key=m.group(1).strip(),
                    value=m.group(2).strip(),
                    bbox=bbox,
                    source="label_pattern",
                )
            )
    for real in sorted(state["pages"]):
        info = state["pages"][real]
        n = per_page_no.get(real, 0)
        text = " ".join(ln.text for ln in doc.lines if ln.page == real)
        if info["method"] == "text_layer":
            doc.pages.append(
                PageRead(
                    page=real,
                    method="text_layer" if n else "none",
                    line_count=n,
                    quality="ok" if n else "unreadable",
                    languages=dr.detect_scripts(text),
                )
            )
        else:
            conf = info["conf"]
            quality = (
                "unreadable"
                if not n
                else ("low" if (conf is not None and conf < dr.LEGIBILITY_MIN) or n < 2 else "ok")
            )
            doc.pages.append(
                PageRead(
                    page=real,
                    method="ocr" if n else "none",
                    line_count=n,
                    mean_confidence=None if conf is None else round(conf, 3),
                    rotation_degrees=info.get("rot", 0),
                    deskew_degrees=round(info.get("skew", 0.0), 1),
                    quality=quality,
                    languages=dr.detect_scripts(text) if text else [],
                )
            )
    doc.pages.sort(key=lambda p: p.page)


# ------------------------------------------------------------------ main entry
def _pick_engine(opts: dr.ReadOptions, quality: str, langs: list[str] | None = None) -> str:
    avail = available_engines()
    if opts.engine in avail:
        return opts.engine  # type: ignore[return-value]
    try:
        return select_engine(langs or opts.langs, quality, available=avail).engine
    except ValueError as e:
        raise OcrUnavailable(str(e)) from e


def read_with_docling(
    name: str, data: bytes, ext: str, base: dict, limits: dr.Limits, opts: dr.ReadOptions
) -> dr.ReadDocument | None:
    """Returns a ReadDocument, or None when Docling cannot be used (caller falls back to legacy)."""
    t0 = time.perf_counter()
    doc = dr.ReadDocument(**base, status=ReadStatus.OK, parser="docling")
    try:
        import importlib.metadata as md

        doc.parser_version = md.version("docling")
    except Exception:  # noqa: BLE001
        pass
    state: dict = {"lines": [], "pages": {}}
    langs = list(opts.langs)
    try:
        if ext == ".pdf":
            early = _read_pdf(doc, data, limits, opts, state, langs)
        else:
            early = _read_image(doc, data, limits, opts, state, langs)
        if early:
            return early
    except OcrUnavailable:
        return None
    except Exception:  # noqa: BLE001 - Docling/model failure: let the legacy reader try
        return None
    _finalise(doc, state, langs, doc.engine)
    doc = dr._finish(doc)
    confs = [p.mean_confidence for p in doc.pages if p.mean_confidence is not None]
    doc.reading_uncertainty = None if not confs else round(1 - sum(confs) / len(confs), 3)
    sc = dr_scores(doc)
    doc.quality_score = sc
    doc.elapsed_seconds = round(time.perf_counter() - t0, 2)
    return doc


def dr_scores(doc: dr.ReadDocument) -> float:
    vals = []
    for p in doc.pages:
        if p.method == "text_layer":
            vals.append(1.0)
        elif p.method == "ocr":
            vals.append((p.mean_confidence or 0.0) * (1.0 if p.quality == "ok" else 0.6))
        else:
            vals.append(0.0)
    return round(sum(vals) / len(vals), 3) if vals else 0.0


def native_dpi(page, floor: int = 150, ceil: int = 300) -> int | None:
    """Resolution of the page's embedded scan, from its pixel width vs page width in points.
    Rendering at that resolution avoids resampling the scan (up-sampling blurs small Indic glyphs)."""
    try:
        imgs = list(page.images)
        if not imgs:
            return None
        px = max(i.image.size[0] for i in imgs)
        return int(max(floor, min(ceil, round(px / float(page.mediabox.width) * 72))))
    except Exception:  # noqa: BLE001
        return None


def _read_pdf(doc, data, limits, opts, state, langs):
    from pypdf import PdfReader

    base = {k: getattr(doc, k) for k in ("document_id", "version", "sha256")}
    if dr._pdf_active_content(data):
        return dr._fail(
            base, ReadStatus.REJECTED, "This PDF contains active content and was not opened."
        )
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        return dr._fail(
            base,
            ReadStatus.PASSWORD_PROTECTED,
            "This PDF is password protected. Please upload an unlocked copy.",
        )
    n = len(reader.pages)
    if n == 0 or n > limits.max_pages:
        return dr._fail(base, ReadStatus.REJECTED, f"PDFs may have 1 to {limits.max_pages} pages.")
    kinds: dict[int, str] = {}
    for i, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        hidden = bool(text) and dr.has_invisible_text(page)
        if hidden and dr.HIDDEN_TEXT not in doc.warnings:
            doc.warnings.append(dr.HIDDEN_TEXT)
        digital = len(text) >= limits.min_text_chars and not hidden and not opts.force_ocr
        kinds[i] = "text_layer" if digital else "ocr"
    # contiguous runs of the same kind -> one Docling call each (mixed PDFs decide per page)
    runs, start = [], 1
    for i in range(2, n + 2):
        if i == n + 1 or kinds[i] != kinds[start]:
            runs.append((start, i - 1, kinds[start]))
            start = i
    engine_used = None
    for a, b, kind in runs:
        if kind == "text_layer":
            res = _converter("digital", None, (), 1.0).convert(
                _stream("doc.pdf", data), page_range=(a, b)
            )
            _ingest(doc, res, {p: "text_layer" for p in range(a, b + 1)}, {}, None, state)
        else:
            for pg in range(a, b + 1):  # rasterise at opts.dpi, then the same route as an image
                dpi = native_dpi(reader.pages[pg - 1]) if opts.dpi == dr.ReadOptions().dpi else None
                img = dr._render_pdf_page(data, pg - 1, dpi or opts.dpi)
                engine_used = _ocr_pil(doc, img, pg, opts, state, langs)
    doc.engine = engine_used
    return None


def _read_image(doc, data, limits, opts, state, langs):
    from PIL import Image

    base = {k: getattr(doc, k) for k in ("document_id", "version", "sha256")}
    old = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = limits.max_pixels
    try:
        probe = Image.open(io.BytesIO(data))
        w, h = probe.size
        if w * h > limits.max_pixels or getattr(probe, "n_frames", 1) > 1:
            return dr._fail(
                base, ReadStatus.REJECTED, "This image is too large or has several frames."
            )
        probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError:
        return dr._fail(base, ReadStatus.REJECTED, "This image is too large.")
    finally:
        Image.MAX_IMAGE_PIXELS = old
    doc.engine = _ocr_pil(doc, img, 1, opts, state, langs)
    return None


def _ocr_pil(doc, img, page_no: int, opts, state, langs) -> str:
    """Preprocess (EXIF, orientation, deskew, contrast) and OCR one page image through Docling."""
    skew = 0.0
    rot = 0
    if opts.preprocess:
        img, skew = prepare_image(img)
        img, rot = orient(img, langs)
        if rot:  # re-straighten after the turn (small residual skew)
            img, s2 = prepare_image(img)
            skew += s2
    else:
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    engine = _pick_engine(opts, "fair")
    if engine == "tesseract":
        langs = page_langs(img, langs)
        engine = _pick_engine(opts, "fair", langs)
    res = _converter("ocr", engine, tuple(langs), 1.0).convert(_stream("page.png", buf.getvalue()))
    _ingest(doc, res, {1: "ocr"}, {1: page_no}, engine, state)
    state["pages"][page_no].update(rot=rot, skew=skew)
    return engine


def mask_structures(doc: dr.ReadDocument, mask_fn) -> None:
    """Apply the privacy shield to every stored string in the enriched structures."""
    for t in doc.tables:
        t.grid = [[mask_fn(c) for c in row] for row in t.grid]
        for c in t.cells:
            c.text = mask_fn(c.text)
    for h in doc.headings:
        h.text = mask_fn(h.text)
    for r in doc.regions:
        r.text_preview = mask_fn(r.text_preview)
    for kv in doc.key_values:
        kv.value = mask_fn(kv.value)
        kv.key = mask_fn(kv.key)
