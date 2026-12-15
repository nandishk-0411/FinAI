import pytest
from pydantic import ValidationError

from finai.agent1.schema import (
    Citation,
    Document,
    ExtractedField,
    Page,
    RedactionCounts,
    RedactionLog,
    SanitizedPacket,
)

C = Citation(source_file="a.json", page=1, json_pointer="/x")
OK_PAGE = Page(page=1, status="OK")


def packet(status="COMPLETE", docs=(), skipped=()):
    z = RedactionCounts(aadhaar=0, phone=0, email=0, non_business_pan=0)
    return SanitizedPacket(
        schema_version="1.0",
        packet_id="p",
        status=status,
        documents=list(docs),
        skipped_files=list(skipped),
        redaction_log=RedactionLog(counts=z, pre_masked=0, pages=[], hits=[]),
    )


def doc(fields=None, status="OK", pages=(OK_PAGE,)):
    return Document(
        type="PAN", source_file="a.json", status=status, pages=list(pages), fields=fields or {}
    )


@pytest.mark.parametrize(
    "kw",
    [
        dict(value=None, status="FOUND", citation=C),
        dict(value="x", status="FOUND", citation=None),
        dict(value="x", status="FOUND", citation=Citation(source_file="a", page=1)),
        dict(value="x", status="NOT_PRESENT", citation=None),
        dict(value=None, status="NOT_PRESENT", citation=C),
        dict(value=None, status="UNGROUNDED", citation=None),
        dict(value="x", status="ON_UNREADABLE_PAGE", citation=C),
        dict(value=None, status="ON_UNREADABLE_PAGE", citation=None),
        dict(value="x" * 301, status="FOUND", citation=C),
    ],
)
def test_inconsistent_field_rejected(kw):
    with pytest.raises(ValidationError):
        ExtractedField(**kw)


def test_consistent_fields_accepted():
    ExtractedField(value="x", status="FOUND", citation=C)
    ExtractedField(value=None, status="NOT_PRESENT", citation=None)
    ExtractedField(value="03/04/26", status="UNGROUNDED", citation=C)  # date kept as printed
    ExtractedField(value=None, status="ON_UNREADABLE_PAGE", citation=C)


def test_citation_locators_exclusive():
    with pytest.raises(ValidationError):
        Citation(source_file="a", page=1, line=1, json_pointer="/x")
    with pytest.raises(ValidationError):
        Citation(source_file="a", page=0, line=1)


def test_list_values_only_for_signatories():
    f = ExtractedField(value=["A"], status="FOUND", citation=C)
    with pytest.raises(ValidationError):
        doc({"legal_name": f})
    with pytest.raises(ValidationError):
        doc({"authorized_signatories": ExtractedField(value="A", status="FOUND", citation=C)})
    doc({"authorized_signatories": f})


def test_withheld_document_has_no_fields():
    f = ExtractedField(value="x", status="FOUND", citation=C)
    with pytest.raises(ValidationError):
        doc({"legal_name": f}, status="REDACTION_FAILED")


def test_packet_status_must_match_contents():
    packet("COMPLETE", [doc()])
    packet("NEEDS_ATTENTION", [doc(status="REDACTION_FAILED")])
    with pytest.raises(ValidationError):
        packet("NEEDS_ATTENTION", [doc()])
    for bad in (
        doc(status="REDACTION_FAILED"),
        doc(pages=[Page(page=1, status="UNREADABLE_NEEDS_RESCAN")]),
        doc(pages=[Page(page=1, status="OK", flags=["SUSPECTED_INJECTION"])]),
        doc({"pan": ExtractedField(value=None, status="UNGROUNDED", citation=C)}),
    ):
        with pytest.raises(ValidationError):
            packet("COMPLETE", [bad])
    with pytest.raises(ValidationError):
        packet("COMPLETE", skipped=[{"source_file": "x.png", "reason": "UNSUPPORTED_EXTENSION"}])


def test_extra_keys_rejected():
    with pytest.raises(ValidationError):
        Page(page=1, status="OK", text="raw page text")
