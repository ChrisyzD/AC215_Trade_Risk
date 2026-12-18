#!/usr/bin/env bash
# The app on Kubernetes: the API and the web app on the GKE Autopilot cluster `trade-risk` (us-east4).
#
# Usage: src/deployment/k8s/k8s.sh <command>
#   cluster        one time: enable GKE, create the Autopilot cluster, reserve the web app's address
#   serving        one time: the serving bucket the API mounts (the VM's live data, vm.sh publish), the verify
#                  bucket (Check a report's runs) and what the API's pods may do in GCP: read the first, read and
#                  write the second, call Vertex AI (Gemini, the tuned relevance model)
#   creds          point kubectl at the cluster (every other command does this itself)
#   build          build + push api-service and frontend-app tagged with the commit (from the committed tree;
#                  an image that already exists is reused, so a rerun deploys exactly what was tested)
#   deploy         apply base/ with the images of ${TAG:-<commit sha>}, wait for both rollouts
#   smoke          call the public URL: the web app, then the API through its /api proxy
#   scale <app> <n|auto>   pin api-service or frontend-app at n pods (its autoscaler's floor and ceiling), or give
#                  it back the range of the last deploy (auto); wait, and show the pods
#   load [minutes] [clients]   requests for the autoscalers to answer: a pod in the cluster asks the API, through
#                  the web app, for the duty cases' first page in parallel loops (default 15 minutes, 2 loops)
#   status         URL, deployments, autoscalers, pods with their nodes, and the image each deployment runs
#   logs [app]     recent logs of every pod of an app (default api-service)
#   ip             the public URL
#   undo           roll both deployments back to their previous revision (with BEFORE: only those changed since)
#   revisions      each deployment's current revision, as BEFORE takes it
# DRY_RUN=1 prints the commands that change GCP or the cluster instead of running them.
# Roll back to a commit: TAG=<older sha> src/deployment/k8s/k8s.sh deploy

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1

PROJECT=dulcet-record-511903-t2
REGION=us-east4
CLUSTER=trade-risk
NS=trade-risk
ADDRESS=trade-risk-gke-web
REGISTRY=$REGION-docker.pkg.dev/$PROJECT/trade-risk
APPS=(api-service frontend-app)
SERVING_BUCKET=$PROJECT-serving
VERIFY_BUCKET=$PROJECT-verify
VM_SA=trade-risk-vm@$PROJECT.iam.gserviceaccount.com
# How long a rollout may take. A new API pod takes 1.5 to 4 minutes to be ready (a node to add, the image, the
# week's grouping) and the autoscaler may run 4; with 6 minutes, the deploy of 2026-12-15 failed at 2 pods.
ROLLOUT_TIMEOUT=${ROLLOUT_TIMEOUT:-15m}

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(git -C "$HERE" rev-parse --show-toplevel)

# kubectl finds gke-gcloud-auth-plugin on PATH; gcloud installs it into its own bin/
SDK_BIN=$(gcloud info --format='value(installation.sdk_root)' 2>/dev/null)/bin
[[ -d $SDK_BIN ]] && PATH=$PATH:$SDK_BIN

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

commit_tag() { git -C "$ROOT" rev-parse --short=7 HEAD; }

image_exists() { gcloud artifacts docker images describe "$1" --project="$PROJECT" >/dev/null 2>&1; }

k() { kubectl --namespace="$NS" "$@"; }

creds() {
  gcloud container clusters get-credentials "$CLUSTER" --region="$REGION" --project="$PROJECT" >/dev/null
}

address() {
  gcloud compute addresses describe "$ADDRESS" --region="$REGION" --project="$PROJECT" --format='value(address)'
}

# From the Service, not the reserved address: the deployer may not read Compute Engine, and this is what serves
url() {
  local ip
  creds
  ip=$(k get service frontend-app -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null || true)
  [[ -n $ip ]] || die "frontend-app has no external IP yet (k8s.sh status)"
  echo "http://$ip"
}

