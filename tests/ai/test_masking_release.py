"""Release gate for masked copies. Every document here is generated and fictitious."""

import io

import pypdf
import pytest
from PIL import Image, ImageDraw, ImageFilter
from tests.ai import synth

from finai.ai import masked_view
from finai.ai import redact_derivative as rd
from finai.redaction import HIDDEN, officer_words, safe_text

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


def test_worker_prepares_the_copy_for_hosts_without_ocr(world, monkeypatch):
    from tests.ai.test_worker import make_worker, new_case, upload

    monkeypatch.setenv("FINAI_PREPARE_MASKED", "1")
    monkeypatch.setattr(
        masked_view,
        "make_derivative",
        lambda name, data, **k: (b"MASKED", "application/pdf", {"generator": "t"}),
    )
    aid = new_case(world)
    upload(world, aid, "p.pdf", synth.digital_pdf([["Permanent Account Number Card", PAN]]))
    make_worker(world).drain()
    rows = world.svc.db.run("SELECT data, generator FROM derivative_cache")
    assert [bytes(r["data"]) for r in rows] == [b"MASKED"]
    assert rows[0]["generator"] == masked_view.GENERATOR

    # new masking rules: the old copy is never shown again, and an idle reader makes the new one
    monkeypatch.setattr(masked_view, "GENERATOR", "next-rules")
    w = make_worker(world)
    assert w.drain() == []
    rows = world.svc.db.run("SELECT generator FROM derivative_cache")
    assert sorted(r["generator"] for r in rows)[-1] == "next-rules" and len(rows) == 2

    # a file whose copy cannot be made is tried once, not for ever
    monkeypatch.setattr(masked_view, "GENERATOR", "rules-that-fail")
    calls = []
    monkeypatch.setattr(masked_view, "make_derivative", lambda *a, **k: calls.append(1) or 1 / 0)
    assert w._renewed and w.drain() == []
    w._renewed.clear()
    assert w.drain() == [] and len(calls) == 1


def test_extracted_names_are_not_returned_to_the_officer(world):
    from tests.ai.test_worker import make_worker, new_case, upload

    aid = new_case(world)
    deed = ["Partnership Deed", "Partner 1: Meenakshi Varadarajan", "Meenakshi Varadarajan"]
    upload(
        world,
        aid,
        "d.pdf",
        synth.digital_pdf(
            [deed + ["TAX INVOICE", "Supplier: Meenakshi Varadarajan", "Total: 8750"]]
        ),
    )
    make_worker(world).drain()
    body = world.get(f"/api/officer/applications/{aid}/ai", headers=world.officer).text
    assert "Meenakshi" not in body and "Varadarajan" not in body


def test_our_own_ids_are_never_masked_as_identifiers():
    from finai.gates import mask_identifiers
    from finai.ids import opaque_id
    from finai.pii import sensitive_spans

    for i in ["doc-c00ed0xfa6803x468aaa:v1:p1:l2", "doc-80ec0dx1107e3x4842b9"]:
        assert mask_identifiers(f"see {i} now") == f"see {i} now"
        assert not sensitive_spans(i)
    for _ in range(20000):
        i = opaque_id("doc") + ":v1:p1:l2"
        assert mask_identifiers(i) == i
    assert mask_identifiers(f"{opaque_id('doc')} {PAN}").endswith("[PAN]")


def test_worker_never_reports_live_when_external_ai_is_off(world):
    from tests.ai.test_worker import make_worker

    class Outside:
        mode, external, name, model = "live", True, "x", "y"

    w = make_worker(world)
    w.sample_mode, w.transport = False, Outside()
    w.heartbeat()
    assert world.svc.db.run("SELECT ai_mode FROM worker_heartbeats")[0]["ai_mode"] == "external_off"


