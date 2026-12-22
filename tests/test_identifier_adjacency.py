"""Identifiers written directly after a colon, slash or other punctuation, with no space, must be
caught by every privacy layer (redactor, outbound gate, shield) without making ids/hashes false
positives (see the SHA-256 digest fix)."""

import hashlib

import pytest

from finai.agent1.redact import detect
from finai.agent1.shield import ShieldError, leaks, mask
from finai.gates import WITHHELD, output_gate

IDS = {
    "phone": "9876543210",
    "phone_plus": "+919876543210",
    "aadhaar": "123412341234",
    "email": "a@b.in",
    "pan": "ABCDE1234F",
}
LABELS = [
    "Mobile:",
    "Aadhaar:",
    "PAN:",
    "Ph:",
    "Email:",
    "Contact/",
    "ref/",
    "x=",
    "(",
    "|",
    ";",
    '"',
]
CASES = [(lab, key) for lab in LABELS for key in IDS]


@pytest.mark.parametrize("label,key", CASES)
def test_identifier_glued_to_punctuation_is_detected_everywhere(label, key):
    text = f"{label}{IDS[key]}"
    assert detect(text, frozenset()), text
    assert output_gate({"note": text})["note"] == WITHHELD, text
    assert leaks(text, strict=True), text
    try:
        masked = mask(text).text
    except ShieldError:
        pytest.fail(f"mask could not clean {text!r}")
    assert IDS[key] not in masked, text


@pytest.mark.parametrize(
    "text",
    [
        "id_ABCDE1234F",
        "PAN_ABCDE1234F_copy",
        "key=ABCDE1234Fx",
        "PAN:ABCDE1234Fabc",
        "_ABCDE1234F_",
    ],
)
def test_pan_next_to_underscore_or_lowercase_is_detected(text):
    assert detect(text, frozenset()), text
    assert output_gate({"note": text})["note"] == WITHHELD, text
    assert "ABCDE1234F" not in mask(text).text


def test_no_new_false_positives_on_ids_hashes_and_business_identifiers():
    safe = [
        "job-a1b2c3x4d5e6x7f8a",
        "doc-1234ABx5678x9f0",
        "24ABCDE1234F1Z5",  # a GSTIN: its embedded PAN is a business identifier
    ]
    for t in safe:
        assert not detect(t, frozenset()), t
    digest = hashlib.sha256(b"x").hexdigest()
    assert output_gate({"sha256": digest})["sha256"] == digest  # exempt only under a digest key


@pytest.mark.parametrize(
    "text", ["UTRABCDE1234F", "REFABCDE1234FX9", "X9ABCDE1234F", "99ABCDE1234F"]
)
def test_pan_glued_to_capitals_or_digits_is_caught(text):
    from finai.agent1.redact import PAN

    assert PAN.search(text), text


def test_gstin_is_not_reported_as_an_embedded_personal_pan():
    from finai.agent1.redact import PAN

    assert not PAN.search("GSTIN: 29ABCDE1234F1Z5")


def test_lowercase_digest_and_opaque_ids_are_not_pans():
    from finai.agent1.redact import PAN

    assert not PAN.search("sha256 9f2abcde1234fa0c and doc-1a2b3cx4d5e6fx7a8b9c")
