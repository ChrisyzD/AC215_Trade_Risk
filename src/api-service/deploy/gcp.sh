#!/usr/bin/env bash
# Deploy the API to Cloud Run.
#
# Usage: deploy/gcp.sh <command>
#   build          build + push $REPO:<commit sha> from the committed tree (never overwrites a tag)
#   deploy         deploy $REPO:${TAG:-<commit sha>} and send all traffic to it; the first deploy creates the service,
#                  private, and its account
#   public         let anyone on the internet call the service (allUsers gets roles/run.invoker)
#   private        undo public; accounts granted one by one keep their access
#   grant <email>  let one Google account call the service
#   status         URL, who may call it, latest revision and its image, recent revisions
#   smoke          call the deployed API with curl and print each command and its response
#   logs           recent request and application logs (FRESHNESS=1h, LIMIT=30; ERRORS=1: errors and 5xx only)
# DRY_RUN=1 prints the commands that change GCP instead of running them.
# A deploy never changes who may call the service. Roll back: TAG=<older sha> deploy/gcp.sh deploy

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # gcloud takes the default answer instead of asking

PROJECT=dulcet-record-511903-t2
REGION=us-east4
SERVICE=trade-risk-api
REPO=$REGION-docker.pkg.dev/$PROJECT/trade-risk/api-service
SA=trade-risk-api@$PROJECT.iam.gserviceaccount.com
# What the Dockerfile copies, minus README.md (package metadata only), so a docs edit does not block a build
IMAGE_PATHS=(Dockerfile .dockerignore pyproject.toml uv.lock src seed)

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

commit_tag() { git rev-parse --short=7 HEAD; }

image_exists() { gcloud artifacts docker images describe "$1" --project="$PROJECT" >/dev/null 2>&1; }

