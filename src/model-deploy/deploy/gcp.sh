#!/usr/bin/env bash
# Deploy the Jev student API to Cloud Run, with the registered model baked into the image.
#
# Usage: deploy/gcp.sh <command>
#   build          build + push $REPO:<commit>-<model run> from the committed tree and the registered model
#                  (gs://trade-risk-ml/models/student/CURRENT.json, or RUN=<run id> for another registered run)
#   deploy         deploy $REPO:${TAG:-<the newest tag of this commit>}; the first deploy creates the service, private,
#                  and its runtime account (no roles)
#   public         let anyone on the internet call the service (allUsers gets roles/run.invoker)
#   private        undo public; accounts granted one by one keep their access
#   grant <email>  let one Google account call the service
#   status         URL, who may call it, latest revision and its image, recent revisions
#   smoke          call the deployed API with curl and print each command and its response
#   logs           recent logs (FRESHNESS=1h, LIMIT=30; ERRORS=1: errors and 5xx only; SCORES=1: scoring lines only)
# DRY_RUN=1 prints the commands that change GCP instead of running them.
# A deploy never changes who may call the service. Roll back: TAG=<older tag> deploy/gcp.sh deploy

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # gcloud takes the default answer instead of asking

PROJECT=dulcet-record-511903-t2
REGION=us-east4
SERVICE=trade-risk-student-api
REPO=$REGION-docker.pkg.dev/$PROJECT/trade-risk/student-api
SA=trade-risk-student-api@$PROJECT.iam.gserviceaccount.com
REGISTRY=gs://trade-risk-ml/models/student
# What the image is built from (the model comes from the registry, not the tree). The tag starts with the commit that
# last changed these files, so a docs-only commit needs no new image.
IMAGE_PATHS=(Dockerfile .dockerignore pyproject.toml uv.lock src)

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

commit_tag() { git log -1 --format=%H -- "${IMAGE_PATHS[@]}" | cut -c1-7; }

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

# The registered run to serve: RUN, else the registry's CURRENT.json
model_run() {
  if [[ -n ${RUN:-} ]]; then echo "$RUN"; return; fi
  gcloud storage cat "$REGISTRY/CURRENT.json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["run_id"])'
}

build() {
  [[ -z ${TAG:-} ]] || die "build always tags with the commit and the model run; TAG is only for deploy"
  [[ -z $(git status --porcelain -- "${IMAGE_PATHS[@]}") ]] \
    || die "uncommitted changes in the image's files under $(pwd); commit first"
  local run img
  run=$(model_run)
  img=$REPO:$(commit_tag)-$run
  if image_exists "$img"; then die "$img already exists; deploy it with: TAG=$(commit_tag)-$run deploy/gcp.sh deploy"; fi
  # The committed tree plus the registered bundle, so the image matches its tag
  CTX=$(mktemp -d)
  trap 'rm -rf "${CTX:-}" "${DOCKER_CFG:-}"' EXIT
  git archive HEAD . | tar -x -C "$CTX"
  mkdir -p "$CTX/model"
  run gcloud storage cp "$REGISTRY/runs/$run/bundle/*" "$CTX/model/"
  run gcloud storage cp "$REGISTRY/runs/$run/metrics_val.json" "$CTX/model/"
  run docker build --platform linux/amd64 \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" --label "trade-risk.model-run=$run" \
    -t "$img" "$CTX"
  push "$img"
  echo "built $img"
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

newest_tag() {
  gcloud artifacts docker tags list "$REPO" --project="$PROJECT" --format='value(tag)' 2>/dev/null \
    | sed 's#.*/##' | grep "^$(commit_tag)-" | sort | tail -1
}

deploy() {
  local tag img access=""
  tag=${TAG:-$(newest_tag)}
  [[ -n $tag ]] || die "no image of commit $(commit_tag); run build first"
  img=$REPO:$tag
  image_exists "$img" || die "$img not found; run build first"
  if ! gcloud iam service-accounts describe "$SA" --project="$PROJECT" >/dev/null 2>&1; then
    # Runtime identity with no roles: the model is baked into the image, the API reads nothing else
    run gcloud iam service-accounts create "${SA%%@*}" --project="$PROJECT" \
      --display-name="Cloud Run runtime for $SERVICE (no roles)"
  fi
  # A new service starts private. After that, deploy passes neither flag, so it never changes who may call it.
  service_exists || access=--no-allow-unauthenticated
  # Stateless, so more than one instance is fine; two at most bounds what public traffic can cost.
  run gcloud run deploy "$SERVICE" --project="$PROJECT" --region="$REGION" \
    --image="$img" --service-account="$SA" \
    --port=8080 --cpu=1 --memory=1Gi --concurrency=20 --timeout=60 \
    --min-instances=0 --max-instances=2 \
    --labels="app=trade-risk,component=student-api,commit=${tag%%-*}" \
    ${access:+"$access"}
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
  call GET /v1/model
  call POST /v1/score '{"title": "US raises tariffs on steel imports from China", "source": "reuters.com", "url": "https://www.reuters.com/markets/us-raises-tariffs-on-steel-imports-from-china-2026-11-12/", "locations": ["United States", "China"], "organizations": ["Commerce Department"]}'
  call POST /v1/score/batch '{"articles": [{"title": "Port strike halts container shipping in Rotterdam", "locations": ["Rotterdam, Netherlands"]}, {"title": "Local football club wins the cup"}]}'
}

logs() {
  local filter="resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"$SERVICE\""
  [[ -z ${ERRORS:-} ]] || filter="$filter AND (severity>=ERROR OR httpRequest.status>=500)"
  [[ -z ${SCORES:-} ]] || filter="$filter AND jsonPayload.event=\"score\""
  gcloud logging read "$filter" --project="$PROJECT" --freshness="${FRESHNESS:-1h}" --limit="${LIMIT:-30}" \
    --format='table(timestamp.date("%Y-%m-%d %H:%M:%S"),severity,httpRequest.status,httpRequest.latency,httpRequest.requestUrl,jsonPayload.event,jsonPayload.articles,jsonPayload.kept,jsonPayload.latency_ms,textPayload)'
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
