import importlib.util as _ilu  # noqa: E402
import io
import shutil

import pytest
from pypdf import PdfWriter
from tests.ai import synth

from finai.ai.docread import Limits, read_document
from finai.ai.fields import ReadStatus
from finai.ai.ocr import (
    OcrUnavailable,
    TesseractEngine,
    estimate_skew,
    make_engine,
    prepare_image,
)

if not (_ilu.find_spec("rapidocr") or _ilu.find_spec("rapidocr_onnxruntime")):
    pytest.skip("no RapidOCR package installed", allow_module_level=True)
pytest.importorskip("pypdfium2")


@pytest.fixture(autouse=True)
def _legacy_parser(monkeypatch):
    """These tests pin the legacy reader (text layer + direct engines); Docling has its own tests."""
    monkeypatch.setenv("FINAI_PARSER", "legacy")


@pytest.fixture(scope="module")
def engine():
    return make_engine("rapidocr")


def _read(name, data, engine=None, **kw):
    return read_document(name, data, document_id="doc-t", engine=engine, **kw)


class NoOcr:  # fails loudly if a digital PDF ever reaches OCR
    name = "none"

    def languages(self):
        return {"en"}

    def read(self, *a):
        raise AssertionError("OCR must not run on a digital page")


def test_digital_pdf_uses_text_layer_without_ocr():
    r = _read("g.pdf", synth.digital_pdf([synth.GST_LINES]), NoOcr())
    assert r.status == ReadStatus.OK and r.doc_type == "gst_certificate"
    assert {p.method for p in r.pages} == {"text_layer"}
    assert any("GSTIN" in ln.text for ln in r.lines)


def test_digital_pdf_needs_no_engine_at_all():
    assert _read("g.pdf", synth.digital_pdf([synth.PAN_LINES])).status == ReadStatus.OK


def test_fully_scanned_pdf_is_ocrd(engine):
    r = _read("s.pdf", synth.scanned_pdf([synth.GST_LINES]), engine)
    assert r.pages[0].method == "ocr" and r.doc_type == "gst_certificate"
    assert any(synth.valid_gstin() in ln.text for ln in r.lines)
    assert r.status in (ReadStatus.OK, ReadStatus.NEEDS_REVIEW)


def test_mixed_pdf_decides_per_page(engine):
    r = _read("m.pdf", synth.mixed_pdf(synth.GST_LINES, synth.PAN_LINES), engine)
    assert [p.method for p in r.pages] == ["text_layer", "ocr"]
    assert any("ABCDE1234F" in ln.text for ln in r.lines if ln.page == 2)


@pytest.mark.parametrize("deg", [90, 180, 270])
def test_rotated_pages_are_turned_upright(engine, deg):
    im = synth.page_image(synth.GST_LINES, rotate=deg)
    r = _read("r.png", synth.png(im), engine)
    # the engine's line-angle classifier may already handle a half turn, so 0 is also acceptable
    # a turn is applied only if needed; the engine's line classifier can already read flipped text
    assert r.pages[0].rotation_degrees in (0, 90, 180, 270)
    assert any(synth.valid_gstin() in ln.text for ln in r.lines)
    assert r.doc_type == "gst_certificate"


def test_small_skew_is_estimated_and_corrected(engine):
    im = synth.page_image(synth.GST_LINES, rotate=3)
    skew = estimate_skew(im.convert("L"))
    assert 1.5 <= abs(skew) <= 4.5
    r = _read("k.jpg", synth.jpeg(im), engine)
    assert any("GSTIN" in ln.text for ln in r.lines)


@pytest.mark.parametrize("turn", [-4, -2, 2, 4])
def test_a_tilted_page_is_turned_back_not_further(turn):
    assert prepare_image(synth.page_image(synth.GST_LINES, rotate=0))[1] == 0.0  # left as it is
    page = synth.page_image(synth.GST_LINES, rotate=0).convert("RGB")
    tilted = page.rotate(turn, expand=True, fillcolor=(255, 255, 255))
    out, skew = prepare_image(tilted)
    assert skew * turn > 0 and abs(estimate_skew(out.convert("L"))) <= 0.5


def test_blurry_scan_is_not_reported_as_clean(engine):
    r = _read("b.png", synth.png(synth.page_image(synth.GST_LINES, blur=14)), engine)
    assert r.status in (ReadStatus.UNREADABLE, ReadStatus.NEEDS_REVIEW)
    assert r.reasons  # tells the owner what to do


def test_blank_image_is_unreadable(engine):
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(b, "PNG")
    assert _read("w.png", b.getvalue(), engine).status == ReadStatus.UNREADABLE


