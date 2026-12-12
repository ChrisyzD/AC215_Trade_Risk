#!/usr/bin/env bash
# A Compute Engine VM that runs the whole docker compose pipeline (the cloud "virtual environment").
#
# Usage: src/deployment/vm/vm.sh <command>
#   create    enable Compute Engine, create the VM's service account (no roles) and the VM; Docker installs on boot
#   deploy    copy the committed tree to the VM (~/trade-risk), wait until Docker is ready
#   run       make run on the VM (builds the images there, runs the pipeline, saves the log under logs/)
#   ssh       open a shell on the VM
#   grant     give the VM's service account what the live app needs: read the collector's bucket, call Vertex AI
#   open      let the internet reach the web app on ports 80 and 443 (a firewall rule for this VM's tag only)
#   live      start the app and the live path on the VM (after deploy): http://<external IP>/
#   logs      the live path's last lines
#   publish   every 2 minutes, copy what the live path serves to the serving bucket, for the API on Kubernetes
#             (publish.sh, as the systemd timer trade-risk-publish); `publish off` removes the timer
#   events    set up the event pipeline (after deploy): build its images, install events-tick and its settings, show
#             `events-tick plan`; `events on` starts its timer (every 15 minutes), `events off` stops it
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
BUCKET=trade-risk-data  # the collector's
FIREWALL=trade-risk-web
SERVING_BUCKET=dulcet-record-511903-t2-serving  # read by the API on Kubernetes (src/deployment/k8s/k8s.sh serving)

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
  # data/ (collected batches, the layers' answers, the live stories) and logs/ are kept: they are what was paid for
  on_vm "mkdir -p $REMOTE_DIR && sudo find $REMOTE_DIR -mindepth 1 -maxdepth 1 ! -name data ! -name logs -exec rm -rf {} + \
    && tar -xzf $(basename "$tarball") -C $REMOTE_DIR \
    && echo $sha > $REMOTE_DIR/.git-sha && rm $(basename "$tarball") \
    && timeout 600 bash -c 'until sudo docker compose version >/dev/null 2>&1; do echo waiting for Docker; sleep 10; done'"
  rm -rf "$(dirname "$tarball")"
}

run_pipeline() { on_vm "cd $REMOTE_DIR && sudo make run GIT_SHA=\$(cat .git-sha)"; }

grant() {
  run gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --project="$PROJECT" \
    --member="serviceAccount:$SA" --role=roles/storage.objectViewer --condition=None
  run gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role=roles/aiplatform.user \
    --condition=None
}

open_web() {
  if ! gcloud compute firewall-rules describe "$FIREWALL" --project="$PROJECT" >/dev/null 2>&1; then
    run gcloud compute firewall-rules create "$FIREWALL" --project="$PROJECT" --network=default --direction=INGRESS \
      --allow=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 --target-tags="$FIREWALL"
  fi
  run gcloud compute instances add-tags "$VM" --project="$PROJECT" --zone="$ZONE" --tags="$FIREWALL"
}