cluster() {
  run gcloud services enable container.googleapis.com --project="$PROJECT"
  if ! gcloud container clusters describe "$CLUSTER" --region="$REGION" --project="$PROJECT" >/dev/null 2>&1; then
    # Autopilot: Google runs the nodes and bills the pods' requests; the cluster fee is within GKE's free tier
    run gcloud container clusters create-auto "$CLUSTER" --region="$REGION" --project="$PROJECT" \
      --release-channel=regular --labels=app=trade-risk
  fi
  if ! gcloud compute addresses describe "$ADDRESS" --region="$REGION" --project="$PROJECT" >/dev/null 2>&1; then
    run gcloud compute addresses create "$ADDRESS" --region="$REGION" --project="$PROJECT" \
      --description="Public IP of the web app on GKE ($CLUSTER cluster)"
  fi
  echo "web app address: $(address) (base/frontend.yaml loadBalancerIP must match)"
}

# The API's pods act in GCP as their Kubernetes service account (api-service in trade-risk), granted roles directly
# through Workload Identity Federation for GKE: no Google service account, no key.
serving() {
  local number pod
  number=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
  pod=principal://iam.googleapis.com/projects/$number/locations/global/workloadIdentityPools/$PROJECT.svc.id.goog/subject/ns/$NS/sa/api-service
  if ! gcloud storage buckets describe "gs://$SERVING_BUCKET" >/dev/null 2>&1; then
    run gcloud storage buckets create "gs://$SERVING_BUCKET" --project="$PROJECT" --location="$REGION" \
      --uniform-bucket-level-access --public-access-prevention
  fi
  # The VM writes it (vm.sh publish), the API's pods read it, nobody else is given anything
  run gcloud storage buckets add-iam-policy-binding "gs://$SERVING_BUCKET" \
    --member="serviceAccount:$VM_SA" --role=roles/storage.objectAdmin --condition=None
  run gcloud storage buckets add-iam-policy-binding "gs://$SERVING_BUCKET" \
    --member="$pod" --role=roles/storage.objectViewer --condition=None
  # Check a report's runs, shared by all the API's pods (base/api.yaml mounts it at /verify); only they use it
  if ! gcloud storage buckets describe "gs://$VERIFY_BUCKET" >/dev/null 2>&1; then
    run gcloud storage buckets create "gs://$VERIFY_BUCKET" --project="$PROJECT" --location="$REGION" \
      --uniform-bucket-level-access --public-access-prevention
  fi
  run gcloud storage buckets add-iam-policy-binding "gs://$VERIFY_BUCKET" \
    --member="$pod" --role=roles/storage.objectUser --condition=None
  # Gemini and the relevance endpoint; API_DAY_BUDGET_USD in base/api.yaml caps what each pod spends a day
  run gcloud projects add-iam-policy-binding "$PROJECT" --member="$pod" --role=roles/aiplatform.user --condition=None \
    --format=none
}

# Push with a throwaway Docker config whose only setting hands this registry's auth to gcloud (as api-service's
# deploy/gcp.sh does): nothing written to ~/.docker, no stored token.
push() {
  local host cfg
  host=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
  cfg=$(mktemp -d)
  printf '{"credHelpers": {"%s": "gcloud"}}\n' "$REGION-docker.pkg.dev" > "$cfg/config.json"
  DOCKER_CONFIG=$cfg DOCKER_HOST=$host run docker push "$1"
  rm -rf "$cfg"
}

build_one() {
  local app=$1 tag=$2 img ctx
  img=$REGISTRY/$app:$tag
  if image_exists "$img"; then echo "$img already pushed; reusing it"; return; fi
  [[ -z $(git -C "$ROOT" status --porcelain -- "src/$app") ]] || die "uncommitted changes under src/$app; commit first"
  # The committed tree, not the working directory, so the image matches its tag
  ctx=$(mktemp -d)
  git -C "$ROOT" archive HEAD "src/$app" | tar -x -C "$ctx"
  run docker build --platform linux/amd64 \
    --label "org.opencontainers.image.revision=$(git -C "$ROOT" rev-parse HEAD)" -t "$img" "$ctx/src/$app"
  rm -rf "$ctx"
  push "$img"
}

build() {
  [[ -z ${TAG:-} ]] || die "build always tags with the commit SHA; TAG is only for deploy"
  local tag app
  tag=$(commit_tag)
  for app in "${APPS[@]}"; do build_one "$app" "$tag"; done
}

