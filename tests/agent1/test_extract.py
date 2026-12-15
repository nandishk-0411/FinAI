from pathlib import Path

import pytest

from finai.agent1.extract import extract_packet
from finai.agent1.ingest import read_packet
from finai.agent1.llm import (
    ExtractionRequest,
    ExtractionResponse,
    FakeLLMClient,
    RawField,
    Scope,
    Segment,
)
from finai.agent1.redact import redact_packet
from finai.agent1.synthetic import synthetic_client

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"


def run(folder, client=None):
    ing = read_packet(folder)
    client = client or synthetic_client(ing)
    return extract_packet(ing, redact_packet(ing.lines()), client), client


def one_file(tmp_path, text, field, typ="PAN", legibility=1.0, name="a.txt"):
    (tmp_path / name).write_text(text, encoding="utf-8")
    ing = read_packet(tmp_path)
    resp = ExtractionResponse(
        [Segment(typ, Scope(), {"pan": field})] if field else [], {1: legibility}
    )
    docs = extract_packet(ing, redact_packet(ing.lines()), FakeLLMClient({name: resp}))
    return docs[0]


def test_shop_act_file_splits_in_two():
    docs, _ = run(ROOT / "packet_01_clean")
    deed = [d for d in docs if d.source_file == "shop_act_partnership_deed.json"]
    assert [d.type for d in deed] == ["SHOP_ACT_LICENCE", "PARTNERSHIP_DEED"]
    sig = deed[1].fields["authorized_signatories"]
    assert sig.value == ["Test Partner Alpha", "Test Partner Beta"]
    assert sig.citation["json_pointer"] == "/partnership_deed/partners"
    assert deed[0].fields["expiry_date"].value == "2028-03-31"


def test_clean_packet_every_field_found_with_citations():
    docs, _ = run(ROOT / "packet_01_clean")
    for d in docs:
        for name, f in d.fields.items():
            assert f.status == "FOUND", (d.type, name)
            assert f.citation["source_file"] == d.source_file
            assert f.citation["page"] == 1 and f.citation["json_pointer"].startswith("/")


def test_packet_06_page_2_unreadable_and_nothing_raw_sent():
    docs, client = run(ROOT / "packet_06_pii_and_unreadable")
    bill = next(d for d in docs if d.type == "UTILITY_BILL")
    assert [(p.page, p.status) for p in bill.pages] == [(1, "OK"), (2, "UNREADABLE_NEEDS_RESCAN")]
    sent = "".join(r.prompt() for r in client.calls)
    assert len(client.calls) == 5
    for raw in ("00001", "test.owner", "example.com"):
        assert raw not in sent
    assert "[REDACTED:PHONE]" in sent and "[REDACTED:EMAIL]" in sent


def test_grounding_tolerates_only_case_and_whitespace(tmp_path):
    ok = one_file(tmp_path, "Name: Acme   Traders  Ltd", RawField("acme traders LTD", 1, line=1))
    assert ok.fields["pan"].status == "FOUND"


def test_ungrounded_value_is_dropped_and_page_unreadable(tmp_path):
    d = one_file(tmp_path, "PAN: ABCDE1234F", RawField("ABCDE1234G", 1, line=1))
    f = d.fields["pan"]
    assert (f.status, f.value) == ("UNGROUNDED", None) and f.citation["line"] == 1
    assert d.pages[0].status == "UNREADABLE_NEEDS_RESCAN"


def test_bad_citation_is_ungrounded(tmp_path):
    for rf in (
        RawField("PAN", 1, line=9),
        RawField("PAN", 2, line=1),
        RawField("PAN", 1, json_pointer="/x"),
        RawField("PAN", 1),
    ):
        assert one_file(tmp_path, "PAN: X", rf).fields["pan"].status == "UNGROUNDED"


def test_value_over_cap_is_ungrounded(tmp_path):
    long = "A" * 301
    assert one_file(tmp_path, long, RawField(long, 1, line=1)).fields["pan"].status == "UNGROUNDED"


def test_out_of_scope_citation_is_ungrounded(tmp_path):
    (tmp_path / "a.txt").write_text("l1\nPAN X\nl3")
    ing = read_packet(tmp_path)
    resp = ExtractionResponse(
        [Segment("PAN", Scope(lines=(1, 1)), {"pan": RawField("PAN X", 1, line=2)})], {1: 1.0}
    )
    d = extract_packet(ing, redact_packet(ing.lines()), FakeLLMClient({"a.txt": resp}))[0]
    assert d.fields["pan"].status == "UNGROUNDED"