# The app (API, web app behind HTTPS) and the live path. Credentials come from the metadata server (API_ASSUME_ADC); the
# live path copies the week's batches from the collector's bucket (LIVE_SOURCE). Spending stops at the limits in
# docker-compose.yml: LIVE_DAY_BUDGET_USD and LIVE_TOTAL_BUDGET_USD for news, API_DAY_BUDGET_USD for visitors' calls
live() {
  local ip host
  ip=$(gcloud compute instances describe "$VM" --project="$PROJECT" --zone="$ZONE" \
    --format='value(networkInterfaces[0].accessConfigs[0].natIP)')
  host=${SITE_HOST:-${ip//./-}.sslip.io}   # sslip.io answers <a-b-c-d>.sslip.io with a.b.c.d: a name without a domain
  on_vm "cd $REMOTE_DIR && sudo env GIT_SHA=\$(cat .git-sha) GOOGLE_CLOUD_PROJECT=$PROJECT API_ASSUME_ADC=1 WEB_PORT=3000 \
    SITE_HOST=$host LIVE_SOURCE=gs://$BUCKET/clean/gkg docker compose --profile app --profile live --profile tls up -d \
    --build api-service frontend-app processor-live official-live forecast-live web-tls \
    && sudo docker restart mlops-api-service && sleep 15 && sudo docker restart trade-risk-frontend-app"
  # the API mounts its source folder, which deploy replaced; nginx keeps a rebuilt API's old address: both restart
  echo "https://$host/"
}

# The VM's service account writes the serving bucket (k8s.sh serving grants it); nothing else changes on the VM
publish() {
  if [[ ${1:-} == off ]]; then
    on_vm "sudo systemctl disable --now trade-risk-publish.timer; sudo rm -f /etc/systemd/system/trade-risk-publish.* \
      /usr/local/bin/trade-risk-publish && sudo systemctl daemon-reload"
    return
  fi
  run gcloud compute scp publish.sh "$VM:~/trade-risk-publish" --project="$PROJECT" --zone="$ZONE"
  on_vm "sudo install -m 755 ~/trade-risk-publish /usr/local/bin/trade-risk-publish && rm ~/trade-risk-publish \
    && printf '%s\n' '[Unit]' 'Description=Copy the live app data to gs://$SERVING_BUCKET' 'After=docker.service' \
      '[Service]' 'Type=oneshot' 'ExecStart=/usr/local/bin/trade-risk-publish $SERVING_BUCKET' \
      | sudo tee /etc/systemd/system/trade-risk-publish.service >/dev/null \
    && printf '%s\n' '[Unit]' 'Description=Publish the live app data every 2 minutes' \
      '[Timer]' 'OnBootSec=2min' 'OnUnitActiveSec=2min' '[Install]' 'WantedBy=timers.target' \
      | sudo tee /etc/systemd/system/trade-risk-publish.timer >/dev/null \
    && sudo systemctl daemon-reload && sudo systemctl enable --now trade-risk-publish.timer \
    && sudo systemctl start trade-risk-publish.service && sudo journalctl -u trade-risk-publish -n 5 --no-pager"
}

# The event pipeline (src/event-pipeline): events-tick groups the live path's news into events in data/grouping, which
# publish copies to the serving bucket. Its settings are /etc/default/events-tick, installed from events-tick.defaults the
# first time and then kept (nothing paid runs until EVENTS_LIVE=1 there). The BGE model is read from
# data/models/hf_cache (deploy keeps data/); the clustering container has no network, so it is copied there by hand.
events() {
  case ${1:-} in
    on) on_vm "sudo systemctl enable --now events-tick.timer && systemctl list-timers events-tick.timer --no-pager"
      return ;;
    off) on_vm "sudo systemctl disable --now events-tick.timer"; return ;;
    '') ;;
    *) die "usage: vm.sh events [on|off]" ;;
  esac
  on_vm "cd $REMOTE_DIR && v=src/deployment/vm \
    && sudo env GIT_SHA=\$(cat .git-sha) docker compose --profile events build event-extractor event-clustering \
    && sudo ln -sfn \$PWD/\$v/events-tick.sh /usr/local/bin/events-tick \
    && sudo cp \$v/events-tick.service \$v/events-tick.timer /etc/systemd/system/ && sudo systemctl daemon-reload \
    && { [ -f /etc/default/events-tick ] || sudo install -m 644 \$v/events-tick.defaults /etc/default/events-tick; } \
    && { [ -d data/models/hf_cache/hub ] || echo 'no BGE model in data/models/hf_cache: copy it there before a tick'; } \
    && sudo events-tick plan"
}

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
  grant) grant ;;
  open) open_web ;;
  live) live ;;
  publish) publish "${2:-}" ;;
  events) events "${2:-}" ;;
  logs) on_vm "sudo docker logs --tail ${LINES_N:-30} trade-risk-processor-live" ;;
  status) status ;;
  stop) run gcloud compute instances stop "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  start) run gcloud compute instances start "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  delete) run gcloud compute instances delete "$VM" --project="$PROJECT" --zone="$ZONE" ;;
  *) sed -n '2,/^$/p' "$0"; exit 2 ;;
esac
