#!/usr/bin/env bash
# Task 4A full-LLM clustering runner (Development only). Run from the repository root; logs go to
# data/dev/events/clustering/full_llm/logs/.
#   dry-run | verify      offline (--network none)
#   count-tokens          free countTokens through Vertex ADC (no generation)
#   run                   ONE paid invocation (at most 1 request + 1 repair; namespace budget $2 in full_llm.py)
set -euo pipefail
cmd=${1:?usage: run_full_llm.sh dry-run|count-tokens|run|verify}; shift
root=$(git rev-parse --show-toplevel)
[ "$PWD" = "$root" ] || { echo "run from the repository root: $root" >&2; exit 2; }
here=data/dev/events/clustering/full_llm; mkdir -p "$here/logs"
args=(run --rm
  -v "$root/src/data-processor:/repo/src/data-processor:ro"
  -v trade-risk-dev-processor-venv:/opt/venv:ro
  -v "$root/data/dev:/data"
  -e PYTHONPYCACHEPREFIX=/tmp/pyc -e PYTHONDONTWRITEBYTECODE=1
  -e PYTHONPATH=/repo/src/data-processor/src -e PROCESSOR_DATA_DIR=/data
  -e "CODE_VERSION=$(if [ -f data/dev/guards/code_version.sh ]; then bash data/dev/guards/code_version.sh; else git rev-parse --short HEAD; fi)"
  -w /repo/src/data-processor --entrypoint /opt/venv/bin/python)
adc=(-v "$HOME/.config/gcloud:/root/.config/gcloud:ro"
  -e "GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT:-dulcet-record-511903-t2}" -e GEMINI_API_KEY= -e GOOGLE_APPLICATION_CREDENTIALS=)
img=trade-risk/data-processor:dev
mod=(-m trade_risk_processor.event_cluster.full_llm)
case $cmd in
  dry-run|verify) docker "${args[@]}" --network none "$img" "${mod[@]}" "$cmd" "$@" ;;
  count-tokens) docker "${args[@]}" "${adc[@]}" "$img" "${mod[@]}" count-tokens ;;
  run)
    log="$here/logs/run_$(date -u +%Y%m%dT%H%M%SZ).log"
    set +e
    docker "${args[@]}" "${adc[@]}" "$img" "${mod[@]}" run --live 2>&1 | tee "$log"
    rc=${PIPESTATUS[0]}; echo "exit=$rc log=$log"; exit "$rc" ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac
