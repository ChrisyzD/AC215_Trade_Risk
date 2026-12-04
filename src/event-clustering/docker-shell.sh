#!/usr/bin/env bash
# Run this service only; never compose up/down, reset a volume, or prune Docker objects.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
if [ "${1:-}" = "--build" ]; then
  docker compose --profile dev build dev-clustering
  shift
fi
if [ "$#" = 0 ]; then set -- bash; fi
exec docker compose --profile dev run --rm --no-deps dev-clustering "$@"
