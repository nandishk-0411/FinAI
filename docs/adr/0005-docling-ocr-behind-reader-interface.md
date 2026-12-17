# Docling OCR is an optional backend behind the reader, never a default dependency

Scanned PDFs and images (`.png`, `.jpg`, `.jpeg`, image-only `.pdf`) are read by Docling (MIT) through an `OcrBackend` interface, lazy-imported only when such a file appears. Text, JSON and text-layer PDFs stay on the fast path. OCR is configured explicitly: English, full-page OCR (`force_full_page_ocr`), and a named engine (RapidOCR by default; EasyOCR or Tesseract selectable) rather than Docling's silent defaults. OCR lines enter the same redaction, re-scan and grounding path as any other text, so a leak still withholds the file (ADR-0004). Empty, mostly non-printable or low-confidence OCR becomes UNREADABLE_NEEDS_RESCAN.

## Consequences

- Without the backend, images are skipped as `OCR_UNAVAILABLE` (the packet becomes NEEDS_ATTENTION) and image-only PDFs stay UNREADABLE; nothing is guessed.
- `read_packet(ocr=None)` is text-only, so pytest never loads a model. The CLI entry points pass `DoclingOcrBackend()`.
- The Docling wiring is tested against a stub of its API only. Verify it once against a real install (`pip install 'finai[ocr]'`) before relying on it.
