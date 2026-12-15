#!/usr/bin/env bash
# Every operator route uses the same server-side journal and release lock.
set -euo pipefail
cd "$(dirname "$0")/.."
export VERSION_LABEL="${VERSION_LABEL:-${EXPECTED_REVISION:?Exact staged EB version label required}}"
case "${CUTOVER_ACTION:-promote}" in
  promote|abort|finish|reconcile|status) exec python3 -m scripts.cutover "${CUTOVER_ACTION:-promote}" ;;
  *) echo 'Unknown cutover action' >&2; exit 2 ;;
esac
