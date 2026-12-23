#!/bin/sh
# Runs the browser tests' server inside the worker image: E2E_PYTHON=./e2e/in_image.sh npx playwright test
# The website and the real document reader then use exactly the libraries and memory of a worker host.
# Permanent storage is switched off for this test server only: it uses a throwaway local database.
exec docker run --rm --init --network host --memory 4g --memory-swap 4g \
  -v "$(cd .. && pwd):/repo:ro" -w /tmp -e PYTHONPATH=/repo/src -e PYTHONDONTWRITEBYTECODE=1 \
  -e FINAI_REQUIRE_PERSISTENCE=0 -e E2E_PORT -e E2E_PARSER kycbot-doc-worker python "/repo/web/$1"
