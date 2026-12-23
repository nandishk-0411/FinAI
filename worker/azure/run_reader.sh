#!/bin/sh
# Starts the reader with the settings already on this machine. It restarts by itself after a crash or a reboot.
set -eu
cd "${KYCBOT_HOME:-/opt/kycbot}"
docker rm -f kycbot-worker >/dev/null 2>&1 || true
docker run -d --name kycbot-worker --restart unless-stopped --memory 3300m --memory-swap 4300m \
  --cap-drop ALL --security-opt no-new-privileges --log-opt max-size=10m --log-opt max-file=3 \
  --env-file worker.env kycbot-doc-worker >/dev/null
echo STARTED
