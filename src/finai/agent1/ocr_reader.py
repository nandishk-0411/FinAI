"""Optional local OCR for scanned PDFs and images (ADR-0005).

Docling is imported lazily and only when a scanned input actually needs it, so the fast path
(.txt, .json, text-layer .pdf) and the test-suite never load an OCR model. OCR output is plain
lines: it enters the same redaction and re-scan path as any other text (ADR-0004).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})
ENGINES = ("rapidocr", "easyocr", "tesseract")
# Docling spells English differently per engine.
_LANG = {"rapidocr": ["english"], "easyocr": ["en"], "tesseract": ["eng"]}


class OcrUnavailable(RuntimeError):
    """The optional OCR backend (or its runtime) is not installed or failed to start."""


@dataclass(frozen=True)
class OcrPage:
    lines: list[str]
    confidence: float | None = None  # 0..1 when the engine reports one


class OcrBackend(Protocol):
    def read(self, path: Path) -> list[OcrPage]: ...


class DoclingOcrBackend:
    """Docling with OCR configured explicitly: English, full-page OCR, a named engine."""

    def __init__(self, engine: str = "rapidocr"):
        if engine not in ENGINES:
            raise ValueError(f"engine must be one of {ENGINES}")
        self.engine = engine
        self._converter = None

    def _build(self):
        try:
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import (
                EasyOcrOptions,
                PdfPipelineOptions,
                RapidOcrOptions,
                TesseractCliOcrOptions,
            )
            from docling.document_converter import (
                DocumentConverter,
                ImageFormatOption,
                PdfFormatOption,
            )
        except ImportError as e:
            raise OcrUnavailable(
                "OCR needs the optional backend: pip install 'finai[ocr]' "
                "(docling plus onnxruntime for rapidocr)"
            ) from e
        cls = {
            "rapidocr": RapidOcrOptions,
            "easyocr": EasyOcrOptions,
            "tesseract": TesseractCliOcrOptions,
        }[self.engine]
        # force_full_page_ocr is Docling's full-page mode: ignore any text layer, OCR every page
        ocr = cls(lang=_LANG[self.engine], force_full_page_ocr=True)
        opts = PdfPipelineOptions(do_ocr=True, ocr_options=ocr)
        return DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=opts),
                InputFormat.IMAGE: ImageFormatOption(pipeline_options=opts),
            }
        )

    def read(self, path: Path) -> list[OcrPage]:
        try:
            if self._converter is None:
                self._converter = self._build()
            result = self._converter.convert(path)
        except OcrUnavailable:
            raise
        except ImportError as e:  # e.g. onnxruntime missing at conversion time
            raise OcrUnavailable(f"OCR runtime missing: {e.name}") from e
        doc = result.document
        scores = getattr(getattr(result, "confidence", None), "pages", None) or {}
        pages = []
        for n in sorted(doc.pages):
            text = doc.export_to_text(page_no=n) if hasattr(doc, "export_to_text") else ""
            conf = getattr(scores.get(n), "ocr_score", None)
            pages.append(OcrPage(text.splitlines(), None if conf is None else float(conf)))
        return pages
