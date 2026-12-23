# KYCBOT document-processing worker: Docling + OCR, kept OUT of the Vercel function bundle.
# Build:  docker build -f worker/Dockerfile -t kycbot-doc-worker .
# Run:    docker run --rm --env-file worker/worker.env -v kycbot-models:/models kycbot-doc-worker
# Free and local: models are open source and fetched at BUILD time (nothing is downloaded at run time).
FROM python:3.12.10-slim-bookworm@sha256:fd95fa221297a88e1cf49c55ec1828edd7c5a428187e67b5d1805692d11588db

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DOCLING_ARTIFACTS_PATH=/models/docling \
    HF_HOME=/models/hf \
    FINAI_TESSDATA_DIR=/usr/share/tesseract-ocr/5/tessdata \
    FINAI_PARSER=auto FINAI_OCR_LANGS=en,hi,gu \
    FINAI_REQUIRE_PERSISTENCE=1
# Give the container 4 GB: three small scans peaked at 2.3 GB, and 2 GB was killed (out of memory).
# FINAI_REQUIRE_PERSISTENCE: without its database settings it stops, never uses a throwaway database.
# Tesseract 5 with English, Hindi, Gujarati and OSD (orientation) data; libs OpenCV/Docling need.
RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-guj tesseract-ocr-osd \
      libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY worker/requirements.txt /tmp/requirements.txt
# CPU-only torch keeps the image small (no CUDA wheels); everything else from the pinned list.
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/requirements.txt \
 && python -m spacy download en_core_web_sm        # Presidio NER model (free, ~12 MB)

# Model cache: layout (Heron), TableFormer and RapidOCR English models are baked into the image
# at /models. Mount a volume on /models to share or refresh the cache across container rebuilds.
RUN mkdir -p /models/docling /models/hf \
 && docling-tools models download layout tableformer -o /models/docling \
 && docling-tools models download rapidocr --rapidocr-backend-lang onnxruntime:en -o /models/docling

COPY pyproject.toml ./
COPY src ./src
COPY data/mock_registry.json ./data/mock_registry.json
COPY docs/ocr-benchmark.json ./docs/ocr-benchmark.json
RUN pip install --no-deps -e .

# Least privilege: a system user that can read the models and write only its own cache/tmp.
RUN useradd --system --create-home worker && chown -R worker /models /app
USER worker

# Secrets come at runtime only (never baked in): SUPABASE_DB_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY.
# Switches: FINAI_AI_PIPELINE=1, FINAI_DEMO_MODE=1 (synthetic only) or FINAI_REAL_KYC_ALLOWED=1.
# Startup capability check fails the container fast when Docling/OCR cannot work (exit 1);
# `--smoke` also converts a tiny sample (slower, use sparingly).
# Healthy = the worker loop touched its file in the last 20 minutes (cheap; one file never takes that long).
ENV FINAI_ALIVE_FILE=/tmp/kycbot-alive
HEALTHCHECK --interval=60s --timeout=10s --start-period=300s --retries=3 \
  CMD test -n "$(find /tmp/kycbot-alive -mmin -20 2>/dev/null)"
CMD ["sh", "-c", "python -m finai.ai.capabilities --check && exec python -m finai.ai.worker"]
