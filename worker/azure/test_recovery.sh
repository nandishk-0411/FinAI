#!/bin/sh
# Runs on the machine: does a reader that hangs, and one that crashes, come back by itself? About 6 minutes.
# Uses a stand-in that does nothing, so it refuses to run once the real reader is there.
set -u
if docker inspect kycbot-worker >/dev/null 2>&1; then echo "The reader is in use. Not tested."; exit 0; fi
show() { docker inspect -f '{{.State.StartedAt}} {{.State.Health.Status}} crashes-recovered={{.RestartCount}}' kycbot-worker; }
trap 'docker rm -f kycbot-worker >/dev/null' EXIT
echo "cron: $(systemctl is-active cron)"
docker run -d --name kycbot-worker --restart unless-stopped --network none \
  --health-interval 5s --health-start-period 1s --health-retries 1 kycbot-doc-worker sleep 5000 >/dev/null
sleep 15; echo "HUNG    $(show)"
before=$(docker inspect -f '{{.State.StartedAt}}' kycbot-worker)
i=0; while [ $i -lt 34 ] && [ "$(docker inspect -f '{{.State.StartedAt}}' kycbot-worker)" = "$before" ]; do sleep 10; i=$((i+1)); done
echo "AFTER   $(show)"
[ "$(docker inspect -f '{{.State.StartedAt}}' kycbot-worker)" != "$before" ] && echo "hung reader: restarted" || echo "hung reader: NOT RESTARTED"
journalctl -u cron --no-pager 2>/dev/null | grep -i kycbot | tail -2
kill -9 "$(docker inspect -f '{{.State.Pid}}' kycbot-worker)"; sleep 8
[ "$(docker inspect -f '{{.State.Running}} {{.RestartCount}}' kycbot-worker)" = "true 1" ] && echo "crashed reader: restarted" || echo "crashed reader: NOT RESTARTED  $(show)"
