# Docling document-processing worker: setup, versions, resources

Docling is the primary document parser (ADR-0022). It, its models and the OCR engines run only in the
document-processing worker, never in the Vercel API. Everything below is free and open source.

## Tested versions (Windows 11, Python 3.12.10, CPU only)

| component | version |
|---|---|
| docling / docling-slim | 2.159.1 |
| docling-core / docling-ibm-models / docling-parse | 2.110.0 / 4.0.6 / 7.29.1 |
| rapidocr (PP-OCRv6 small, ONNX) | 3.10.1 |
| onnxruntime | 1.32.0 |
| torch / torchvision (CPU) | 2.16.0 / 0.29.2 |
| transformers / huggingface_hub | 5.27.1 / 2.8.0 |
| pypdfium2 / pypdf / Pillow / numpy | 5.15.2 / 7.4.0 / 13.0.0 / 2.4.6 |
| presidio-analyzer / -anonymizer / spaCy (+ en_core_web_sm 3.8.0) | 2.2.366 / 2.2.366 / 3.8.21 |
| Tesseract | 5.4.0 (UB Mannheim build), eng + osd, hin + guj from `tessdata_fast` |
| psutil / rapidfuzz | 7.2.2 / 4.0.1 |

The exact pinned list is `worker/requirements.txt`; the `ocr` and `worker` extras in `pyproject.toml` pin the same
versions. They are NOT in the root `requirements.txt` or the core dependencies (the Vercel bundle stays light).

## Windows (development)

```powershell
.venv\Scripts\python -m pip install -r worker\requirements.txt          # or: pip install -e ".[worker]"
.venv\Scripts\python -m spacy download en_core_web_sm                    # Presidio NER model
# Tesseract: install the Windows build (eng+osd), then add Hindi and Gujarati:
#   copy hin.traineddata and guj.traineddata (tessdata_fast) into a folder together with eng/osd traineddata
#   AND the stock `configs` folder from "C:\Program Files\Tesseract-OCR\tessdata" (Docling asks for the `tsv` config;
#   finai.ai.ocr copies it automatically if it is missing)
$env:FINAI_TESSDATA_DIR = "$HOME\.cache\finai\tessdata"
$env:TESSDATA_PREFIX    = $env:FINAI_TESSDATA_DIR
# Docling models (about 730 MB, one time):
$env:DOCLING_ARTIFACTS_PATH = "$HOME\.cache\finai\docling"
.venv\Scripts\docling-tools models download layout tableformer -o $env:DOCLING_ARTIFACTS_PATH
.venv\Scripts\docling-tools models download rapidocr --rapidocr-backend-lang onnxruntime:en -o $env:DOCLING_ARTIFACTS_PATH
# Verify
.venv\Scripts\python -m finai.ai.capabilities --check --smoke
```

Hindi/Gujarati fixtures are rendered through headless Edge/Chrome (Pillow here lacks libraqm shaping); set `FINAI_BROWSER`
if the browser is elsewhere. Tests skip when a browser is missing.

## Docker

`worker/Dockerfile` (python 3.12.10-slim): apt Tesseract + eng/hin/guj/osd, pinned pip set with the CPU torch index,
`docling-tools models download` into `/models/docling` at BUILD time (no runtime downloads), non-root user,
`HEALTHCHECK` = `python -m finai.ai.capabilities --check`, startup runs the same check first and refuses to start when
not ready. Mount a volume on `/models` to share the cache. Config template: `worker/worker.env.example`.
NOTE: the Dockerfile was written against the tested versions but has NOT been built in this session (no Docker
daemon was used); build it once and run `docker run --rm kycbot-doc-worker python -m finai.ai.capabilities --check --smoke`.

## Switches

`FINAI_PARSER=docling|legacy|auto` (auto = Docling if installed), `FINAI_OCR_LANGS=en,hi,gu`, `FINAI_OCR_ENGINE=auto`,
`DOCLING_ARTIFACTS_PATH`, `FINAI_TESSDATA_DIR`, `FINAI_OCR_BENCHMARK` (alternative benchmark JSON), `FINAI_PRESIDIO=1`.

## Model and disk sizes

Docling layout (Heron, torch + ONNX) 2 x 164 MB, TableFormer (`docling-models`) 342 MB, RapidOCR English models 62 MB
(plus 31 MB bundled with the package), tessdata_fast: eng 4.1 MB, hin 1.1 MB, guj 1.4 MB, osd 10.6 MB.

## Resource measurements

Measured by `python -m finai.eval.ocr_bench --resources` (4 synthetic files per system in a fresh subprocess; peak RSS of
the whole process tree, includes model load; one developer laptop, CPU, no GPU):

| system | peak RSS MB | cold first file s | warm mean s/file | files |
|---|---|---|---|---|
| tesseract | 171 | 1.86 | 1.26 | 4 |
| rapidocr | 454 | 4.34 | 3.03 | 4 |
| docling_rapidocr | 1383 | 31.47 | 13.92 | 4 |
| docling_tesseract | 1453 | 36.86 | 11.43 | 4 |

The first Docling call in a process pays model load (cold). A scanned page costs about 10-25 s warm through Docling;
a digital PDF page about 4-10 s (layout + TableFormer, no OCR). Size workers at about 2 GB RAM each.

## Troubleshooting

- `Conversion failed ... 'text'` with Tesseract: the tessdata folder lacks `configs/tsv` (see above).
- Tesseract returns nothing on a phone photo: the reader retries in sparse-text mode (`--psm 11`) after flattening
  uneven lighting; a photo can still end `needs_review`, which is the intended outcome.
- Windows symlink warnings from Hugging Face are harmless.
