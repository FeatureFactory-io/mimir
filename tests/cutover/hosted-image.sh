#!/usr/bin/env bash
# Run the supplied candidate using its real hosted entrypoint against drill PG.
set -euo pipefail
: "${DRILL_APP_IMAGE:?}" "${DRILL_CONTAINER:?}" "${DRILL_CA:?}" "${DRILL_STAGE:?}"
container="${DRILL_CONTAINER}-web"
trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT
export DATABASE_URL="postgresql://stage:synthetic@127.0.0.1:5432/${DRILL_STAGE}?sslmode=verify-full&sslrootcert=/etc/pki/mimir-rds/ca.pem"
docker run --pull=never -d --name "$container" --network "container:$DRILL_CONTAINER" \
  --mount "type=bind,source=$DRILL_CA,target=/etc/pki/mimir-rds/ca.pem,readonly" \
  -e DATABASE_URL -e DJANGO_SETTINGS_MODULE=mimir.settings -e MIMIR_ENV=prod -e MIMIR_RELEASE_MODE=staging \
  -e MIMIR_STAGE_KEY=synthetic-stage-only -e DJANGO_SECRET_KEY=synthetic-signing-only \
  -e MIMIR_EXPECT_ROLE=stage -e "MIMIR_EXPECT_DB=$DRILL_STAGE" \
  -e AWS_EC2_METADATA_DISABLED=true -e MIMIR_GIT_REVISION=local-image-drill "$DRILL_APP_IMAGE" >/dev/null
for cycle in 1 2; do
  for _ in {1..60}; do
    if [[ $(docker inspect -f '{{.State.Running}}' "$container") != true ]]; then docker logs "$container" | tail -30; exit 1; fi
    if docker exec "$container" python -c 'import urllib.request; urllib.request.urlopen("http://localhost:8000/health/",timeout=1)' >/dev/null 2>&1; then break; fi
    sleep 1
  done
  docker exec "$container" python -m scripts.cutover.stage_smoke
  if [ "$cycle" = 1 ]; then docker restart "$container" >/dev/null; fi
done
echo "PASS: actual image hosted entrypoint, Gunicorn, real verified TLS to Postgres and cold restart"
