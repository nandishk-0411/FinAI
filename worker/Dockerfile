# KYCBOT AI worker: OCR + processing, kept OUT of the Vercel function bundle (Phase 1/3).
# Build:  docker build -f worker/Dockerfile -t kycbot-ai-worker .
# Run:    docker run --rm --env-file worker/worker.env kycbot-ai-worker
# Free to run locally. Nothing here calls a paid service; a model is used only if configured.
FROM python:3.12.8-slim-bookworm  # TODO(owner): pin the image digest before production

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# Tesseract with English, Hindi, Gujarati and OSD data (installed language models).
RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-guj tesseract-ocr-osd \
      libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY worker/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt \
 && python -m spacy download en_core_web_sm   # Presidio NER model (free, ~12 MB)

COPY pyproject.toml ./
COPY src ./src
COPY data/mock_registry.json ./data/mock_registry.json
RUN pip install --no-deps -e .

# Least privilege: no shell login, no write access outside /tmp.
RUN useradd --system --no-create-home worker
USER worker

# Secrets are injected at runtime (never baked in): SUPABASE_DB_URL, SUPABASE_URL,
# SUPABASE_SERVICE_ROLE_KEY. Switches: FINAI_AI_PIPELINE=1, FINAI_DEMO_MODE=1 (synthetic data only)
# or FINAI_REAL_KYC_ALLOWED=1 (only after compliance review), FINAI_OCR_LANGS=en,hi,gu.
HEALTHCHECK --interval=60s CMD python -c "import finai.ai.worker" || exit 1
CMD ["python", "-m", "finai.ai.worker"]
