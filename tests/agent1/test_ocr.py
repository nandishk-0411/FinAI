"""OCR is mocked: no model download, no docling import."""

import sys
import types
from pathlib import Path

import pytest
from pdfs import make_pdf

from finai.agent1.cli import NoSupportedFiles, run_agent1
from finai.agent1.ingest import read_packet
from finai.agent1.llm import ExtractionResponse, FakeLLMClient, Scope, Segment
from finai.agent1.ocr_reader import DoclingOcrBackend, OcrPage, OcrUnavailable


class FakeOcr:
    def __init__(self, pages=None, error=None):
        self.pages, self.error, self.calls = pages or [], error, []

    def read(self, path: Path):
        self.calls.append(path.name)
        if self.error:
            raise self.error
        return self.pages


def client_for(ing):
    resp = ExtractionResponse([Segment("UNKNOWN", Scope(), {})], {1: 1.0})
    return FakeLLMClient({s: resp for s in ing.files})


def packet_with(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    return tmp_path


def test_image_without_backend_stays_unsupported(tmp_path):
    ing = read_packet(packet_with(tmp_path, "scan.png", b"x"))
    assert ing.skipped == [("scan.png", "UNSUPPORTED_EXTENSION")]


@pytest.mark.parametrize("name", ["a.png", "a.jpg", "a.JPEG"])
def test_images_go_to_ocr(tmp_path, name):
    ocr = FakeOcr([OcrPage(["PAN: ABCDE1234F"], 0.95)])
    ing = read_packet(packet_with(tmp_path, name, b"x"), ocr)
    assert ocr.calls == [name]
    page = ing.files[name].pages[0]
    assert page.lines == ["PAN: ABCDE1234F"] and not page.unreadable


def test_ocr_text_is_redacted_before_the_llm(tmp_path):
    seen = []
    ocr = FakeOcr([OcrPage(["Aadhaar 1234 5678 9012", "call +91 98765 43210", "Firm: Acme"], 0.9)])
    folder = packet_with(tmp_path, "scan.png", b"x")

    def make_client(ing):
        c = client_for(ing)
        seen.append(c)
        return c

    packet = run_agent1(folder, make_client, ocr=ocr)
    prompt = seen[0].calls[0].prompt()
    assert "1234 5678 9012" not in prompt and "98765" not in prompt
    assert "[REDACTED:AADHAAR]" in prompt and "[REDACTED:PHONE]" in prompt
    assert packet.redaction_log.counts.aadhaar == 1 and packet.redaction_log.counts.phone == 1


def test_ocr_leak_the_redactor_misses_withholds_the_file(tmp_path):
    ocr = FakeOcr([OcrPage(["Aadhaar 1234 5678 9012"], 0.9)])
    packet = run_agent1(
        packet_with(tmp_path, "scan.png", b"x"), client_for, detector=lambda line, keep: [], ocr=ocr
    )
    assert [d.status for d in packet.documents] == ["REDACTION_FAILED"]
    assert packet.status == "NEEDS_ATTENTION"


@pytest.mark.parametrize(
    "page", [OcrPage([], 0.99), OcrPage(["  "], None), OcrPage(["Firm: Acme"], 0.3)]
)
def test_empty_or_low_legibility_ocr_is_unreadable(tmp_path, page):
    ing = read_packet(packet_with(tmp_path, "scan.png", b"x"), FakeOcr([page]))
    assert ing.files["scan.png"].pages[0].unreadable
    packet = run_agent1(tmp_path, client_for, ocr=FakeOcr([page]))
    assert packet.documents[0].pages[0].status == "UNREADABLE_NEEDS_RESCAN"
    assert packet.status == "NEEDS_ATTENTION"


def test_image_only_pdf_uses_ocr_but_text_pdf_does_not(tmp_path):
    ocr = FakeOcr([OcrPage(["Firm: Acme"], 0.9), OcrPage(["Page two"], 0.9)])
    (tmp_path / "scan.pdf").write_bytes(make_pdf([None, None]))
    (tmp_path / "clean.pdf").write_bytes(make_pdf(["Firm: Acme"]))
    ing = read_packet(tmp_path, ocr)
    assert ocr.calls == ["scan.pdf"]
    assert [p.lines for p in ing.files["scan.pdf"].pages] == [["Firm: Acme"], ["Page two"]]
    assert ing.files["clean.pdf"].pages[0].lines == ["Firm: Acme"]


def test_unavailable_backend_degrades_safely(tmp_path):
    ocr = FakeOcr(error=OcrUnavailable("missing"))
    (tmp_path / "scan.pdf").write_bytes(make_pdf([None]))
    (tmp_path / "photo.jpg").write_bytes(b"x")
    ing = read_packet(tmp_path, ocr)
    assert ing.files["scan.pdf"].pages[0].unreadable  # rescan, never a guess
    assert ing.skipped == [("photo.jpg", "OCR_UNAVAILABLE")]


def test_only_images_with_missing_backend_is_no_supported_files(tmp_path):
    with pytest.raises(NoSupportedFiles):
        run_agent1(
            packet_with(tmp_path, "a.png", b"x"), client_for, ocr=FakeOcr(error=OcrUnavailable())
        )


def test_docling_missing_gives_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "docling.datamodel.base_models", None)  # forces ImportError
    with pytest.raises(OcrUnavailable, match=r"finai\[ocr\]"):
        DoclingOcrBackend().read(Path("x.png"))


def test_unknown_engine_rejected():
    with pytest.raises(ValueError):
        DoclingOcrBackend("magic")


@pytest.mark.parametrize(
    "engine,lang", [("rapidocr", ["english"]), ("easyocr", ["en"]), ("tesseract", ["eng"])]
)
def test_docling_is_configured_explicitly(monkeypatch, engine, lang):
    made = {}

    def opts_cls(name):
        class Opts:
            def __init__(self, **kw):
                made["ocr"] = (name, kw)

        return Opts

    class Pipeline:
        def __init__(self, **kw):
            made["pipeline"] = kw

    class Converter:
        def __init__(self, format_options):
            made["formats"] = format_options

        def convert(self, path):
            doc = types.SimpleNamespace(
                pages={2: 1, 1: 1}, export_to_text=lambda page_no: f"line {page_no}\nmore"
            )
            return types.SimpleNamespace(document=doc, confidence=None)

    def mod(name, **attrs):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
        for k, v in attrs.items():
            setattr(sys.modules[name], k, v)

    for pkg in ("docling", "docling.datamodel"):
        mod(pkg)
    mod("docling.datamodel.base_models", InputFormat=types.SimpleNamespace(PDF="pdf", IMAGE="img"))
    mod(
        "docling.datamodel.pipeline_options",
        PdfPipelineOptions=Pipeline,
        RapidOcrOptions=opts_cls("rapidocr"),
        EasyOcrOptions=opts_cls("easyocr"),
        TesseractCliOcrOptions=opts_cls("tesseract"),
    )
    mod(
        "docling.document_converter",
        DocumentConverter=Converter,
        PdfFormatOption=lambda pipeline_options: pipeline_options,
        ImageFormatOption=lambda pipeline_options: pipeline_options,
    )
    pages = DoclingOcrBackend(engine).read(Path("x.png"))
    assert made["ocr"] == (engine, {"lang": lang, "force_full_page_ocr": True})
    assert made["pipeline"]["do_ocr"] is True
    assert [p.lines for p in pages] == [["line 1", "more"], ["line 2", "more"]]
