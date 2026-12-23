#!/bin/sh
# Starts the reader with the settings already on this machine. It restarts by itself after a crash or a reboot,
# and ends itself between two papers when it holds more than FINAI_RECYCLE_MB (memory and swap)
set -eu
cd "${KYCBOT_HOME:-/opt/kycbot}"
docker stop -t 20 kycbot-worker >/dev/null 2>&1 || true  # it hands back the paper it is reading
docker rm -f kycbot-worker >/dev/null 2>&1 || true
docker run -d --name kycbot-worker --restart unless-stopped --memory 3300m --memory-swap 4300m \
  --cap-drop ALL --security-opt no-new-privileges --log-opt max-size=10m --log-opt max-file=3 \
  -e FINAI_RECYCLE_MB=2900 -e MALLOC_ARENA_MAX=2 --env-file worker.env kycbot-doc-worker >/dev/null
echo STARTED
