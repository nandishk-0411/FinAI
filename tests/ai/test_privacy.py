import json

import pytest

from finai.ai.docread import Line, ReadDocument
from finai.ai.extract import extract_fields
from finai.ai.fields import ReadStatus
from finai.ai.privacy import PrivacyBlocked, PrivacyGate, Pseudonymizer, redact_image_regions


def doc(lines):
    d = ReadDocument(
        document_id="doc-p",
        version=1,
        sha256="ab" * 32,
        status=ReadStatus.OK,
        doc_type="gst_certificate",
    )
    d.lines = [Line(page=1, line=i, text=t, method="text_layer") for i, t in enumerate(lines, 1)]
    return d


INDIAN = {
    "pan": "ABCDE1234F",
    "aadhaar": "2345 6789 0123",
    "passport": "K1234567",
    "voter": "ABC1234567",
    "phone": "+91 98765 43210",
    "email": "ravi.sharma@example.com",
    "bank": "Account No: 123456789012",
    "gstin": "24ABCDE1234F1Z5",
    "dob": "DOB: 14/03/1985",
}


def test_each_indian_identifier_is_masked_in_free_text():
    g = PrivacyGate()
    for kind, raw in INDIAN.items():
        out = g.sanitize_text(f"note {raw} end")
        digits = "".join(c for c in raw if c.isalnum())
        assert digits[-6:] not in out.replace(" ", ""), (kind, out)
        g.egress_check({"x": out})  # and the gate agrees it is clean


def test_gstin_does_not_leak_its_embedded_pan():
    g = PrivacyGate()
    out = g.sanitize_text("GSTIN 24ABCDE1234F1Z5")
    assert "ABCDE1234F" not in out


def test_names_and_addresses_become_stable_case_pseudonyms():
    fields = extract_fields(
        doc(
            [
                "Owner Name: Rajesh Kumar",
                "Registered Address: 12 Test Lane Ahmedabad",
                "Partner 2: Rajesh Kumar",
                "Note: contact Rajesh Kumar today",
            ]
        )
    )
    g = PrivacyGate()
    ev, aliases = g.sanitize_fields(fields)
    blob = json.dumps(ev.model_dump())
    assert "Rajesh" not in blob and "Test Lane" not in blob
    texts = [i.text for i in ev.items]
    assert texts.count("PERSON_A") >= 2 and any(t.startswith("ADDRESS_A") for t in texts)
    assert set(aliases) == {i.ref for i in ev.items}
    # stable: same value -> same label, new value -> next label
    assert g.pseudonyms.label("person", "rajesh  KUMAR") == "PERSON_A"
    assert g.pseudonyms.label("person", "Someone Else") == "PERSON_B"


def test_pseudonyms_survive_a_restart():
    p = Pseudonymizer()
    p.label("person", "A B")
    q = Pseudonymizer.restore(p.export())
    assert q.label("person", "A B") == "PERSON_A" and q.label("person", "C D") == "PERSON_B"


def test_egress_blocks_nested_leaks_keys_and_binary():
    g = PrivacyGate()
    g.learn("person", "Rajesh Kumar")
    for bad in (
        {"a": {"b": [{"c": "call 98765 43210"}]}},
        {"user rajesh kumar": 1},
        {"x": "Account No: 123456789012"},
        {"x": b"\x89PNG..."},
        {"x": "A" * 300},
        {"x": "mail me at a@b.co"},
    ):
        with pytest.raises(PrivacyBlocked):
            g.egress_check(bad)
    g.egress_check({"ok": ["PERSON_A", 1200, True, None]})


def test_blocked_error_names_categories_never_values():
    g = PrivacyGate()
    with pytest.raises(PrivacyBlocked) as e:
        g.egress_check({"x": "ABCDE1234F"})
    assert "ABCDE1234F" not in str(e.value) and e.value.categories == ["pan"]


def test_internal_hashes_never_enter_model_evidence_and_cannot_false_trigger():
    d = doc(["Legal Name: Test Traders", "GSTIN: 24ABCDE1234F1Z5"])
    d.sha256 = "9876543210" * 6 + "1234"  # digits that look like a phone number
    ev, aliases = PrivacyGate().sanitize_fields(extract_fields(d))
    assert d.sha256 not in json.dumps(ev.model_dump())
    # evidence ids shown to a model are aliases, not the real ids that carry document ids
    assert all(i.ref.startswith("E") for i in ev.items) and "doc-p" not in json.dumps(
        ev.model_dump()
    )
    assert any("doc-p" in v for v in aliases.values())  # the mapping stays server-side


def test_filenames_and_metadata_are_not_part_of_evidence():
    fields = extract_fields(doc(["Legal Name: Test Traders"]))
    ev, _ = PrivacyGate().sanitize_fields(fields)
    assert set(ev.model_dump()) == {"case_alias", "items"}


def test_unknown_field_with_identifier_still_masked():
    fields = extract_fields(doc(["Reference: PAN ABCDE1234F belongs to Rajesh"]))
    ev, _ = PrivacyGate().sanitize_fields(fields)
    assert "ABCDE1234F" not in json.dumps(ev.model_dump())


def test_aadhaar_is_never_stored_whole():
    f = extract_fields(doc(["Aadhaar: 2345 6789 0123"]))
    assert f[0].name == "aadhaar_reference" and f[0].observed == "XXXX XXXX 0123"


def test_image_regions_are_blacked_out():
    from PIL import Image

    im = Image.new("RGB", (100, 100), "white")
    out = redact_image_regions(im, [(0.0, 0.0, 0.5, 0.5)])
    assert out.getpixel((10, 10)) == (0, 0, 0) and im.getpixel((10, 10)) == (255, 255, 255)


def test_presidio_layer_blocks_when_required_but_missing(monkeypatch):
    import builtins

    real = builtins.__import__

    def fake(name, *a, **k):
        if name.startswith("presidio"):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    from finai.ai import privacy

    monkeypatch.setattr(privacy, "_presidio_engine", None)
    with pytest.raises(PrivacyBlocked):
        PrivacyGate(use_presidio=True).sanitize_text("hello")


def test_presidio_custom_indian_recognisers_work_when_installed():
    pytest.importorskip("presidio_analyzer")
    spacy = pytest.importorskip("spacy")
    try:
        spacy.load("en_core_web_sm")
    except OSError:
        pytest.skip("spaCy model en_core_web_sm not installed")
    g = PrivacyGate(use_presidio=True)
    out = g.sanitize_text("ref 2345 6789 0123 and K1234567")
    assert "2345" not in out


def test_phone_directly_after_a_colon_is_detected():
    from finai.ai.privacy import IN_PHONE

    for text in ("Mobile:9876543210", "Ph:+919876543210", "Mobile: 98765 43210"):
        assert IN_PHONE.search(text), text
