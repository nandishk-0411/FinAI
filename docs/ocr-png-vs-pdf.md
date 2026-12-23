## Investigation: PNG vs scanned-PDF accuracy gap

Earlier report (docs/ocr-accuracy.md): PNG 1.00 vs scanned PDF 0.895 value-exact. Re-measured here on 4 synthetic documents (field exact match), REAL engines.

| hypothesis | measurement | result |
|---|---|---|
| H1 raster DPI (direct RapidOCR on pdfium render of the 150-dpi scan) | field acc by dpi | {72: 1.0, 100: 1.0, 150: 1.0, 200: 1.0, 300: 1.0, 'native(150)': 1.0, 'png_original_1240px': 1.0} |
| H2 JPEG vs lossless embedding | field acc | {'lossless_flate': 1.0, 'jpeg_q90': 1.0, 'jpeg_q75_old_default': 1.0, 'jpeg_q60': 0.917} |
| H3 old reader (Docling PDF route, images_scale 1.0): PNG vs lossless PDF vs JPEG-q75 PDF (the old synthetic default) | field acc | png 1.0, pdf 0.25, pdf-jpeg75 0.5 |
| H3b Docling PDF route, images_scale 1.0 / 2.78 | field acc | 1.0 / 1.0 |
| tables detected (of 4; only the bank statement has one) | PDF native 1.0 / 2.78, new reader png / pdf | 0 / 0, 1 / 1 |
| Fix: rasterise at the scan's native dpi, preprocess, Docling image route | field acc png / lossless pdf / jpeg75 pdf | 1.0 / 1.0 / 1.0 |

