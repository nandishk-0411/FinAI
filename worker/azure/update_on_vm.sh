#!/bin/sh
# Rebuilds the reader from one commit and starts it again with the keys already here. Sent by `azure_worker.py update`.
set -eu
cd /opt/kycbot
git -C src fetch -q origin
git -C src checkout -q --detach __COMMIT__
docker build -f src/worker/Dockerfile -t kycbot-doc-worker src > build.log 2>&1 || { tail -n 5 build.log; exit 1; }
[ -f worker.env ] && sh src/worker/azure/run_reader.sh || echo "Built. The keys have not been entered yet."
docker image prune -f >/dev/null
echo "Version: $(git -C src rev-parse --short HEAD)"
