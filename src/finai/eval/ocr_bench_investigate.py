"""Why did scanned PDFs read worse than the same image as PNG? Measurements, not guesses.

Hypotheses tested on 4 synthetic English documents (clean render):
 H1 PDF rasterisation DPI (72/100/150/200/300) starves the OCR of pixels.
 H2 Lossy (JPEG) embedding in the PDF.
 H3 Docling's PDF pipeline treats a page-sized scan as one Picture (layout), losing tables/reading
    order, independent of resolution; its `images_scale` does not fix that.
Compared: the old reader (Docling PDF route, images_scale 1) vs the new reader (rasterise at 200 dpi,
preprocess, Docling image route).
"""

from __future__ import annotations

import io
import tempfile
import time
from pathlib import Path


def _fields_hit(fields: dict, text: str) -> float:
    from finai.eval.ocr_bench import field_acc

    return field_acc(fields, text)


def run(md: list[str]) -> dict:
    from finai.agent1.ocr_reader import DoclingOcrBackend
    from finai.ai import docling_reader as dl
    from finai.ai.docread import ReadOptions, _render_pdf_page, read_document
    from finai.ai.ocr import RapidOcrEngine, prepare_image
    from finai.eval import synth_docs as sd

    docs = [
        sd.make_doc(t, "en")
        for t in ("pan_card", "gst_certificate", "udyam_registration", "bank_statement")
    ]
    imgs = {d.doc_id: sd.render_png(d) for d in docs}
    res: dict = {"H1_dpi": {}, "H2_jpeg": {}, "H3_docling": {}}
    eng = RapidOcrEngine()

    def direct_text(im) -> str:
        p, _ = prepare_image(im)
        return " ".join(ln.text for ln in eng.read(p, ["en"]))

    # H1: render DPI of a 150-dpi scanned PDF, direct RapidOCR (isolates resolution from Docling)
    for dpi in (72, 100, 150, 200, 300):
        accs = []
        for d in docs:
            pdf = sd.scanned_pdf([imgs[d.doc_id]], 150)
            accs.append(_fields_hit(d.fields, direct_text(_render_pdf_page(pdf, 0, dpi))))
        res["H1_dpi"][dpi] = round(sum(accs) / len(accs), 3)
    from pypdf import PdfReader as _PR

    from finai.ai.docling_reader import native_dpi

    pdf0 = sd.scanned_pdf([imgs[docs[0].doc_id]], 150)
    nd = native_dpi(_PR(io.BytesIO(pdf0)).pages[0])
    accs = [
        _fields_hit(
            d.fields, direct_text(_render_pdf_page(sd.scanned_pdf([imgs[d.doc_id]], 150), 0, nd))
        )
        for d in docs
    ]
    res["H1_dpi"][f"native({nd})"] = round(sum(accs) / len(accs), 3)
    res["H1_dpi"]["png_original_1240px"] = round(
        sum(_fields_hit(d.fields, direct_text(imgs[d.doc_id])) for d in docs) / len(docs), 3
    )
    # H2: lossless vs JPEG-embedded (q90, q60), rendered at 200 dpi, direct RapidOCR
    for label, jpeg, q in (
        ("lossless_flate", False, 90),
        ("jpeg_q90", True, 90),
        ("jpeg_q75_old_default", True, 75),
        ("jpeg_q60", True, 60),
    ):
        accs = [
            _fields_hit(
                d.fields,
                direct_text(
                    _render_pdf_page(
                        sd.scanned_pdf([imgs[d.doc_id]], 150, jpeg=jpeg, quality=q), 0, 200
                    )
                ),
            )
            for d in docs
        ]
        res["H2_jpeg"][label] = round(sum(accs) / len(accs), 3)
    # H3: Docling itself. old = PDF route at images_scale 1.0 ; native2.78 ; new reader (rasterise)
    rows = {
        "png_old_backend": [],
        "pdf_old_backend": [],
        "pdf_jpeg75_old_backend": [],
        "pdf_native_scale1": [],
        "pdf_native_scale2.78": [],
        "png_new_reader": [],
        "pdf_new_reader": [],
        "pdf_jpeg75_new_reader": [],
    }
    tables_found = {k: 0 for k in rows}
    old = DoclingOcrBackend("rapidocr")
    for d in docs:
        png = sd.to_png(imgs[d.doc_id])
        pdf = sd.scanned_pdf([imgs[d.doc_id]], 150)
        pdf75 = sd.scanned_pdf([imgs[d.doc_id]], 150, jpeg=True, quality=75)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pp, pf, pj = Path(tmp) / "a.png", Path(tmp) / "a.pdf", Path(tmp) / "b.pdf"
            pp.write_bytes(png)
            pf.write_bytes(pdf)
            pj.write_bytes(pdf75)
            for key, path in (
                ("png_old_backend", pp),
                ("pdf_old_backend", pf),
                ("pdf_jpeg75_old_backend", pj),
            ):
                try:
                    pages = old.read(path)
                    rows[key].append(
                        _fields_hit(d.fields, " ".join(" ".join(p.lines) for p in pages))
                    )
                except Exception:  # noqa: BLE001
                    rows[key].append(0.0)
        for key, scale in (("pdf_native_scale1", 1.0), ("pdf_native_scale2.78", 2.78)):
            r = (
                dl._converter("ocr", "rapidocr", ("en",), scale)
                .convert(dl._stream("d.pdf", pdf))
                .document
            )
            txt = (
                " ".join(t.text for t in r.texts)
                + " "
                + " ".join(c.text for tb in r.tables for row in tb.data.grid for c in row)
            )
            rows[key].append(_fields_hit(d.fields, txt))
            tables_found[key] += len(r.tables) > 0
            res["H3_docling"].setdefault("picture_only_pages", {}).setdefault(key, 0)
            res["H3_docling"]["picture_only_pages"][key] += int(
                len(r.pictures) > 0 and not r.tables and len(r.pictures) == 1
            )
        for key, name, data in (
            ("png_new_reader", "a.png", png),
            ("pdf_new_reader", "a.pdf", pdf),
            ("pdf_jpeg75_new_reader", "b.pdf", pdf75),
        ):
            r = read_document(
                name,
                data,
                document_id="inv-doc",
                parser="docling",
                options=ReadOptions(engine="rapidocr"),
            )
            rows[key].append(_fields_hit(d.fields, r.text()))
            tables_found[key] += len(r.tables) > 0
    res["H3_docling"]["field_acc"] = {k: round(sum(v) / max(len(v), 1), 3) for k, v in rows.items()}
    res["H3_docling"]["documents_with_table_detected"] = tables_found
    res["n_docs"] = len(docs)
    f = res["H3_docling"]["field_acc"]
    md += [
        "## Investigation: PNG vs scanned-PDF accuracy gap",
        "",
        "Earlier report (docs/ocr-accuracy.md): PNG 1.00 vs scanned PDF 0.895 value-exact. Re-measured here on "
        f"{res['n_docs']} synthetic documents (field exact match), REAL engines.",
        "",
        "| hypothesis | measurement | result |",
        "|---|---|---|",
        f"| H1 raster DPI (direct RapidOCR on pdfium render of the 150-dpi scan) | field acc by dpi | {res['H1_dpi']} |",
        f"| H2 JPEG vs lossless embedding | field acc | {res['H2_jpeg']} |",
        f"| H3 old reader (Docling PDF route, images_scale 1.0): PNG vs lossless PDF vs JPEG-q75 PDF (the old synthetic default) | field acc | png {f['png_old_backend']}, pdf {f['pdf_old_backend']}, pdf-jpeg75 {f['pdf_jpeg75_old_backend']} |",
        f"| H3b Docling PDF route, images_scale 1.0 / 2.78 | field acc | {f['pdf_native_scale1']} / {f['pdf_native_scale2.78']} |",
        f"| tables detected (of {res['n_docs']}; only the bank statement has one) | PDF native 1.0 / 2.78, new reader png / pdf | "
        f"{tables_found['pdf_native_scale1']} / {tables_found['pdf_native_scale2.78']}, {tables_found['png_new_reader']} / {tables_found['pdf_new_reader']} |",
        f"| Fix: rasterise at the scan's native dpi, preprocess, Docling image route | field acc png / lossless pdf / jpeg75 pdf | {f['png_new_reader']} / {f['pdf_new_reader']} / {f['pdf_jpeg75_new_reader']} |",
        "",
    ]
    res["generated"] = time.strftime("%Y-%m-%d")
    return res