# base/ with this commit's images, as an overlay in a temporary folder (base/ itself is never edited)
render() {
  local tag=$1 overlay
  overlay=$(mktemp -d)
  cp -R "$HERE/base" "$overlay/base"
  {
    echo "resources: [base]"
    echo "images:"
    for app in "${APPS[@]}"; do
      echo "  - {name: $app, newName: $REGISTRY/$app, newTag: \"$tag\"}"
    done
  } > "$overlay/kustomization.yaml"
  kubectl kustomize "$overlay"
  rm -rf "$overlay"
}

# base/ leaves the Deployments' replica count to the autoscalers (base/autoscaling.yaml). After an apply that set the
# field, `kubectl apply` reads its absence as "back to the default, 1", so the field is first dropped from the record
# of the last apply (the Kubernetes docs' way to move a Deployment to an autoscaler). Done once; then nothing to do.
forget_replicas() {
  local app last
  for app in "${APPS[@]}"; do
    last=$(k apply view-last-applied "deployment/$app" -o json 2>/dev/null) || continue   # no such deployment yet
    python3 -c 'import json, sys; sys.exit("replicas" not in json.load(sys.stdin).get("spec", {}))' <<<"$last" \
      || continue
    echo "deployment/$app: spec.replicas dropped from the last applied configuration; its autoscaler sets it"
    python3 -c 'import json, sys; c = json.load(sys.stdin); del c["spec"]["replicas"]; json.dump(c, sys.stdout)' \
      <<<"$last" | k apply set-last-applied -f -
  done
}

deploy() {
  local tag app
  tag=${TAG:-$(commit_tag)}
  for app in "${APPS[@]}"; do image_exists "$REGISTRY/$app:$tag" || die "$REGISTRY/$app:$tag not found; run build first"; done
  if [[ -n ${DRY_RUN:-} ]]; then render "$tag"; return; fi
  creds
  forget_replicas
  render "$tag" | kubectl apply -f -
  for app in "${APPS[@]}"; do
    # A rollout that never becomes ready fails the deploy; the previous pods keep serving (maxUnavailable: 0)
    k rollout status "deployment/$app" --timeout="$ROLLOUT_TIMEOUT"
  done
  # A new load balancer takes a minute or two to get its address
  local i
  for i in $(seq 40); do url >/dev/null 2>&1 && break; sleep 6; done
  echo "deployed commit $tag: $(url)"
}

# call PATH: print the curl command, then the start of the response; any HTTP error fails
call() {
  echo "\$ curl -sS '$URL$1'"
  # the whole body first, then its start: piped into head, a body over 400 bytes fails curl with a closed pipe
  local body
  body=$(curl -sS --fail-with-body --retry 10 --retry-all-errors --retry-delay 6 --max-time 20 "$URL$1")
  printf '%s\n\n' "${body:0:400}"
}

smoke() {
  URL=${URL:-$(url)}
  call /healthz
  call /
  call /api/health
  call /api/v2/meta
  call '/api/v2/measures?limit=1'
}

# An app's autoscaler (base/autoscaling.yaml) sets its pod count, so scaling by hand sets the autoscaler's range: n
# pins the app at n pods (floor and ceiling n) until `auto` gives back the range of the last deploy; a deploy does too.
# The autoscaler moves a count outside its range at its next check, within 15 seconds.
scale() {
  local app=${1:-} n=${2:-} i
  [[ " ${APPS[*]} " == *" $app "* && $n =~ ^([1-9][0-9]?|auto)$ ]] \
    || die "usage: k8s.sh scale <api-service|frontend-app> <replicas 1-99|auto>"
  creds
  if [[ $n == auto ]]; then
    # the autoscaler as the last deploy applied it
    if [[ -n ${DRY_RUN:-} ]]; then
      echo "+ kubectl --namespace=$NS apply view-last-applied hpa/$app -o json | kubectl --namespace=$NS apply -f -"
    else
      k apply view-last-applied "hpa/$app" -o json | k apply -f -
    fi
  else
    run k patch "hpa/$app" --type=merge -p "{\"spec\": {\"minReplicas\": $n, \"maxReplicas\": $n}}"
    if [[ -z ${DRY_RUN:-} ]]; then
      # the autoscaler, not this command, changes the Deployment: wait until it has, then for the new pods
      for i in $(seq 20); do
        [[ $(k get "deployment/$app" -o jsonpath='{.spec.replicas}') != "$n" ]] || break
        sleep 3
      done
      k rollout status "deployment/$app" --timeout="$ROLLOUT_TIMEOUT"
    fi
  fi
  k get "hpa/$app"
  k get pods -l "app=$app" -o wide
}

