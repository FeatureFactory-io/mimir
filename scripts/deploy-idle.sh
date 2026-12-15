#!/usr/bin/env bash
# Stage an immutable candidate on an isolated copy of the serving database.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m scripts.cutover stage
