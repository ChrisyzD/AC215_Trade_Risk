#!/usr/bin/env bash
# One tick of the event pipeline on the VM: if the live processor published a newer layer-3 state than the last grouping
# consumed, run Event Extraction, BGE clustering and publication, once (src/event-pipeline/README.md).
#
# Run by events-tick.timer every 15 minutes; safe to run by hand: `sudo ./events-tick.sh plan` shows what would run,
# `sudo ./events-tick.sh tick` runs it. The tick takes a lock, so a run that is still going makes the next one skip.
# Settings: EVENTS_* variables (CADENCE_MIN 60 = hourly, the default; 15 = every batch), set in /etc/default/events-tick
# (installed from events-tick.defaults by `vm.sh events`).
# The repository is the one this script is in (/usr/local/bin/events-tick links here), not $HOME's: the timer runs it as
# root. The BGE model cache is under data/, which `vm.sh deploy` keeps.
set -euo pipefail

[[ -f /etc/default/events-tick ]] && set -a && . /etc/default/events-tick && set +a
REPO=${EVENTS_REPO_DIR:-$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../../.." && pwd)}
export EVENTS_REPO_DIR=$REPO
export PIPELINE_DATA_DIR=${PIPELINE_DATA_DIR:-$REPO/data}
export CLUSTERING_MODEL_CACHE=${CLUSTERING_MODEL_CACHE:-$PIPELINE_DATA_DIR/models/hf_cache}
export PYTHONPATH=$REPO/src/event-pipeline/src${PYTHONPATH:+:$PYTHONPATH}
cd "$REPO"
exec python3 -m trade_risk_event_pipeline "${@:-tick}"
