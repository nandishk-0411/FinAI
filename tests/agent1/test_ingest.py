import json
from pathlib import Path

from pdfs import make_pdf

from finai.agent1.ingest import MISSING, read_packet, resolve_pointer

ROOT = Path(__file__).parents[2] / "data/synthetic_packets"


def test_all_synthetic_packets_read():
    for d in sorted(ROOT.iterdir()):
        ing = read_packet(d)
        assert not ing.skipped
        assert len(ing.files) == len(list(d.glob("*.json")))


def test_packet_06_utility_bill_pages():
    bill = read_packet(ROOT / "packet_06_pii_and_unreadable").files["utility_bill.json"]
    assert [(p.number, p.unreadable) for p in bill.pages] == [(1, False), (2, True)]


def test_unpaged_json_is_page_1():
    f = read_packet(ROOT / "packet_01_clean").files["utility_bill.json"]
    assert len(f.pages) == 1 and not f.paged


def test_skipped_and_hidden(tmp_path):
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "b.png").write_bytes(b"x")
    (tmp_path / "bad.json").write_text("{nope")
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    (tmp_path / ".hidden.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    ing = read_packet(tmp_path)
    assert list(ing.files) == ["a.txt"]
    assert sorted(ing.skipped) == [
        ("b.png", "UNSUPPORTED_EXTENSION"),
        ("bad.json", "UNPARSEABLE"),
        ("bad.pdf", "UNPARSEABLE"),
    ]


def test_txt_empty_and_garbled_are_unreadable(tmp_path):
    (tmp_path / "empty.txt").write_text("  \n")
    (tmp_path / "junk.txt").write_text("���� ab", encoding="utf-8")
    (tmp_path / "ok.txt").write_text("PAN ABCDE1234F\nline two")
    f = read_packet(tmp_path).files
    assert f["empty.txt"].pages[0].unreadable and f["junk.txt"].pages[0].unreadable
    assert not f["ok.txt"].pages[0].unreadable and len(f["ok.txt"].pages[0].lines) == 2


def test_pdf_text_layer_and_image_only_page(tmp_path):
    (tmp_path / "x.pdf").write_bytes(make_pdf(["Hello page one", None, "Third page"]))
    pages = read_packet(tmp_path).files["x.pdf"].pages
    assert [p.unreadable for p in pages] == [False, True, False]
    assert pages[0].lines == ["Hello page one"]


def test_json_pages_must_be_sequential(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps({"pages": [{"page": 2, "x": "y"}]}))
    assert read_packet(tmp_path).skipped == [("a.json", "UNPARSEABLE")]


def test_resolve_pointer():
    doc = {"a": [{"b/c": 1}], "d~e": "x"}
    assert resolve_pointer(doc, "/a/0/b~1c") == 1
    assert resolve_pointer(doc, "/d~0e") == "x"
    assert resolve_pointer(doc, "") is doc
    assert resolve_pointer(doc, "/a/5") is MISSING
    assert resolve_pointer(doc, "/zzz") is MISSING
