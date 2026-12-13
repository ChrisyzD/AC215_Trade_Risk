#!/usr/bin/env bash
# Runs on the VM as root, every 2 minutes (systemd timer trade-risk-publish; installed by `vm.sh publish`).
# Copies what the VM's live path writes to the serving bucket, where the API on Kubernetes reads it through a
# read-only Cloud Storage mount (src/deployment/k8s/base/api.yaml):
#   live/        the live news feed (processor-live)
#   official/    the official record: measures.json and manifest.json only (official-live; the raw documents stay)
#   forecasts/   the forecast log (forecast-live)
#   links/lines/ the stored links (forecast-live's linking step, docs/official-verification/PLAN_LINKS.md); the
#                job's own files beside them stay on the VM
#   grouping/    the event grouping (the event pipeline, events-tick): immutable revisions/<rev>/ folders (membership,
#                persistent event store) and the pointer CURRENT.json
# The API reloads the feed when live/LATEST.json changes, the record when official/manifest.json changes and the
# grouping when grouping/CURRENT.json changes, so those go up last, after the files they point to. Unchanged files are
# not uploaded again.
#
# Usage: publish.sh <bucket>

set -euo pipefail
BUCKET=${1:?usage: publish.sh <bucket>}

# The data folder of whichever deployment the VM's API serves (its /live mount), wherever on the VM it was deployed
live=$(docker inspect mlops-api-service \
  --format '{{range .Mounts}}{{if eq .Destination "/live"}}{{.Source}}{{end}}{{end}}' 2>/dev/null || true)
# Exit 1, so the unit shows as failed (systemctl status trade-risk-publish): the cluster is serving an old copy
[[ -n $live ]] || { echo "no API container with a /live mount on this VM; nothing published" >&2; exit 1; }
data=$(dirname "$live")

sync() { gcloud storage rsync --recursive --quiet "$@"; }
only() { echo "^(?!$1\$).*"; }   # gcloud storage rsync -x takes a Python regex of the paths to leave out

if [[ -d $data/live ]]; then
  sync --delete-unmatched-destination-objects -x '^LATEST\.json$' "$data/live" "gs://$BUCKET/live"
  sync -x "$(only 'LATEST\.json')" "$data/live" "gs://$BUCKET/live"
fi
if [[ -d $data/official ]]; then
  sync -x "$(only 'measures\.json')" "$data/official" "gs://$BUCKET/official"
  sync -x "$(only 'manifest\.json')" "$data/official" "gs://$BUCKET/official"
fi
if [[ -d $data/forecasts ]]; then
  sync --delete-unmatched-destination-objects "$data/forecasts" "gs://$BUCKET/forecasts"
fi
# stored links (forecast-live linking step, docs/official-verification/PLAN_LINKS.md): the answers only
if [[ -d $data/links/lines ]]; then
  sync "$data/links/lines" "gs://$BUCKET/links/lines"
fi
# The pointer is read once, first: the revisions are copied after that read, so the one it names is complete on the
# bucket before the pointer goes up (a revision published meanwhile goes up with the next run). The copy keeps the
# pointer's mtime, so an unchanged pointer is not uploaded again and the API does not reload. Revisions the pipeline
# pruned are removed last, never the one the pointer names.
if [[ -f $data/grouping/CURRENT.json ]]; then
  ptr=$(mktemp -d)
  cp -p "$data/grouping/CURRENT.json" "$ptr/CURRENT.json"
  sync "$data/grouping/revisions" "gs://$BUCKET/grouping/revisions"
  sync "$ptr" "gs://$BUCKET/grouping"
  sync --delete-unmatched-destination-objects "$data/grouping/revisions" "gs://$BUCKET/grouping/revisions"
  rm -rf "$ptr"
fi
echo "published $data to gs://$BUCKET"
