#!/bin/sh
# Runs the end-to-end demo inside the built image with a memory limit, and prints the peak it used.
# Usage: worker/test_image.sh 4g
set -eu
docker run --rm --network none --memory "$1" --memory-swap "$1" \
  -e FINAI_AI_EXTERNAL=0 -e FINAI_REQUIRE_PERSISTENCE=0 -e FINAI_PARSER=docling -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$PWD/tests:/app/tests:ro" -v "$PWD/worker:/app/worker:ro" \
  kycbot-doc-worker sh -c '
    python worker/demo_docling.py; code=$?
    echo "peak memory (bytes): $(cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo unknown)"
    exit $code'
