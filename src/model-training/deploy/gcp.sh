#!/usr/bin/env bash
# The Jev student's training image in Artifact Registry (us-central1, where the Spot T4 quota is).
#
# Usage: deploy/gcp.sh <command>
#   repo     create the Docker repository trade-risk-ml once (nothing happens if it exists)
#   build    build both targets of the committed tree, push $REPO:<commit>-cpu and $REPO:<commit>-gpu
#            (never overwrites a tag; refuses uncommitted changes to the image's files)
#   images   the pushed tags
# DRY_RUN=1 prints the commands that change GCP instead of running them.
# Jobs use the image of the commit that last changed the image's files: `student submit` refuses one without it.

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # gcloud takes the default answer instead of asking

PROJECT=dulcet-record-511903-t2
REGION=us-central1
REPO_NAME=trade-risk-ml
REPO=$REGION-docker.pkg.dev/$PROJECT/$REPO_NAME/student-train
# What the image is built from (README.md is copied too, as package metadata only). The image's tag is the commit
# that last changed these files, so a docs-only commit needs no new image; vertex.py finds images by the same rule.
IMAGE_PATHS=(Dockerfile .dockerignore pyproject.toml uv.lock src)

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

commit_tag() { git log -1 --format=%H -- "${IMAGE_PATHS[@]}" | cut -c1-7; }

image_exists() { gcloud artifacts docker images describe "$1" --project="$PROJECT" >/dev/null 2>&1; }

repo() {
  if gcloud artifacts repositories describe "$REPO_NAME" --location="$REGION" --project="$PROJECT" >/dev/null 2>&1; then
    echo "$REPO_NAME exists in $REGION"
    return
  fi
  run gcloud artifacts repositories create "$REPO_NAME" --repository-format=docker --location="$REGION" \
    --project="$PROJECT" --description="Trade Risk ML images: the Jev student's training image" \
    --labels=app=trade-risk,component=ml
}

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
  local sha
  sha=$(commit_tag)
  # The committed tree, not the working directory, so the image matches its tag
  CTX=$(mktemp -d)
  trap 'rm -rf "${CTX:-}" "${DOCKER_CFG:-}"' EXIT
  git archive HEAD . | tar -x -C "$CTX"
  for target in cpu gpu; do
    local img=$REPO:$sha-$target
    if image_exists "$img"; then echo "$img exists"; continue; fi
    run docker build --platform linux/amd64 --target "$target" --build-arg "GIT_SHA=$sha" \
      --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" -t "$img" "$CTX"
    push "$img"
  done
}

images() {
  gcloud artifacts docker images list "$REPO" --include-tags --project="$PROJECT" \
    --format='table(tags,createTime.date("%Y-%m-%d %H:%M"),metadata.imageSizeBytes)'
}

cd "$(dirname "$0")/.."
case "${1:-}" in
  repo) repo ;;
  build) build ;;
  images) images ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
