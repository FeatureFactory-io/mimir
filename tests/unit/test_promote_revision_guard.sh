#!/usr/bin/env bash
# Exercise the real manual entrypoint without granting it AWS/DB credentials.
set -euo pipefail
cd "$(dirname "$0")/../.."
bin=$(mktemp -d)
trap 'rm -rf "$bin"' EXIT
cat > "$bin/python3" <<'SH'
#!/usr/bin/env bash
[[ "$*" == "-m scripts.cutover promote" && "$VERSION_LABEL" == 'v-approved-r41' ]]
SH
chmod +x "$bin/python3"
export PATH="$bin:$PATH"
unset EXPECTED_REVISION VERSION_LABEL CUTOVER_ACTION
if bash scripts/promote-prod.sh 2>/dev/null; then exit 1; fi
EXPECTED_REVISION=v-approved-r41 bash scripts/promote-prod.sh
if VERSION_LABEL=v-approved-r41 CUTOVER_ACTION=swap bash scripts/promote-prod.sh 2>/dev/null; then exit 1; fi
echo "PASS: empty label and unknown action rejected; exact label forwarded to guarded controller"