service_exists() { gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" >/dev/null 2>&1; }

# The stable URL, https://<service>-<project number>.<region>.run.app (status.url is the older random form)
service_url() {
  gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --format='value(metadata.annotations."run.googleapis.com/urls")' | tr -d '[]" ' | cut -d, -f1
}

is_public() {
  gcloud run services get-iam-policy "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --flatten=bindings --filter='bindings.role=roles/run.invoker AND bindings.members=allUsers' \
    --format='value(bindings.role)' 2>/dev/null | grep -q .
}

build() {
  [[ -z ${TAG:-} ]] || die "build always tags with the commit SHA; TAG is only for deploy"
  [[ -z $(git status --porcelain -- "${IMAGE_PATHS[@]}") ]] \
    || die "uncommitted changes in the image's files under $(pwd); commit first"
  local img
  img=$REPO:$(commit_tag)
  if image_exists "$img"; then die "$img already exists; deploy it with: deploy/gcp.sh deploy"; fi
  # The committed tree, not the working directory, so the image matches its tag
  CTX=$(mktemp -d)
  trap 'rm -rf "${CTX:-}" "${DOCKER_CFG:-}"' EXIT
  git archive HEAD . | tar -x -C "$CTX"
  run docker build --platform linux/amd64 \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" -t "$img" "$CTX"
  push "$img"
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

deploy() {
  local tag img access=""
  tag=${TAG:-$(commit_tag)}
  img=$REPO:$tag
  image_exists "$img" || die "$img not found; run build first"
  if ! gcloud iam service-accounts describe "$SA" --project="$PROJECT" >/dev/null 2>&1; then
    # Runtime identity with no roles: the API reads only the seed baked into the image
    run gcloud iam service-accounts create "${SA%%@*}" --project="$PROJECT" \
      --display-name="Cloud Run runtime for $SERVICE (no roles)"
  fi
  # A new service starts private. After that, deploy passes neither flag, so it never changes who may call it.
  service_exists || access=--no-allow-unauthenticated
  # At most one instance: profiles live in process memory, so a second instance would not see them.
  # Zero when idle, so it costs nothing between requests; a cold start begins with no profiles.
  run gcloud run deploy "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --image="$img" --service-account="$SA" \
    --port=8000 --cpu=1 --memory=512Mi --concurrency=80 --timeout=60 \
    --min-instances=0 --max-instances=1 \
    --labels="app=trade-risk,component=api,commit=$tag" \
    ${access:+"$access"}
  serve "$tag"
}

# Send all traffic to the newest revision of this commit, then check that it is the one serving.
# `gcloud run deploy` leaves traffic where it is when it was pinned to a revision (as a manual traffic split or a
# rollback does), so without this a deploy could create a revision that serves nothing. Revision tags keep their URLs.
serve() {
  local tag=$1 rev serving
  rev=$(gcloud run revisions list --service="$SERVICE" --project="$PROJECT" --region="$REGION" \
    --filter="metadata.labels.commit=$tag" --sort-by=~metadata.creationTimestamp --limit=1 \
    --format='value(metadata.name)')
  if [[ -n ${DRY_RUN:-} ]]; then rev=${rev:-<the new revision>}; fi
  [[ -n $rev ]] || die "no revision labelled commit=$tag"
  run gcloud run services update-traffic "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --to-revisions="$rev=100"
  [[ -z ${DRY_RUN:-} ]] || return 0
  serving=$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format=json \
    | python3 -c 'import json, sys; print(" ".join(t["revisionName"] for t in json.load(sys.stdin)["status"]["traffic"] if t.get("percent") == 100))')
  [[ $serving == "$rev" ]] || die "traffic goes to ${serving:-nothing}, not to $rev (commit $tag)"
  echo "serving: $rev (commit $tag), 100% of traffic"
}

public() {
  run gcloud run services add-iam-policy-binding "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --member=allUsers --role=roles/run.invoker
}

private() {
  run gcloud run services remove-iam-policy-binding "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --member=allUsers --role=roles/run.invoker
}

grant() {
  [[ -n ${1:-} ]] || die "usage: deploy/gcp.sh grant <google account email>"
  run gcloud run services add-iam-policy-binding "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --member="user:$1" --role=roles/run.invoker
}

status() {
  echo "url:      $(service_url)"
  echo "access:   $(is_public && echo 'public (allUsers)' || echo 'private (granted accounts only)')"
  gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --format='value(status.latestReadyRevisionName,spec.template.spec.containers[0].image)' \
    | awk -F'\t' '{print "revision: " $1; print "image:    " $2}'
  gcloud run revisions list --service="$SERVICE" --project="$PROJECT" --region="$REGION" --limit=5
}

pretty() { if command -v python3 >/dev/null; then python3 -m json.tool; else cat; fi; }

# call METHOD PATH [JSON body]: print the curl command, then the response.
# A private service gets your identity token; the printed command shows how, never the token.
call() {
  local method=$1 path=$2 body=${3:-}
  local args=(-sS --fail-with-body) shown="curl -sS"
  if [[ $method != GET ]]; then args+=(-X "$method"); shown="$shown -X $method"; fi
  if [[ -n ${TOKEN:-} ]]; then
    args+=(-H "Authorization: Bearer $TOKEN")
    shown="$shown -H \"Authorization: Bearer \$(gcloud auth print-identity-token)\""
  fi
  if [[ -n $body ]]; then
    args+=(-H 'Content-Type: application/json' -d "$body")
    shown="$shown -H 'Content-Type: application/json' -d '$body'"
  fi
  echo "\$ $shown '$URL$path'"
  curl "${args[@]}" "$URL$path" | pretty
  echo
}

smoke() {
  URL=${URL:-$(service_url)}
  [[ -n $URL ]] || die "$SERVICE not found; deploy it first"
  if is_public; then TOKEN=""; else TOKEN=$(gcloud auth print-identity-token); fi
  call GET /health
  call POST /profiles/parse '{"text": "We import flat-rolled steel from China, HS 7208"}'
  call GET '/events?implementer=GB&limit=1'
}

logs() {
  local filter="resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"$SERVICE\""
  [[ -z ${ERRORS:-} ]] || filter="$filter AND (severity>=ERROR OR httpRequest.status>=500)"
  gcloud logging read "$filter" --project="$PROJECT" --freshness="${FRESHNESS:-1h}" --limit="${LIMIT:-30}" \
    --format='table(timestamp.date("%Y-%m-%d %H:%M:%S"),severity,httpRequest.status,httpRequest.requestMethod,httpRequest.latency,httpRequest.requestUrl,textPayload)'
}

cd "$(dirname "$0")/.."
case "${1:-}" in
  build) build ;;
  deploy) deploy ;;
  public) public ;;
  private) private ;;
  grant) grant "${2:-}" ;;
  status) status ;;
  smoke) smoke ;;
  logs) logs ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
