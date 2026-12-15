#!/usr/bin/env bash
# Prepare a multi-platform dependency image and emit its immutable reference to CI.
set -euo pipefail

case "${1:?expected web or facade}" in
  web) recipe=Dockerfile; requirements=requirements.txt ;;
  facade) recipe=Dockerfile.mcp; requirements=requirements-facade.txt ;;
  *) echo "Unsupported image: $1" >&2; exit 2 ;;
esac

repository="ghcr.io/${GITHUB_REPOSITORY,,}-$1-dependencies"
platforms=linux/amd64,linux/arm64
upstream=$(sed -n 's/^ARG PYTHON_BASE=//p' "$recipe")
manifest_digest() {
  docker buildx imagetools inspect "$1" --format '{{json .Manifest}}' |
    jq -er '.digest | select(test("^sha256:[0-9a-f]{64}$"))'
}
python_image="$upstream@$(manifest_digest "$upstream")"
# Include only inputs consumed by the dependency stage so app edits reuse it.
fingerprint=$(
  {
    echo "$python_image"
    echo "$platforms"
    sed '/^FROM ${DEPENDENCY_BASE}$/,$d' "$recipe"
    sha256sum "$requirements"
  } | sha256sum | cut -d' ' -f1
)
tag="$repository:$fingerprint"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
if digest=$(manifest_digest "$tag" 2>"$scratch/lookup-error"); then
  echo "Reusing $tag"
elif grep -Eiq 'not found|manifest_unknown|manifest unknown|name unknown' "$scratch/lookup-error"; then
  echo "Building $tag"
  docker buildx build --platform "$platforms" --file "$recipe" --target local-dependencies \
    --build-arg "PYTHON_BASE=$python_image" --tag "$tag" --push \
    --metadata-file "$scratch/build.json" .
  digest=$(jq -er '."containerimage.digest" | select(test("^sha256:[0-9a-f]{64}$"))' "$scratch/build.json")
else
  cat "$scratch/lookup-error" >&2
  exit 1
fi
echo "$1=$repository@$digest" >> "${GITHUB_OUTPUT:?}"
