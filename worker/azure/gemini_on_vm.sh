#!/bin/sh
# Runs on the machine as root. `on KEY` (the Gemini key, encrypted for this machine) or `off`.
# Before switching on, it asks Google only whether the key and model exist: no document and no prompt is sent.
# `off` also removes the key. Connecting to a project again (start_on_vm.sh) always starts with Gemini off.
set -eu
umask 077
HOME_DIR="${KYCBOT_HOME:-/opt/kycbot}"
cd "$HOME_DIR"
[ -f worker.env ] || { echo "REFUSED: the reader is not connected to a project yet."; exit 1; }
grep -q '^FINAI_REAL_KYC_ALLOWED=0$' worker.env || { echo "REFUSED: Gemini is for made-up documents only."; exit 1; }
trap 'rm -f new.env' EXIT
grep -vE '^(FINAI_AI_EXTERNAL|FINAI_LLM_[A-Z_]+|GEMINI_API_KEY)=' worker.env > new.env
case "${1:-}" in
  on)
    key=$(printf %s "$2" | base64 -d | openssl pkeyutl -decrypt -inkey key.pem -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256)
    case "$key" in ""|*[!A-Za-z0-9._-]*) echo "REFUSED: that does not look like a Gemini key."; exit 1;; esac
    model=gemini-3.5-flash-lite
    code=$(printf 'header = "x-goog-api-key: %s"\n' "$key" | curl -s -m 20 -K - -o /dev/null -w '%{http_code}' "https://generativelanguage.googleapis.com/v1beta/models/$model") || code=none
    [ "$code" = 200 ] || { echo "REFUSED: Google did not accept that key for $model (answer: $code)."; exit 1; }
    printf 'FINAI_AI_EXTERNAL=1\nFINAI_LLM_PROVIDER=gemini\nFINAI_LLM_MODEL=%s\nFINAI_LLM_TIMEOUT=60\nGEMINI_API_KEY=%s\n' "$model" "$key" >> new.env
    echo "ACCEPTED: Google knows this key and $model.";;
  off) echo "FINAI_AI_EXTERNAL=0" >> new.env; echo "ACCEPTED: Gemini is off and its key is gone from this machine.";;
  *) echo "REFUSED: say on or off."; exit 1;;
esac
mv new.env worker.env
sh "$HOME_DIR/src/worker/azure/run_reader.sh"
