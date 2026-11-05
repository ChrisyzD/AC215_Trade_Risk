#!/usr/bin/env bash
# Deploy the collector to the Cloud Run Job and run it every 15 min with Cloud Scheduler.
#
# Usage: deploy/gcp.sh <command>
#   build          build + push $REPO:<commit sha> from the committed tree (never overwrites a tag)
#   update-job     point the job at $REPO:${TAG:-<commit sha>}; nothing else changes
#   execute        run the job once (collect --ts latest) and wait
#   scheduler      enable the API, create the invoker SA and its IAM binding, create the Scheduler job paused
#   pause|resume   pause / resume the Scheduler job
#   rollback       pause the Scheduler job, point the job at $ROLLBACK_IMAGE (default gcs-test-1)
#   status         job image, recent executions, Scheduler state, newest Parquet files
# DRY_RUN=1 prints the commands that change GCP instead of running them.

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # gcloud takes the default answer (e.g. no to "enable API?")

PROJECT=dulcet-record-511903-t2
REGION=us-east4
JOB=trade-risk-collector
BUCKET=trade-risk-data
REPO=$REGION-docker.pkg.dev/$PROJECT/trade-risk/data-collector
SCHEDULER_JOB=trade-risk-collector-every-15m
SCHEDULER_SA=trade-risk-scheduler@$PROJECT.iam.gserviceaccount.com
ROLLBACK_IMAGE=${ROLLBACK_IMAGE:-$REPO:gcs-test-1}

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

commit_tag() { git rev-parse --short=7 HEAD; }

image_exists() { gcloud artifacts docker images describe "$1" --project="$PROJECT" >/dev/null 2>&1; }

job_image() {
  gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" \
    --format='value(spec.template.spec.template.spec.containers[0].image)'
}

build() {
  [[ -z ${TAG:-} ]] || die "build always tags with the commit SHA; TAG is only for update-job"
  [[ -z $(git status --porcelain -- .) ]] || die "uncommitted changes under $(pwd); commit first"
  local img ctx
  img=$REPO:$(commit_tag)
  if image_exists "$img"; then die "$img already exists"; fi
  # The committed tree, not the working directory, so the image matches its tag
  ctx=$(mktemp -d)
  git archive HEAD . | tar -x -C "$ctx"
  # --target prod: the Cloud Run image, whatever the order of the Dockerfile's stages (dev would run bash and exit 0)
  run docker build --platform linux/amd64 --target prod \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" -t "$img" "$ctx"
  rm -rf "$ctx"
  run docker push "$img"
}

update_job() {
  local img=$REPO:${TAG:-$(commit_tag)}
  image_exists "$img" || die "$img not found; run build first"
  echo "current image: $(job_image)"
  run gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --image="$img"
}

execute() {
  run gcloud run jobs execute "$JOB" --project="$PROJECT" --region="$REGION" --wait
}

scheduler() {
  local current
  current=$(job_image)
  [[ $current != *:gcs-test-1 ]] || die "$JOB still runs gcs-test-1 (before PR #2); run update-job first"
  run gcloud services enable cloudscheduler.googleapis.com --project="$PROJECT"
  if ! gcloud iam service-accounts describe "$SCHEDULER_SA" --project="$PROJECT" >/dev/null 2>&1; then
    run gcloud iam service-accounts create "${SCHEDULER_SA%%@*}" --project="$PROJECT" \
      --display-name="Cloud Scheduler invoker for $JOB"
  fi
  # Invoke this one job only: no storage access, no overrides
  run gcloud run jobs add-iam-policy-binding "$JOB" --project="$PROJECT" --region="$REGION" \
    --member="serviceAccount:$SCHEDULER_SA" --role=roles/run.invoker
  # Empty body: the job runs its own command, collect --ts latest
  run gcloud scheduler jobs create http "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION" \
    --schedule="*/15 * * * *" --time-zone=Etc/UTC \
    --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$JOB:run" \
    --http-method=POST \
    --oauth-service-account-email="$SCHEDULER_SA" \
    --oauth-token-scope=https://www.googleapis.com/auth/cloud-platform \
    --max-retry-attempts=0 --attempt-deadline=60s \
    --description="Run $JOB (collect --ts latest) every 15 min"
  pause  # until a manual run checks out; then: deploy/gcp.sh resume
}

pause() { run gcloud scheduler jobs pause "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION"; }
resume() { run gcloud scheduler jobs resume "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION"; }

rollback() {
  if gcloud scheduler jobs describe "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION" >/dev/null 2>&1; then
    pause
  fi
  echo "current image: $(job_image)"
  run gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --image="$ROLLBACK_IMAGE"
}

status() {
  echo "job image: $(job_image)"
  gcloud run jobs executions list --job="$JOB" --project="$PROJECT" --region="$REGION" --limit=8
  gcloud scheduler jobs describe "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION" \
    --format='table(state,schedule,timeZone,lastAttemptTime,status.code)' 2>/dev/null \
    || echo "scheduler job $SCHEDULER_JOB: not found"
  echo "newest Parquet files (UTC $(date -u +%Y%m%d)):"
  gcloud storage ls "gs://$BUCKET/clean/gkg/$(date -u +%Y%m%d)*.parquet" 2>/dev/null | tail -4 || echo "  none today"
}

cd "$(dirname "$0")/.."
case "${1:-}" in
  build) build ;;
  update-job) update_job ;;
  execute) execute ;;
  scheduler) scheduler ;;
  pause) pause ;;
  resume) resume ;;
  rollback) rollback ;;
  status) status ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
