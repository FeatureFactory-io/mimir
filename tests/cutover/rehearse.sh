#!/usr/bin/env bash
# Own a disposable PostgreSQL 16 cluster and use its matching dump/restore binaries.
set -euo pipefail
cd "$(dirname "$0")/../.."
scratch=$(mktemp -d)
name="mimir-cutover-drill-$(date +%s)-$$"
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$scratch"' EXIT
docker run --pull=never --rm -d --name "$name" -e POSTGRES_PASSWORD=synthetic -p 127.0.0.1::5432 -v "$scratch:$scratch" postgres:16 >/dev/null
for i in {1..60}; do docker exec "$name" pg_isready -U postgres >/dev/null && break; sleep 1; done
port=$(docker port "$name" 5432/tcp | head -1 | cut -d: -f2)
[[ "$port" =~ ^[0-9]+$ ]]
export DRILL_PORT="$port" DRILL_CONTAINER="$name" TMPDIR="$scratch" PYTHONPATH="$PWD"
for name_bin in pg_dump pg_restore; do
cat > "$scratch/$name_bin" <<'SH'
#!/usr/bin/env bash
exec docker exec -i -e PGHOST=127.0.0.1 -e PGPORT=5432 -e PGDATABASE -e PGUSER -e PGPASSWORD "$DRILL_CONTAINER" "$(basename "$0")" "$@"
SH
chmod +x "$scratch/$name_bin"
done
export PATH="$scratch:$PATH"
"${PYTHON:-python3}" tests/cutover/rehearse.py