@pytest.mark.real_ocr
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_clean_scan_stays_readable_with_every_identity_hidden(tmp_path, seed):
    """Found in the live run: OCR read the black boxes as words, so a clean deed was withheld."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[2] / "scripts" / "make_demo_documents.py"
    spec = importlib.util.spec_from_file_location("make_demo_documents", path)
    maker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maker)
    maker.make(tmp_path, seed)
    for name in ("partnership_deed.pdf", "invoice_corrected.png"):
        out, _, rep = masked_view.make_derivative(name, (tmp_path / name).read_bytes())
        assert rep["withheld_pages"] == [], name
        text = read_back(name, out).lower()
        assert "syntf" not in text and "partner 1: " not in text
        assert not any(n.lower() in text for n in maker.FIRST + maker.LAST)
        assert ("partnership" if name.endswith("pdf") else "total") in text


def read_back(name, data):
    from finai.ai.redact_derivative import _engines, _ocr_items, _render_pages

    return " ".join(
        w.text
        for _, img in _render_pages(name, data)
        for _, items in _ocr_items(img, _engines())
        for w in items
    )


def test_codes_people_act_on_survive_response_masking():
    """Found by a flaky approval test: a masked evidence version made an approval look stale."""
    import hashlib

    from finai.gates import mask_identifiers
    from finai.ids import invite_code, letters_only

    for i in range(20000):
        version = letters_only(hashlib.sha256(str(i).encode()).hexdigest()[:20])
        code = invite_code()
        assert mask_identifiers(version) == version and mask_identifiers(code) == code


def shown(line: str) -> str:
    words = line.split()
    return " ".join(w for w, ok in zip(words, officer_words(words), strict=True) if ok)


def test_an_officer_can_follow_the_figures_of_an_invoice():
    row = shown("1 Cotton Meenakshi 5208 40 1,250.00 50,000.00")
    assert row == "1 5208 40 1,250.00 50,000.00"
    assert shown("Opening Balance 85,000.00") == "Opening Balance 85,000.00"
    assert shown("Traders Invoice No. KST/26-27/0113 Dated 12/11/2026").endswith("12/11/2026")
    assert "KST/26-27/0113" in shown("Invoice No. KST/26-27/0113")
    assert shown("Qty:40") == "Qty:40"


@pytest.mark.parametrize(
    "line,secret",
    [
        ("Paid 2345 6789 0123 1,250.00", "6789"),  # Aadhaar next to money
        ("UPI 98450 12345 500.00", "12345"),
        ("9845012345 500.00", "98450"),
        ("A/c 50100123456789 1,200.00", "50100"),
        ("Bengaluru 560034 1,200.00", "560034"),
        ("Date of Birth 14/03/1987", "1987"),
        ("Dated 01/01/2026 DOB 14/03/1987", "1987"),
        ("Date 14/03/1987", "1987"),  # OCR may have lost "of Birth"
        ("14/03/1987", "1987"),
        (f"Invoice No. {PAN}", "4821"),
        (f"Invoice No. {GSTIN}", "4821"),
        ("Invoice No. 9845012345", "98450"),
        ("Qty:9845012345", "98450"),
        ("Meenakshi 1,250.00", "Meenakshi"),
    ],
)
def test_the_officer_rule_cannot_be_used_to_show_a_private_value(line, secret):
    assert secret not in shown(line)


def test_a_model_gets_no_more_than_before():
    assert safe_text("1 Cotton 5208 40 1,250.00") == HIDDEN
    assert "12/11/2026" not in safe_text("Traders Dated 12/11/2026")


@needs_ocr
def test_one_misread_word_is_covered_and_the_page_stays(monkeypatch):
    seen = []
    real = rd._leaks

    def one_odd_word(page, engines, forbidden):
        out = real(page, engines, forbidden)
        seen.append(out)
        if len(seen) == 1:
            return [rd.OcrLine("odd", 0.9, (0.0, 0.0, 0.05, 0.05))]
        return out

    monkeypatch.setattr(rd, "_leaks", one_odd_word)
    _, _, rep = masked_view.make_derivative("x.png", synth.png(card(INVOICE)))
    assert rep["withheld_pages"] == [] and len(seen) == 2
    monkeypatch.setattr(rd, "_leaks", lambda *a: [rd.OcrLine("odd", 0.9, (0, 0, 0.1, 0.1))])
    _, _, rep = masked_view.make_derivative("x.png", synth.png(card(INVOICE)))
    assert rep["withheld_pages"] == [1]  # it never became clean


@pytest.mark.parametrize(
    "name,value,shown",
    [
        ("opening_balance", "85,000.00", True),
        ("ack_date", "12/11/2026", True),
        ("total", "77,880.00", True),
        ("date_of_birth", "12/11/1980", False),
        ("account_number", "00112233445566", False),
        ("phone", "9800000123", False),
        ("gstin", "24ABCDE1234F1Z6", False),
        ("name", "Meera Kalpanik", False),
        ("business_name", "Steel Traders", False),  # ordinary words, but it is somebody's name
        ("address", "14", False),
        ("bank", "Specimen Bank, A/c No. 00112233445566", False),
    ],
)
def test_the_last_check_forbids_exactly_what_the_mask_hides(name, value, shown):
    """An amount the copy may show must not get its whole page withheld as a private value."""
    from finai.redaction import is_figure

    assert is_figure(name, value) is shown