# Requests for the autoscalers: a pod in the namespace asks for the duty cases' first page as a visitor's browser
# would, through the web app's /api proxy (/v2/measures: no model call, about 50 ms of the API's CPU), in <clients>
# parallel loops for <minutes>, then is deleted. The API's autoscaler adds pods only after 10 minutes above its
# target, hence 15 by default; watch from another terminal with `k8s.sh status`. If interrupted, remove the pod:
# kubectl --namespace=trade-risk delete pod load-generator
load() {
  local minutes=${1:-15} clients=${2:-2}
  [[ $minutes =~ ^[1-9][0-9]?$ && $clients =~ ^[1-9][0-9]?$ ]] || die "usage: k8s.sh load [minutes 1-99] [clients 1-99]"
  creds
  [[ -n ${DRY_RUN:-} ]] || echo "load: $clients loops for $minutes minutes from $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  run k run load-generator --rm -i --restart=Never --image=busybox:1.37 --labels=app=load-generator --command -- \
    sh -c "end=\$((\$(date +%s) + $minutes * 60)); for c in \$(seq $clients); do (n=0; while [ \$(date +%s) -lt \$end ]; do wget -q -O /dev/null 'http://frontend-app/api/v2/measures?limit=50' && n=\$((n + 1)); done; echo \"loop \$c: \$n requests\") & done; wait"
  [[ -n ${DRY_RUN:-} ]] || echo "load: ended $(date -u +%Y-%m-%dT%H:%M:%SZ)"
}

status() {
  creds
  echo "url: $(url 2>&1)"
  echo
  k get deployments,services -o wide
  echo
  k get hpa
  echo
  k get pods -o wide
}

logs() {
  creds
  k logs -l "app=${1:-api-service}" --prefix --tail=30 --max-log-requests=20
}

# "app=revision" for each deployment that exists, on one line: what `undo` compares with (BEFORE)
revisions() {
  creds
  local app rev out=()
  for app in "${APPS[@]}"; do
    rev=$(k get "deployment/$app" --ignore-not-found \
      -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
    [[ -z $rev ]] || out+=("$app=$rev")
  done
  echo "${out[*]-}"
}

# With BEFORE (the output of `revisions` taken before a deploy), only a deployment whose revision changed since is
# rolled back: a deploy that changed nothing (the same commit again) must not go back to the commit before it.
rev_of() {   # rev_of "api-service=12 frontend-app=9" api-service -> 12
  local kv
  for kv in $1; do [[ $kv != "$2="* ]] || echo "${kv#*=}"; done
}

undo() {
  creds
  local app now b n changed=()
  if [[ -n ${BEFORE+set} ]]; then
    now=$(revisions)
    for app in "${APPS[@]}"; do
      b=$(rev_of "$BEFORE" "$app"); n=$(rev_of "$now" "$app")
      [[ -z $b || -z $n || $b == "$n" ]] || changed+=("$app")
    done
    [[ ${#changed[@]} -gt 0 ]] || { echo "no deployment changed revision (before: $BEFORE; now: $now); nothing to undo"; return; }
  else
    changed=("${APPS[@]}")
  fi
  for app in "${changed[@]}"; do run k rollout undo "deployment/$app"; done
  [[ -n ${DRY_RUN:-} ]] || for app in "${changed[@]}"; do
    k rollout status "deployment/$app" --timeout="$ROLLOUT_TIMEOUT"
  done
}

case "${1:-}" in
  cluster) cluster ;;
  serving) serving ;;
  creds) creds ;;
  build) build ;;
  deploy) deploy ;;
  smoke) smoke ;;
  scale) scale "${2:-}" "${3:-}" ;;
  load) load "${2:-}" "${3:-}" ;;
  status) status ;;
  logs) logs "${2:-}" ;;
  ip) url ;;
  undo) undo ;;
  revisions) revisions ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
