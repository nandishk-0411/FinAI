# Docling is the primary document parser; OCR engines sit behind it

Status: accepted. Supersedes the OCR parts of ADR-0005 where they conflict (ADR-0005 made Docling an optional English-only fallback for scanned files; its "never a default dependency of the API" rule still holds).

## Decision

Docling (layout model + TableFormer + OCR) is the primary parser of the Document Intelligence Agent. It runs ONLY in the document-processing worker (`worker/Dockerfile`); the Vercel API never imports it (`src/finai/ai/docling_reader.py` is reached only from `read_document` inside the worker, with lazy imports).

Routing, decided per page from the file itself:
- digital PDF pages: Docling layout + tables over the native text, OCR off;
- scanned PDF pages: rasterised at 200 dpi, preprocessed (EXIF, orientation, deskew, uneven-light flattening, contrast), then Docling OCR. A page-sized scan fed to Docling's PDF route is classified as one Picture, which loses tables and reading order (measured, `docs/ocr-benchmark.md`);
- mixed PDFs: contiguous page runs of the same kind, one route each;
- images: the same preprocessing, then Docling OCR;
- unreadable or low-confidence results end `needs_review` / `unreadable` with an owner-safe replacement reason.

OCR engines are chosen by `select_engine(lang, quality, measured_scores)` from the committed benchmark (`docs/ocr-benchmark.json`): RapidOCR (English only) vs Tesseract (English, Hindi, Gujarati), by language support first, then measured field accuracy minus a cost term. Without data: RapidOCR for English, Tesseract for Hindi/Gujarati.

Agents never touch files. They call narrow validated tools (`src/finai/ai/doctools.py`: classify, extract text, run OCR from an allow-list, extract tables, assess quality, retrieve evidence, one bounded alternative extraction per document version). Inputs are `document_id` + `version`, resolved through an injected case-scoped resolver; output text is privacy-masked. Document text is data: tool behaviour depends only on numeric quality signals.

Privacy: parsing and OCR are local. Docling output (lines, tables, headings, key values) is masked by the shield (and Presidio when `FINAI_PRESIDIO=1`) before storage, and by the egress gate before any model. Officer-facing derivatives are rebuilt from pixels (`redact_derivative.py`): image-only, no text layer, fresh metadata, verified by `verify_derivative_clean`.

## Consequences

- The legacy reader (text layer + RapidOCR/Tesseract directly) remains as the fallback when Docling is not installed, and when a test or demo injects an engine. `FINAI_PARSER=docling|legacy|auto`.
- The worker image is large (torch CPU, layout and table models, about 0.7 GB of models). Cold start is about a minute; a scanned page takes roughly 10-25 s on CPU. Numbers: `docs/docling-setup.md`.
- Confidence from Docling is per page, not per line; routing therefore also needs document type, line counts and table detection, not confidence alone.
- Handwriting, stamps and real phone photos are untested; they are routed to review or replacement, not trusted.
