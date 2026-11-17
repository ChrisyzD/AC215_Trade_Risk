#!/usr/bin/env bash
# The processor's pipeline image in Artifact Registry: the Jev student's build_snapshot step on Vertex AI Pipelines
# (src/ml-workflow) runs it. us-central1, in the trade-risk-ml repository next to the training image.
#
# Usage: deploy/gcp.sh <command>
#   build    build the `pipeline` target of the committed tree and push $REPO:<commit> (never overwrites a tag;
#            refuses uncommitted changes to the image's files)
#   images   the pushed tags
# DRY_RUN=1 prints the commands that change GCP instead of running them.
# The pipeline runs the image of the commit that last changed the image's files (ml-workflow finds it by the same rule).

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # gcloud takes the default answer instead of asking

PROJECT=dulcet-record-511903-t2
REGION=us-central1
REPO=$REGION-docker.pkg.dev/$PROJECT/trade-risk-ml/data-processor
# What the image is built from (README.md is copied too, as package metadata only). The tag is the commit that last
# changed these files, so a docs-only commit needs no new image.
IMAGE_PATHS=(Dockerfile .dockerignore pyproject.toml uv.lock src experiments/layer1/manifest.json)

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

commit_tag() { git log -1 --format=%H -- "${IMAGE_PATHS[@]}" | cut -c1-7; }

image_exists() { gcloud artifacts docker images describe "$1" --project="$PROJECT" >/dev/null 2>&1; }

# Push with a throwaway Docker config whose only setting hands this registry's auth to gcloud:
# no `gcloud auth configure-docker`, nothing written to ~/.docker, no stored token.
push() {
  local host
  host=$(docker context inspect --format '{{.Endpoints.docker.Host}}')  # keep the current daemon
  DOCKER_CFG=$(mktemp -d)
  printf '{"credHelpers": {"%s": "gcloud"}}\n' "$REGION-docker.pkg.dev" > "$DOCKER_CFG/config.json"
  DOCKER_CONFIG=$DOCKER_CFG DOCKER_HOST=$host run docker push "$1"
}

build() {
  [[ -z $(git status --porcelain -- "${IMAGE_PATHS[@]}") ]] \
    || die "uncommitted changes in the image's files under $(pwd); commit first"
  local sha img
  sha=$(commit_tag)
  img=$REPO:$sha
  if image_exists "$img"; then echo "$img exists"; return; fi
  # The committed tree, not the working directory, so the image matches its tag
  CTX=$(mktemp -d)
  trap 'rm -rf "${CTX:-}" "${DOCKER_CFG:-}"' EXIT
  git archive HEAD . | tar -x -C "$CTX"
  run docker build --platform linux/amd64 --target pipeline --build-arg "GIT_SHA=$sha" \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" -t "$img" "$CTX"
  push "$img"
}

images() {
  gcloud artifacts docker images list "$REPO" --include-tags --project="$PROJECT" \
    --format='table(tags,createTime.date("%Y-%m-%d %H:%M"),metadata.imageSizeBytes)'
}

cd "$(dirname "$0")/.."
case "${1:-}" in
  build) build ;;
  images) images ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
