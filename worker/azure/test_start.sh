#!/bin/sh
# Checks start_on_vm.sh with the built image and made-up keys: they decrypt, are refused, and nothing is left behind.
set -eu
d=$(mktemp -d); export KYCBOT_HOME="$d"
ln -s "$PWD" "$d/src"
openssl genrsa -out "$d/key.pem" 4096 2>/dev/null
openssl rsa -in "$d/key.pem" -pubout -out "$d/pub.pem" 2>/dev/null
lock() { printf %s "$1" | openssl pkeyutl -encrypt -pubin -inkey "$d/pub.pem" -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 | base64 -w0; }
try() {
  if out=$(sh worker/azure/start_on_vm.sh "$(lock "$1")" "$(lock not-a-real-key)" 2>&1); then echo "started with made-up keys"; exit 1; fi
  echo "$out"; echo "$out" | grep -q "$2"
  ! echo "$out" | grep -q made-up-password
  test ! -e "$d/new.env"; test ! -e "$d/worker.env"
  test -z "$(docker ps -aq --filter name=kycbot-worker)"
}
try "postgresql://postgres.xxxxxxxxxxxxxxxxxxxx:made-up-password@aws-1-ap-south-1.pooler.supabase.com:6543/postgres" "not for kycbot-expo-preview"
echo "start script: ok"
