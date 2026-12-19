#!/usr/bin/env bash
# A fresh platform instance needs the release's trust bundle before Docker starts.
set -euo pipefail
destination=${1:-/etc/pki/mimir-rds}
bundle="$(dirname "$0")/../../certs/us-east-1-bundle.pem"
mkdir -p "$destination"
temporary=$(mktemp "$destination/.ca.pem.XXXXXXXX")
trap 'rm -f "$temporary"' EXIT
install -m 0644 "$bundle" "$temporary"
openssl x509 -in "$temporary" -noout
mv -f "$temporary" "$destination/ca.pem"
