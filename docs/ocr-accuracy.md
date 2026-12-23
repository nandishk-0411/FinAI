# Docling OCR golden-set accuracy (synthetic data only)

Measured 2026-12-21 on Windows, CPU, Docling 2.159.1 + RapidOCR (`DoclingOcrBackend`, English,
`force_full_page_ocr`), through `finai.agent1.ocr_reader`. ADR-0005 said the Docling wiring was
stub-tested only; this is the first real run, and it **works end to end** (no failures in 40 files).

Set: the 5 documents of `data/synthetic_packets/packet_01_clean`, rendered by
`finai.agent1.synth_scans.make_synthetic_scans` as PNG and image-only PDF (verified no text layer),
4 defect variants each = 40 files. Truth = the `key: value` lines of the source JSON.
- char-sim: `difflib` ratio between truth text and OCR text (order- and layout-sensitive).
- value-exact: share of truth values (text after `: `) found verbatim in the OCR output.

| variant | file | char-sim | value-exact |
|---|---|---|---|
| clean | png | 0.974 | 1.000 |
| clean | pdf | 0.967 | 0.895 |
| lowres (18 px) | png | 0.980 | 1.000 |
| lowres | pdf | 0.983 | 0.967 |
| noisy (salt-and-pepper + blur) | png | 0.968 | 0.952 |
| noisy | pdf | 0.970 | 0.919 |
| skew (1.8 deg) | png | 0.866 | 1.000 |
| skew | pdf | 0.862 | 0.895 |

Runtime about 16 s per file on CPU (627 s for 40, includes first model load).

## Gaps and notes
- Image-only PDFs lose about 5-10 points of exact values versus the same image as PNG. Cause not
  yet diagnosed (suspects: PDF rasterisation resolution at 150 dpi, line merging). Investigate before
  trusting scanned PDFs; the grounding check (ADR-0002) will drop a misread value, not repair it.
- Skew lowers char-sim (line order/merging) while PNG values stay exact.
- Synthetic fonts are clean machine print: real phone photos, handwriting, stamps and Hindi/Gujarati
  are untested. Expect lower accuracy.
- First run downloads layout/OCR models (HuggingFace, ~hundreds of MB); Windows warns about
  symlinks (harmless). Worker host needs several GB RAM and tens of seconds per page on CPU.
- The measurement script is not committed; rerun with `make_synthetic_scans(tmp)` plus
  `DoclingOcrBackend().read(path)`.

## 23 December 2026: page size for OCR

Docling enlarges each page three times before OCR. A six-page 300 dpi scan then crashed the 4 GB reader once and took 11
minutes. `FINAI_OCR_SCALE` is now 2, and a PDF page is drawn at no more than 9 million pixels.

Same files, Docling with Tesseract, 3 against 2: field accuracy equal or better on all 16 readable files (11 English from
`ocr_bench --quick`, 5 scanned Hindi and Gujarati). The Hindi GST certificate rose from 0.75 to 1.00; English scans took
about 18% less time. Photos at an angle and a page skewed by 3 degrees still score 0 in this test at either size.

## 23 December 2026: tilt, language and the gap for scanned PDFs

- The tilt correction turned pages the wrong way, doubling every tilt. Fixed; a straight page is now left alone.
- A page that is plainly English is read in English alone, by RapidOCR. With Hindi and Gujarati switched on, Tesseract read
  `SYNTF0001R` as `SYNTFO0001R`.
- The 5 to 10 points lost by scanned PDFs (above) came from redrawing the page at another size. Both readers now draw it at the
  scan's own size. RapidOCR on `make_synthetic_scans`, exact values: pdf clean 0.967, pdf skew 0.938, png clean and skew 1.000.
