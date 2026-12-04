#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
if [ "${1:-}" = "--build" ]; then
  docker compose --profile model build dev-clustering-model
  shift
fi
if [ "$#" = 0 ]; then set -- bash; fi
exec docker compose --profile model run --rm --no-deps dev-clustering-model "$@"
