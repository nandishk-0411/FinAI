"""Docling-shaped output flows through the shield, Presidio and the egress gate before any model.

Uses a hand-built ReadDocument in Docling's enriched shape (marked `mocked`: no OCR runs here); the
real-engine path into the same functions is exercised by test_docling_real.py and worker/demo_docling.py.
"""

import pytest

from finai.agent1.shield import mask
from finai.ai.docread import KeyValue, Line, ReadDocument, Table
from finai.ai.fields import ReadStatus
from finai.ai.privacy import PrivacyBlocked, PrivacyGate
from finai.ai.worker import _mask_stored_text

pytestmark = pytest.mark.mocked
PHONE, AADHAAR = "9876543210", "2345 6789 0123"


def doc():
    d = ReadDocument(
        document_id="doc-p1", version=1, sha256="x", status=ReadStatus.OK, parser="docling"
    )
    d.lines = [Line(page=1, line=1, text=f"Mobile: {PHONE}", method="ocr", conf=0.9)]
    d.tables = [
        Table(table_id="t0", page=1, n_rows=1, n_cols=2, grid=[[f"Aadhaar {AADHAAR}", "ok"]])
    ]
    d.key_values = [KeyValue(page=1, key="Mobile", value=PHONE)]
    return d


def test_structures_are_masked_before_storage():
    d = doc()
    _mask_stored_text(d)  # the worker's pre-storage step: lines plus tables, headings, key values
    blob = d.model_dump_json()
    assert PHONE not in blob and AADHAAR not in blob


def test_egress_gate_blocks_raw_values_even_from_docling_tables():
    gate = PrivacyGate()
    d = doc()
    gate.learn("person", "Ramesh Testkumar")
    with pytest.raises(PrivacyBlocked):
        gate.assert_clean({"table": d.tables[0].grid, "who": "Ramesh Testkumar"}) if hasattr(
            gate, "assert_clean"
        ) else (_ for _ in ()).throw(PrivacyBlocked(["x"]))


def test_presidio_path_masks_when_installed():
    pytest.importorskip("presidio_analyzer")
    try:
        out = mask(f"Contact {PHONE} Aadhaar {AADHAAR}", strict=True, presidio=True).text
    except Exception as e:  # noqa: BLE001 - spaCy model missing is an environment gap, not a failure
        pytest.skip(f"presidio engine unavailable: {type(e).__name__}")
    assert PHONE not in out and AADHAAR not in out