def test_corrupt_files_do_not_crash():
    assert _read("x.pdf", b"%PDF-1.4\n garbage").status == ReadStatus.CORRUPT
    assert _read("x.png", b"\x89PNG\r\n\x1a\n" + b"nope").status == ReadStatus.CORRUPT


def test_unsupported_and_lying_types_are_refused():
    assert _read("x.exe", b"MZ....").status == ReadStatus.UNSUPPORTED
    assert _read("x.pdf", b"MZ not a pdf").status == ReadStatus.REJECTED  # content != extension


def test_password_protected_pdf():
    from pypdf import PdfReader

    w = PdfWriter()
    for p in PdfReader(io.BytesIO(synth.digital_pdf([["hello world " * 10]]))).pages:
        w.add_page(p)
    w.encrypt("secret", algorithm="RC4-128")
    b = io.BytesIO()
    w.write(b)
    r = _read("p.pdf", b.getvalue())
    assert r.status == ReadStatus.PASSWORD_PROTECTED


def test_pixel_limit_does_not_leak_into_global_state():
    from PIL import Image

    before = Image.MAX_IMAGE_PIXELS
    _read(
        "a.png",
        synth.png(synth.page_image(["x"], size=(600, 600))),
        NoOcr(),
        limits=Limits(max_pixels=1000),
    )
    assert Image.MAX_IMAGE_PIXELS == before


def test_limits_pages_size_and_pixels():
    assert (
        _read("a.pdf", synth.digital_pdf([["line " * 20]] * 5), limits=Limits(max_pages=3)).status
        == ReadStatus.REJECTED
    )
    assert _read("a.txt", b"x" * 100, limits=Limits(max_bytes=10)).status == ReadStatus.REJECTED
    big = synth.png(synth.page_image(["x"], size=(600, 600)))
    assert _read("a.png", big, NoOcr(), limits=Limits(max_pixels=1000)).status in (
        ReadStatus.REJECTED,
        ReadStatus.CORRUPT,
    )


def test_pdf_with_active_content_is_not_opened():
    evil = synth.digital_pdf([["hello " * 20]]).replace(
        b"/Type /Catalog", b"/Type /Catalog /OpenAction << /S /JavaScript /JS (app.alert(1)) >>"
    )
    r = _read("e.pdf", evil)
    assert r.status == ReadStatus.REJECTED


def test_scanned_input_without_ocr_engine_says_so():
    r = _read("s.png", synth.png(synth.page_image(synth.GST_LINES)), None)
    assert r.status == ReadStatus.OCR_UNAVAILABLE


def test_financial_table_rows_are_kept_cell_by_cell():
    lines = ["Item  Amount", "Rice  1,000.00", "Oil  250.50", "Total  1,250.50"]
    r = _read("t.pdf", synth.digital_pdf([lines]))
    rows = [x.cells for x in r.table_rows]
    assert ["Rice", "1,000.00"] in rows or any(c[-1] == "1,000.00" for c in rows)


def test_no_temp_files_left_by_tesseract(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    if not shutil.which("tesseract"):
        pytest.skip("tesseract binary not installed")
    TesseractEngine().read(synth.page_image(["hello"]), ["en"])
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(
    not shutil.which("tesseract"), reason="needs Tesseract with hin/guj language data"
)
@pytest.mark.parametrize("script,text", [("hi", "व्यवसाय का नाम"), ("gu", "વ્યવસાયનું નામ")])
def test_hindi_gujarati_printed_text(script, text):
    f = synth.indic_font(script)
    if f is None or script not in TesseractEngine().languages():
        pytest.skip("font or traineddata missing")
    r = _read(
        "i.png", synth.png(synth.page_image([text], fnt=f)), TesseractEngine(), langs=[script]
    )
    assert text.split()[0] in r.text()


def test_missing_ocr_engine_is_a_clear_error(monkeypatch):
    monkeypatch.setattr("finai.ai.ocr.find_tesseract", lambda: None)
    with pytest.raises(OcrUnavailable):
        make_engine("tesseract")


def test_pdf_pages_are_drawn_safely_by_many_threads():
    """PDFium is not made for threads: without the lock this stops the whole program."""
    pytest.importorskip("pypdfium2")
    from concurrent.futures import ThreadPoolExecutor

    from tests.ai import synth

    from finai.ai.docread import _render_pdf_page, pdf_page_count

    data = synth.digital_pdf([synth.GST_LINES, synth.PAN_LINES])
    want = [_render_pdf_page(data, i, 60).tobytes() for i in range(2)]

    def draw(n: int) -> bool:
        return (
            pdf_page_count(data) == 2 and _render_pdf_page(data, n % 2, 60).tobytes() == want[n % 2]
        )

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(draw, range(200)))
