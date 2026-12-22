"""Redacted derivative: nothing sensitive recoverable from text layer, metadata, raw bytes or pixels."""

import io

import pypdf
import pypdfium2 as pdfium
from tests.ai import synth

from finai.ai import masked_view

LINES = [
    "Certificate of Registration",
    "Owner Name: Rajesh Kumar",
    "Aadhaar: 2345 6789 0123",
    "Phone: 98765 43210",
    "Email: a.b@example.com",
    "PAN: ABCDE1234F",
    "Other PAN: ZZZZZ9999Z",
]
SECRETS = [
    b"Rajesh",
    b"example.com",
    b"ZZZZZ9999Z",
    b"Aadhaar:",
    b"2345 6789 0123",
    b"98765 43210",
    b"Kumar",
]  # long strings only: 4-byte runs can occur by chance in compressed data


def test_pdf_derivative_has_no_recoverable_sensitive_text():
    original = synth.digital_pdf([LINES])
    out, media, rep = masked_view.fallback_derivative("x.pdf", original, business_pan="ABCDE1234F")
    assert media == "application/pdf" and rep["image_only"] and rep["boxes"] >= 5
    r = pypdf.PdfReader(io.BytesIO(out))
    assert r.pages[0].extract_text().strip() == ""  # no text layer
    assert set((r.metadata or {}).keys()) <= {"/Producer"}  # no title/author/subject carried over
    for s in SECRETS:
        assert s not in out  # raw bytes, including streams and xref
    assert not pdfium.PdfDocument(out)[0].get_textpage().count_chars()
    # pixels: the Aadhaar area of the ORIGINAL page is solid black in the derivative
    src = pdfium.PdfDocument(original)[0]
    tp = src.get_textpage()
    text = tp.get_text_range()
    i = text.index("2345")
    x0, b, rr, t = tp.get_charbox(i)
    h = src.get_size()[1]
    img = pdfium.PdfDocument(out)[0].render(scale=masked_view.SCALE).to_pil().convert("L")
    box = (
        int(x0 * masked_view.SCALE) + 2,
        int((h - t) * masked_view.SCALE) + 2,
        int(rr * masked_view.SCALE) - 2,
        int((h - b) * masked_view.SCALE) - 2,
    )
    assert max(img.crop(box).getdata()) < 30


def test_image_derivative_is_png_without_metadata_and_withholds_unknown_positions():
    from PIL import Image

    im = synth.page_image(LINES)
    png = synth.png(im)
    out, media, rep = masked_view.fallback_derivative("scan.png", png, business_pan=None, lines=[])
    assert media == "image/png" and rep["withheld_pages"] == [1]  # no positions known: fail closed
    assert Image.open(io.BytesIO(out)).info == {}
    # with stored masked OCR lines + boxes the sensitive rows are painted over
    lines = [
        {
            "page": 1,
            "line": 3,
            "text": "Aadhaar: [AADHAAR]",
            "method": "ocr",
            "bbox": [0.04, 0.2, 0.6, 0.3],
        }
    ]
    out2, _, rep2 = masked_view.fallback_derivative("scan.png", png, business_pan=None, lines=lines)
    # only one row was painted, so the phone and name are still readable: verification refuses
    assert rep2["withheld_pages"] == [1]


def test_rotated_scan_positions_are_not_trusted():
    png = synth.png(synth.page_image(LINES, rotate=90))
    lines = [{"page": 1, "line": 1, "text": "[PHONE]", "method": "ocr", "bbox": [0, 0, 0.5, 0.1]}]
    pages = [{"page": 1, "rotation_degrees": 90}]
    _, _, rep = masked_view.fallback_derivative(
        "r.png", png, business_pan=None, lines=lines, pages=pages
    )
    assert rep["withheld_pages"] == [1]


def test_text_files_are_masked_not_passed_through():
    out, media, _ = masked_view.fallback_derivative(
        "n.txt", b"Phone: 98765 43210\nOwner Name: Rajesh Kumar", business_pan=None
    )
    assert media.startswith("text/plain") and b"98765" not in out and b"Rajesh" not in out


def test_external_redactor_is_used_when_present_and_fallback_on_failure(monkeypatch):
    calls = []

    def fake(name, data, *, business_pan):
        calls.append(name)
        return b"EXT", "image/png", {"boxes": 0}

    monkeypatch.setattr(masked_view, "_external", lambda: fake)
    assert masked_view.make_derivative("a.png", b"x", business_pan=None)[0] == b"EXT" and calls == [
        "a.png"
    ]
    monkeypatch.setattr(masked_view, "_external", lambda: lambda *a, **k: 1 / 0)
    out, media, rep = masked_view.make_derivative("n.txt", b"hello", business_pan=None)
    assert rep["generator"] == "local-fallback-2"


def test_derivative_flagged_for_manual_redaction_is_never_served(monkeypatch):
    flagged = lambda name, data, **k: (b"UNSAFE", "image/png", {"status": "needs_manual_redaction"})
    monkeypatch.setattr(masked_view, "_external", lambda: flagged)
    monkeypatch.setattr(
        masked_view, "fallback_derivative", lambda *a, **k: (b"SAFE", "image/png", {})
    )
    assert masked_view.make_derivative("scan.png", b"x", business_pan=None)[0] == b"SAFE"


def test_text_documents_do_not_start_the_image_redactor(monkeypatch):
    def boom():
        raise AssertionError("image redactor must not be loaded for text files")

    monkeypatch.setattr(masked_view, "_external", boom)
    out, media, _ = masked_view.make_derivative("note.txt", b"hello", business_pan=None)
    assert out == b"hello" and media.startswith("text/plain")


def test_redactor_fails_closed_when_no_engine_could_read_the_page():
    import pytest

    from finai.ai import redact_derivative as rd
    from finai.ai.ocr import OcrUnavailable

    class Broken:
        name = "broken"

        def read_raw(self, img):
            raise OcrUnavailable("engine died")

    with pytest.raises(rd.RedactionError):
        rd._ocr_items(object(), [Broken()])


def test_a_fallback_page_that_cannot_be_verified_is_withheld(monkeypatch):
    from finai.ai import redact_derivative

    def broken():
        raise RuntimeError("no OCR engine")

    monkeypatch.setattr(redact_derivative, "_engines", broken)
    _, _, rep = masked_view.fallback_derivative(
        "x.pdf", synth.digital_pdf([LINES]), business_pan=None
    )
    assert rep["withheld_pages"] == [1]
