#!/bin/sh
# Runs on the machine as root. $1 and $2 are the two keys, encrypted for this machine's own private key.
# Refuses unless both open kycbot-expo-preview; a refused key is not kept.
set -eu
umask 077
HOME_DIR="${KYCBOT_HOME:-/opt/kycbot}"
cd "$HOME_DIR"
open_box() { printf %s "$1" | base64 -d | openssl pkeyutl -decrypt -inkey key.pem -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256; }
db=$(open_box "$1"); key=$(open_box "$2")
trap 'rm -f new.env' EXIT
cat > new.env <<EOF
SUPABASE_URL=https://duupnlwjavjvofjsjqki.supabase.co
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
mv new.env worker.env
sh "$HOME_DIR/src/worker/azure/run_reader.sh"
