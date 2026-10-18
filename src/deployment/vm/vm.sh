#!/usr/bin/env bash
# A Compute Engine VM that runs the whole docker compose pipeline (the cloud "virtual environment").
#
# Usage: src/deployment/vm/vm.sh <command>
#   create    enable Compute Engine, create the VM's service account (no roles) and the VM; Docker installs on boot
#   deploy    copy the committed tree to the VM (~/trade-risk), wait until Docker is ready
#   run       make run on the VM (builds the images there, runs the pipeline, saves the log under logs/)
#   ssh       open a shell on the VM
#   status    VM state and the containers on it
#   stop      stop the VM (disk and data kept; no compute charges while stopped)
#   start     start it again
#   delete    delete the VM and its disk
# DRY_RUN=1 prints the commands that change GCP instead of running them.

set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1

PROJECT=dulcet-record-511903-t2
ZONE=us-east4-a  # same region as gs://trade-risk-data and the collector's Cloud Run Job
VM=trade-risk-vm
MACHINE=${MACHINE:-e2-standard-2}  # 2 vCPU / 8 GB; the pipeline peaks under 1 GB, image builds need the rest
SA=trade-risk-vm@$PROJECT.iam.gserviceaccount.com
REMOTE_DIR=trade-risk

run() {
  if [[ -n ${DRY_RUN:-} ]]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}

die() { echo "$*" >&2; exit 1; }

on_vm() { run gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --command="$1"; }

create() {
  run gcloud services enable compute.googleapis.com --project="$PROJECT"
  if ! gcloud iam service-accounts describe "$SA" --project="$PROJECT" >/dev/null 2>&1; then
    # No roles: the pipeline only reads public GDELT data and writes to the VM's disk. Containers that later need
    # GCP get this identity from the metadata server (ADC), so no key file ever lands on the VM.
    run gcloud iam service-accounts create "${SA%%@*}" --project="$PROJECT" --display-name="Trade Risk pipeline VM"
  fi
  run gcloud compute instances create "$VM" --project="$PROJECT" --zone="$ZONE" \
    --machine-type="$MACHINE" --image-family=debian-12 --image-project=debian-cloud \
    --boot-disk-size=30GB --boot-disk-type=pd-balanced \
    --service-account="$SA" --scopes=cloud-platform \
    --metadata-from-file=startup-script=startup.sh --labels=app=trade-risk
}

deploy() {
  [[ -z $(git status --porcelain) ]] || die "uncommitted changes; commit first (the VM gets the committed tree)"
  local sha tarball
  sha=$(git rev-parse --short=7 HEAD)
  tarball=$(mktemp -d)/trade-risk-$sha.tar.gz
  git -C "$(git rev-parse --show-toplevel)" archive --format=tar.gz -o "$tarball" HEAD
  run gcloud compute scp "$tarball" "$VM:~/" --project="$PROJECT" --zone="$ZONE"
  # The tarball has no .git, so the commit is stored next to the code for `run`
  on_vm "rm -rf $REMOTE_DIR && mkdir $REMOTE_DIR && tar -xzf $(basename "$tarball") -C $REMOTE_DIR \
    && echo $sha > $REMOTE_DIR/.git-sha && rm $(basename "$tarball") \
    && timeout 600 bash -c 'until sudo docker compose version >/dev/null 2>&1; do echo waiting for Docker; sleep 10; done'"
  rm -rf "$(dirname "$tarball")"
}

run_pipeline() { on_vm "cd $REMOTE_DIR && sudo make run GIT_SHA=\$(cat .git-sha)"; }

status() {
  gcloud compute instances describe "$VM" --project="$PROJECT" --zone="$ZONE" \
    --format='table(name,status,machineType.basename(),networkInterfaces[0].accessConfigs[0].natIP)'
  on_vm "cd $REMOTE_DIR 2>/dev/null && sudo docker compose ps -a && cat .git-sha || echo 'not deployed yet'"
}

cd "$(dirname "$0")"
case "${1:-}" in
  create) create ;;
  deploy) deploy ;;
  run) run_pipeline ;;
  ssh) run gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  status) status ;;
  stop) run gcloud compute instances stop "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  start) run gcloud compute instances start "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  delete) run gcloud compute instances delete "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
