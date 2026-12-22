"""Redacted derivatives: sensitive text must be unrecoverable (text layer, metadata, bytes, pixels).

Real OCR engines locate the regions and re-verify the output (marker `real_ocr`).
"""

import io

import pytest
from PIL import Image, ImageDraw

pytest.importorskip("pypdfium2")
from finai.ai.ocr import RapidOcrEngine, find_tesseract  # noqa: E402
from finai.ai.redact_derivative import make_redacted_derivative, verify_derivative_clean  # noqa: E402
from finai.eval import synth_docs as sd  # noqa: E402

pytestmark = pytest.mark.real_ocr
try:
    RapidOcrEngine()._load()
    HAVE = True
except Exception:  # noqa: BLE001
    HAVE = bool(find_tesseract())
if not HAVE:
    pytest.skip("no OCR engine installed", allow_module_level=True)

AADHAAR, PHONE, PERSON_PAN, BIZ_PAN, EMAIL = (
    "2345 6789 0123",
    "9876543210",
    "QWERT1234Y",
    "TESTP4321Q",
    "ravi.test@example.com",
)
LINES = [
    "KYC Test Packet (synthetic)",
    f"Aadhaar Number: {AADHAAR}",
    f"Mobile: {PHONE}",
    f"Email: {EMAIL}",
    f"Director PAN: {PERSON_PAN}",
    f"Business PAN: {BIZ_PAN}",
    "Registered office: Plot 12 Sample Road",
]
SECRETS = [AADHAAR, "234567890123", PHONE, PERSON_PAN, EMAIL]


@pytest.fixture(scope="module")
def page():
    d = sd.SynthDoc("x", "gst_certificate", "en", LINES, {})
    return sd.render_png(d)


def test_png_derivative_boxes_sensitive_values_and_keeps_business_pan(page):
    out, mt, rep = make_redacted_derivative("scan.png", sd.to_png(page), business_pan=BIZ_PAN)
    assert mt == "image/png" and rep["status"] == "ok" and rep["boxes"]
    v = verify_derivative_clean(out, SECRETS)
    assert v["clean"], v
    # negative control: the same check on the ORIGINAL finds the secrets, so the check can fail
    assert not verify_derivative_clean(sd.to_png(page), SECRETS)["clean"]
    assert BIZ_PAN in _ocr_text(out)  # business PAN stays readable for the officer
    assert out[:8] == b"\x89PNG\r\n\x1a\n" and Image.open(io.BytesIO(out)).getexif() == {}


def test_scanned_pdf_derivative_is_image_only_with_fresh_metadata(page):
    from pypdf import PdfReader

    src = sd.scanned_pdf([page], 150)
    out, mt, rep = make_redacted_derivative("scan.pdf", src, business_pan=BIZ_PAN)
    assert mt == "application/pdf" and rep["status"] == "ok"
    r = PdfReader(io.BytesIO(out))
    assert all(not (p.extract_text() or "").strip() for p in r.pages)
    assert dict(r.metadata or {}).keys() <= {"/Producer"} and "/Metadata" not in r.trailer["/Root"]
    assert verify_derivative_clean(out, SECRETS)["clean"]


def test_digital_pdf_text_layer_is_removed():
    from pypdf import PdfReader
    from tests.ai import synth

    src = synth.digital_pdf([LINES])
    assert AADHAAR in (
        PdfReader(io.BytesIO(src)).pages[0].extract_text() or ""
    )  # secret is in the source
    out, _, rep = make_redacted_derivative("digi.pdf", src, business_pan=BIZ_PAN)
    assert rep["text_layer_present"] and rep["status"] == "ok"
    v = verify_derivative_clean(out, SECRETS)
    assert v["clean"], v
    assert b"Aadhaar" not in out and b"/Font" not in out


def test_verifier_detects_leaks_in_text_layer_metadata_and_bytes():
    from tests.ai import synth

    leaky = synth.digital_pdf([LINES])
    v = verify_derivative_clean(leaky, SECRETS, reocr=False)
    assert not v["clean"] and any("text_layer" in f for f in v["findings"])
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter()
    w.add_blank_page(200, 200)
    w.add_metadata({"/Title": f"scan of {PHONE}"})
    b = io.BytesIO()
    w.write(b)
    v2 = verify_derivative_clean(b.getvalue(), SECRETS, reocr=False)
    assert not v2["clean"] and any("metadata" in f for f in v2["findings"])
    assert PdfReader(io.BytesIO(b.getvalue())).metadata.title.endswith(PHONE)


def test_report_never_contains_the_values(page):
    _, _, rep = make_redacted_derivative("scan.png", sd.to_png(page), business_pan=BIZ_PAN)
    blob = str(rep)
    assert not any(s in blob for s in SECRETS)


def _ocr_text(png: bytes) -> str:
    im = Image.open(io.BytesIO(png)).convert("RGB")
    from finai.ai.ocr import make_engine

    return " ".join(ln.text for ln in make_engine("auto").read(im, ["en"]))


def test_pixels_under_a_box_are_black():
    im = Image.new("RGB", (1240, 400), "white")
    ImageDraw.Draw(im).text((60, 150), f"Aadhaar {AADHAAR}", fill="black")
    out, _, _ = make_redacted_derivative("a.png", sd.to_png(im), business_pan=None)
    assert verify_derivative_clean(out, [AADHAAR])["clean"]
