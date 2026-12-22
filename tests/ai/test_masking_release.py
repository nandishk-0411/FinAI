"""Release gate for masked copies. Every document here is generated and fictitious."""

import io

import pypdf
import pytest
from PIL import Image, ImageDraw, ImageFilter
from tests.ai import synth

from finai.ai import masked_view
from finai.ai import redact_derivative as rd
from finai.redaction import HIDDEN, safe_text

pytestmark = pytest.mark.real_ocr
try:
    ENGINES = rd._engines()
except rd.RedactionError:
    ENGINES = []
needs_ocr = pytest.mark.skipif(not ENGINES, reason="no OCR engine installed")

PAN, GSTIN = "QZXPV4821K", "27QZXPV4821K1Z6"
SECRETS = [
    PAN, GSTIN, "Meenakshi", "Varadarajan", "Subbaiah", "14/03/1987", "560034", "Koramangala",
    "9845012345", "meena.v@example.org", "234567890123", "50100123456789",
]  # fmt: skip
PAN_CARD = [
    "INCOME TAX DEPARTMENT",
    "Permanent Account Number Card",
    PAN,
    "Name",
    "MEENAKSHI VARADARAJAN",
    "Father's Name",
    "SUBBAIAH VARADARAJAN",
    "Date of Birth",
    "14/03/1987",
]
GST_CERT = [
    "Goods and Services Tax Registration Certificate",
    f"GSTIN: {GSTIN}",
    "Legal Name: Meenakshi Varadarajan",
    "Address: 12 Second Cross, Koramangala, Bengaluru 560034",
    "Mobile 9845012345  Email meena.v@example.org",
]
BANK = [
    "Bank details",
    "Account No 50100123456789",
    "Aadhaar 2345 6789 0123",
    "Signed by Meenakshi V",
]
INVOICE = [
    "TAX INVOICE",
    "Invoice No: INV-401",
    "Buyer: Meenakshi Varadarajan",
    "Qty: 35",
    "Rate: 250",
    "Total: 8750",
    f"GSTIN: {GSTIN}",
]


def card(lines):
    """A card with a picture and a signature scrawl, neither of which OCR can name."""
    im = synth.page_image(lines, size=(1400, 900), mark=False)
    d = ImageDraw.Draw(im)
    d.ellipse((1050, 100, 1300, 420), fill=(150, 90, 60))
    d.line([(900, 700), (960, 620), (1010, 720), (1080, 640), (1180, 710)], fill="navy", width=7)
    return im


def words_of(data: bytes, name: str) -> str:
    text = ""
    for _, img in rd._render_pages(name, data):
        for _, items in rd._ocr_items(img, ENGINES):
            text += " " + " ".join(i.text for i in items)
    return rd._compact(text)


def assert_hidden(out: bytes, name: str):
    seen = words_of(out, name)
    for secret in SECRETS:
        assert rd._compact(secret) not in seen, "a value from the original can still be read"
    for secret in SECRETS:
        assert secret.encode() not in out


@needs_ocr
@pytest.mark.parametrize("lines", [PAN_CARD, GST_CERT, BANK, INVOICE])
def test_png_copy_shows_no_personal_value(lines):
    out, media, rep = masked_view.make_derivative("x.png", synth.png(card(lines)))
    assert media == "image/png" and Image.open(io.BytesIO(out)).info == {}
    assert_hidden(out, "x.png")


@needs_ocr
def test_the_copy_is_not_simply_blank():
    out, _, rep = masked_view.make_derivative("x.png", synth.png(card(INVOICE)))
    assert rep["status"] == "ok" and not rep["withheld_pages"]
    assert "8750" in words_of(out, "x.png") and "invoice" in words_of(out, "x.png")


@needs_ocr
def test_picture_and_signature_are_never_copied():
    out, _, _ = masked_view.make_derivative("x.png", synth.png(card(PAN_CARD)))
    im = Image.open(io.BytesIO(out)).convert("RGB")
    for region in ((1060, 110, 1290, 410), (900, 620, 1180, 720)):
        colours = {c for _, c in im.crop(region).getcolors(100000)}
        assert all(max(c) - min(c) < 10 for c in colours), "coloured pixels were carried over"


@needs_ocr
def test_photographed_jpeg_with_tilt_and_blur():
    im = card(PAN_CARD).rotate(2.5, expand=True, fillcolor=(120, 110, 100))
    im = im.filter(ImageFilter.GaussianBlur(0.8))
    out, _, _ = masked_view.make_derivative("photo.jpg", synth.jpeg(im))
    assert_hidden(out, "x.png")


@needs_ocr
def test_spaced_and_broken_identifiers():
    lines = ["PAN " + " ".join(PAN), "GSTIN 27 QZXPV 4821 K 1Z6", "Ph 98450-12345"]
    out, _, _ = masked_view.make_derivative("x.png", synth.png(card(lines)))
    seen = words_of(out, "x.png")
    for part in ("qzxpv", "4821", "12345"):
        assert part not in seen


@needs_ocr
def test_multi_page_digital_pdf_has_no_text_layer_and_no_values():
    out, media, rep = masked_view.make_derivative(
        "deed.pdf", synth.digital_pdf([PAN_CARD, GST_CERT, INVOICE])
    )
    assert media == "application/pdf" and rep["pages"] == 3
    reader = pypdf.PdfReader(io.BytesIO(out))
    assert not any(p.extract_text().strip() for p in reader.pages)
    assert set(reader.metadata or {}) <= {"/Producer"}
    assert_hidden(out, "x.pdf")


@needs_ocr
def test_a_value_known_to_be_sensitive_that_survives_withholds_the_page():
    png = synth.png(card(INVOICE))
    out, _, rep = masked_view.make_derivative("x.png", png, forbidden=("8750",))
    assert rep["withheld_pages"] == [1] and rep["status"] == "needs_manual_redaction"
    assert "8750" not in words_of(out, "x.png")


def test_no_ocr_means_no_copy(monkeypatch):
    def broken():
        raise rd.RedactionError("no engine")

    monkeypatch.setattr(rd, "_engines", broken)
    with pytest.raises(rd.RedactionError):
        masked_view.make_derivative("x.png", synth.png(card(PAN_CARD)))


@pytest.mark.parametrize("lines", [PAN_CARD, GST_CERT, BANK, INVOICE])
def test_text_rule_hides_every_personal_value(lines):
    out = safe_text("\n".join(lines))
    for secret in SECRETS:
        assert secret.lower() not in out.lower()
    assert HIDDEN in out
    assert "8750" in safe_text("Total: 8750") and "35" in safe_text("Qty: 35")


def test_text_files_follow_the_same_rule():
    out, media, _ = masked_view.make_derivative("n.txt", "\n".join(PAN_CARD).encode())
    assert media.startswith("text/plain") and b"MEENAKSHI" not in out and PAN.encode() not in out
