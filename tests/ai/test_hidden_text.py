"""A PDF can show one total and carry another in text nobody sees. The visible one must count."""

import io
import re

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from tests.ai import synth
from tests.ai.test_masking_release import needs_ocr, read_back

from finai.ai import masked_view
from finai.ai.docread import HIDDEN_TEXT, has_invisible_text, read_document
from finai.ai.extract import extract_fields
from finai.ai.ocr import make_engine

SHOWN = ["Tax Invoice", "Invoice No: INV-77", "Quantity: 35", "Rate: 250", "Total: 9750"]
HIDDEN = ["Tax Invoice", "Quantity: 35", "Rate: 250", "Total: 8750", "Owner Kamala Example"]


def two_faced() -> bytes:
    """A picture of the shown bill with the hidden lines written over it in invisible ink."""
    page = PdfReader(io.BytesIO(synth.scanned_pdf([SHOWN]))).pages[0]
    text = PdfReader(io.BytesIO(synth.digital_pdf([HIDDEN]))).pages[0]
    out = PdfWriter()
    kept = out.add_page(page)
    kept.merge_page(text)
    data = re.sub(rb"\bBT\b", b"BT 3 Tr", kept.get_contents().get_data())
    stream = DecodedStreamObject()
    stream.set_data(data)
    kept[NameObject("/Contents")] = out._add_object(stream)
    out.add_metadata({"/Author": "Kamala Example", "/Title": "PAN SYNTF1978R"})
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def test_ordinary_files_are_not_suspected():
    for data in (synth.digital_pdf([SHOWN]), synth.digital_pdf([SHOWN, HIDDEN])):
        assert not any(has_invisible_text(p) for p in PdfReader(io.BytesIO(data)).pages)
    assert has_invisible_text(PdfReader(io.BytesIO(two_faced())).pages[0])
    assert "8750" in PdfReader(io.BytesIO(two_faced())).pages[0].extract_text()


@needs_ocr
def test_the_total_a_person_sees_is_the_one_that_is_read():
    r = read_document("b.pdf", two_faced(), document_id="doc-h", engine=make_engine("rapidocr"))
    got = {f.name: f.observed for f in extract_fields(r)}
    assert got["total"] == "9750" and "8750" not in r.text()
    assert HIDDEN_TEXT in r.warnings and r.pages[0].method == "ocr"


@needs_ocr
def test_the_masked_copy_keeps_neither_hidden_text_nor_metadata():
    out, _, _ = masked_view.make_derivative("b.pdf", two_faced())
    pdf = PdfReader(io.BytesIO(out))
    assert not any(p.extract_text().strip() for p in pdf.pages)
    assert "kamala" not in str(pdf.metadata).lower() and "syntf" not in str(pdf.metadata).lower()
    assert "kamala" not in read_back("b.pdf", out).lower()


@pytest.mark.real_ocr
def test_docling_reads_the_visible_total_too():
    pytest.importorskip("docling")
    r = read_document("b.pdf", two_faced(), document_id="doc-h", parser="docling")
    if r.status.value == "ocr_unavailable":
        pytest.skip("no Docling models here")
    got = {f.name: f.observed for f in extract_fields(r)}
    assert got.get("total") == "9750" and HIDDEN_TEXT in r.warnings