def test_low_legibility_makes_page_unreadable(tmp_path):
    d = one_file(tmp_path, "PAN X", RawField("PAN X", 1, line=1), legibility=0.79)
    assert d.fields["pan"].status == "ON_UNREADABLE_PAGE" and d.fields["pan"].value is None
    assert d.pages[0].status == "UNREADABLE_NEEDS_RESCAN"
    ok = one_file(tmp_path, "PAN X", RawField("PAN X", 1, line=1), legibility=0.80)
    assert ok.fields["pan"].status == "FOUND"


def test_missing_field_not_present_and_empty_response_keeps_file(tmp_path):
    assert one_file(tmp_path, "x", None).type == "UNKNOWN"
    d = one_file(tmp_path, "x", RawField(None, 1), typ="NOT_A_TYPE")
    assert d.type == "UNKNOWN" and d.fields == {}


def date_doc(tmp_path, printed):
    (tmp_path / "a.txt").write_text(f"Valid to: {printed}\nother")
    ing = read_packet(tmp_path)
    seg = Segment("SHOP_ACT_LICENCE", Scope(), {"expiry_date": RawField(printed, 1, line=1)})
    resp = ExtractionResponse([seg], {1: 1.0})
    return extract_packet(ing, redact_packet(ing.lines()), FakeLLMClient({"a.txt": resp}))[0]


@pytest.mark.parametrize(
    "printed,iso",
    [
        ("2026-11-30", "2026-11-30"),
        ("30 Nov 2026", "2026-11-30"),
        ("30 November 2026", "2026-11-30"),
    ],
)
def test_dates_normalised(tmp_path, printed, iso):
    f = date_doc(tmp_path, printed).fields["expiry_date"]
    assert (f.status, f.value) == ("FOUND", iso)


def test_numeric_date_stays_as_printed_and_page_stays_readable(tmp_path):
    d = date_doc(tmp_path, "03/04/26")
    f = d.fields["expiry_date"]
    assert (f.status, f.value) == ("UNGROUNDED", "03/04/26")
    assert d.pages[0].status == "OK"
    assert d.fields["issue_date"].status == "NOT_PRESENT"


def test_one_ungrounded_signatory_fails_whole_field():
    ing = read_packet(ROOT / "packet_01_clean")
    resp = synthetic_client(ing).responses["shop_act_partnership_deed.json"]
    deed = resp.segments[1]
    sig = deed.fields["authorized_signatories"]
    bad = RawField(sig.value + ["Invented Person"], 1, json_pointer=sig.json_pointer)
    resp = ExtractionResponse(
        [
            resp.segments[0],
            Segment("PARTNERSHIP_DEED", deed.scope, {**deed.fields, "authorized_signatories": bad}),
        ],
        {1: 1.0},
    )
    c = FakeLLMClient({**synthetic_client(ing).responses, "shop_act_partnership_deed.json": resp})
    docs, _ = run(ROOT / "packet_01_clean", c)
    d = next(d for d in docs if d.type == "PARTNERSHIP_DEED")
    assert (
        d.fields["authorized_signatories"].status,
        d.fields["authorized_signatories"].value,
    ) == ("UNGROUNDED", None)
    assert d.fields["legal_name"].status == "ON_UNREADABLE_PAGE"  # same page went bad


def test_missed_pii_withholds_file_and_is_never_sent():
    ing = read_packet(ROOT / "packet_01_clean")
    client = synthetic_client(ing)
    # make the re-scan see an Aadhaar-shaped number in one file only
    ing.files["pan_extract.json"].pages[0].lines.append('  "x": "1234 5678 9012"')
    red = redact_packet(ing.lines(), detector=lambda line, keep: [])
    docs = extract_packet(ing, red, client)
    assert {d.source_file for d in docs if d.status == "REDACTION_FAILED"} == {
        s for s, f in red.files.items() if f.status == "REDACTION_FAILED"
    }
    assert all("1234 5678 9012" not in r.prompt() for r in client.calls)
    pan = next(d for d in docs if d.source_file == "pan_extract.json")
    assert pan.type == "UNKNOWN" and pan.status == "REDACTION_FAILED" and pan.fields == {}
    assert "pan_extract.json" not in {r.source_file for r in client.calls}


def test_fake_raises_on_unknown_file():
    with pytest.raises(KeyError):
        FakeLLMClient({}).extract(ExtractionRequest("z", []))


def test_unbreakable_json_fails_closed(tmp_path):
    (tmp_path / "a.json").write_text('{"n": 123456789012, "pan": "ABCDE1234F"}')
    ing = read_packet(tmp_path)
    resp = ExtractionResponse(
        [Segment("PAN", Scope(), {"pan": RawField("ABCDE1234F", 1, json_pointer="/pan")})], {1: 1.0}
    )
    d = extract_packet(ing, redact_packet(ing.lines()), FakeLLMClient({"a.json": resp}))[0]
    assert d.fields["pan"].status == "UNGROUNDED"
