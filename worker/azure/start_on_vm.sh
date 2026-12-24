#!/bin/sh
# Runs on the machine as root. $1 and $2 are the two keys, encrypted for this machine's own private key.
# $3 is preview (default) or production, $4 the old cases it may read. Refuses unless both keys open that
# project; a refused key is not kept. The settings used before stay in previous.env for `go-back`.
set -eu
umask 077
HOME_DIR="${KYCBOT_HOME:-/opt/kycbot}"
cd "$HOME_DIR"
open_box() { printf %s "$1" | base64 -d | openssl pkeyutl -decrypt -inkey key.pem -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256; }
db=$(open_box "$1"); key=$(open_box "$2"); project="${3:-preview}"; cases="${4:-}"
case "$project" in
  preview) ref=duupnlwjavjvofjsjqki;;
  production) ref=xzkbwcqskmdhwsskehnp;;
  *) echo "REFUSED: unknown project."; exit 1;;
esac
case "$cases" in *[!A-Za-z0-9,-]*) echo "REFUSED: that is not a list of case numbers."; exit 1;; esac
# These two on the live site hold photos that may be a real person's. Each stays blocked until the owner has
# confirmed that its photos are made up and names it.
hold=""
if [ "$project" = production ]; then
  for c in APP-de79d165 APP-faa6a2db; do
    case ",$cases," in *,"$c",*) ;; *) hold="$hold${hold:+,}$c";; esac
  done
fi
trap 'rm -f new.env' EXIT
cat > new.env <<EOF
KYCBOT_PROJECT=$project
FINAI_ADOPT_CASES=$cases
FINAI_HOLD_CASES=$hold
SUPABASE_URL=https://$ref.supabase.co
SUPABASE_DB_URL=$db
SUPABASE_SERVICE_ROLE_KEY=$key
STORAGE_BACKEND=supabase
SUPABASE_STORAGE_BUCKET=pannadesk-documents
FINAI_REQUIRE_PERSISTENCE=1
FINAI_DEMO_MODE=1
FINAI_REAL_KYC_ALLOWED=0
FINAI_AI_PIPELINE=1
FINAI_AGENTIC=1
FINAI_AI_EXTERNAL=0
FINAI_PREPARE_MASKED=1
FINAI_AI_MODE=sample
FINAI_SEED_DEMO=0
FINAI_SEED_DEMO_CASES=0
FINAI_SEED_SYNTHETIC=0
FINAI_ORIGINAL_VIEW=0
HF_HUB_OFFLINE=1
OMP_NUM_THREADS=2
EOF
docker run --rm --env-file new.env -v "$HOME_DIR/src/worker/azure:/check:ro" kycbot-doc-worker python /check/preview_check.py
if [ -f worker.env ]; then cp worker.env previous.env; fi
mv new.env worker.env
sh "$HOME_DIR/src/worker/azure/run_reader.sh"
