#!/usr/bin/env bash
# Deploy the collector to the existing Cloud Run Job and run it every 15 min with Cloud Scheduler.
#
# Usage (from src/data-collector):  deploy/gcp.sh <command>
#   build            build + push the image for the current commit (tag = short git SHA; never overwrites a tag)
#   update-job       point the Cloud Run Job at that image; CPU, memory, timeout, retries, SA, env are unchanged
#   execute          run the job once with its default command (collect --ts latest) and wait
#   scheduler        enable the API, create the invoker SA, grant it run.invoker on the job only,
#                    and create the Scheduler job PAUSED
#   resume | pause   resume / pause the Scheduler job
#   rollback         pause the Scheduler job and point the Cloud Run Job at $ROLLBACK_IMAGE (GCS data is untouched)
#   status           read-only: job image, recent executions, Scheduler state, newest Parquet files
#
# DRY_RUN=1 prints every command that would change GCP instead of running it (read-only checks still run).
# TAG=<tag> selects an existing image for update-job instead of the current commit.
set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # never answer gcloud prompts (e.g. "enable this API?") implicitly

PROJECT=${PROJECT:-dulcet-record-511903-t2}
REGION=${REGION:-us-east4}
JOB=${JOB:-trade-risk-collector}
BUCKET=${BUCKET:-trade-risk-data}
REPO=$REGION-docker.pkg.dev/$PROJECT/trade-risk/data-collector
SCHEDULER_JOB=${SCHEDULER_JOB:-trade-risk-collector-every-15m}
SCHEDULER_SA=trade-risk-scheduler@$PROJECT.iam.gserviceaccount.com
SCHEDULE="*/15 * * * *"
TIME_ZONE=Etc/UTC
ROLLBACK_IMAGE=${ROLLBACK_IMAGE:-$REPO:gcs-test-1}

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

image() { echo "$REPO:${TAG:-$(git rev-parse --short=7 HEAD)}"; }

job_image() {
  gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" \
    --format='value(spec.template.spec.template.spec.containers[0].image)'
}

build() {
  [[ -z $(git status --porcelain -- .) ]] || { echo "uncommitted changes under $(pwd); commit first" >&2; exit 1; }
  local img sha ctx
  img=$(image); sha=$(git rev-parse HEAD)
  if gcloud artifacts docker images describe "$img" --project="$PROJECT" >/dev/null 2>&1; then
    echo "$img already exists; not overwriting it" >&2; exit 1
  fi
  # Build from the committed tree, not the working directory, so the image matches the tag exactly
  ctx=$(mktemp -d)
  git archive HEAD . | tar -x -C "$ctx"
  run docker build --platform linux/amd64 --label "org.opencontainers.image.revision=$sha" -t "$img" "$ctx"
  rm -rf "$ctx"
  run docker push "$img"
}

update_job() {
  local img
  img=$(image)
  gcloud artifacts docker images describe "$img" --project="$PROJECT" >/dev/null \
    || { echo "$img not found in Artifact Registry; run build first" >&2; exit 1; }
  echo "current image: $(job_image)  (keep it for rollback)"
  run gcloud run jobs update "$JOB" --project="$PROJECT" --region="$REGION" --image="$img"
}

execute() {
  run gcloud run jobs execute "$JOB" --project="$PROJECT" --region="$REGION" --wait
}

scheduler() {
  if [[ $(job_image) == *:gcs-test-1 ]]; then
    echo "$JOB still runs gcs-test-1 (built before PR #2); run update-job first" >&2; exit 1
  fi
  run gcloud services enable cloudscheduler.googleapis.com --project="$PROJECT"
  if ! gcloud iam service-accounts describe "$SCHEDULER_SA" --project="$PROJECT" >/dev/null 2>&1; then
    run gcloud iam service-accounts create "${SCHEDULER_SA%%@*}" --project="$PROJECT" \
      --display-name="Cloud Scheduler invoker for $JOB"
  fi
  # run.invoker on this one job only: run.jobs.run, no storage access, no overrides
  run gcloud run jobs add-iam-policy-binding "$JOB" --project="$PROJECT" --region="$REGION" \
    --member="serviceAccount:$SCHEDULER_SA" --role=roles/run.invoker
  # An empty POST body runs the job's own command (collect --ts latest), with no per-execution overrides
  run gcloud scheduler jobs create http "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION" \
    --schedule="$SCHEDULE" --time-zone="$TIME_ZONE" \
    --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$JOB:run" \
    --http-method=POST \
    --oauth-service-account-email="$SCHEDULER_SA" \
    --oauth-token-scope=https://www.googleapis.com/auth/cloud-platform \
    --max-retry-attempts=0 --attempt-deadline=60s \
    --description="Run Cloud Run Job $JOB (collect --ts latest) every 15 min"
  # Paused until the scheduled path has been validated; start it with: deploy/gcp.sh resume
  run gcloud scheduler jobs pause "$SCHEDULER_JOB" --project="$PROJECT" --location="$REGION"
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
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
