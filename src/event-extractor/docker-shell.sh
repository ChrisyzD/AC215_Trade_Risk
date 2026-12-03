#!/usr/bin/env bash
# Open a Bash shell in the event extractor's development container (compose service dev-extractor), from any directory.
# The image is built the first time; after that it is reused until --build. Each start syncs the container's venv with
# pyproject.toml / uv.lock (docker-entrypoint.dev.sh). The container is removed on exit; the venv volume stays.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: src/event-extractor/docker-shell.sh [--build] [COMMAND...]

  (no COMMAND)  a Bash shell in /repo/src/event-extractor with the extractor's venv on PATH: event-extractor, pytest,
                python, uv
  COMMAND       run that instead of the shell, e.g. pytest -q
  --build       rebuild the image and reset the venv volume to it (after a Dockerfile change, or to recover a
                broken environment); not needed for code or dependency changes

No credentials: cached answers only (paid runs: the event-extractor service, see README.md).
Data: /data in the container is $PIPELINE_DATA_DIR on the host, ./data/dev by default; a relative path is relative to
the repo root.
EOF
}

service=dev-extractor
build=0
while [ $# -gt 0 ]; do
  case "$1" in
    --build) build=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    *) break ;;
  esac
done

command -v docker >/dev/null 2>&1 || { echo "docker-shell: docker not found; install Docker Desktop" >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker-shell: the Docker daemon is not running; start Docker Desktop" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "docker-shell: Docker Compose v2 is required" >&2; exit 1; }

cd "$(dirname "${BASH_SOURCE[0]}")/../.."   # the repo root, where docker-compose.yml is
export PIPELINE_DATA_DIR="${PIPELINE_DATA_DIR:-./data/dev}"
mkdir -p "$PIPELINE_DATA_DIR"

image=$(docker compose config --images dev-extractor)
if [ "$build" = 1 ] || ! docker image inspect "$image" >/dev/null 2>&1; then
  docker compose build dev-extractor
  volume=$(docker volume ls -q --filter label=com.docker.compose.volume=dev-extractor-venv)
  if [ -n "$volume" ]; then   # the next start copies the new image's venv into a fresh volume
    docker volume rm "$volume" >/dev/null \
      || { echo "docker-shell: $volume is in use; exit the other dev-extractor shells and run --build again" >&2; exit 1; }
  fi
fi
echo "docker-shell: $service, data $PIPELINE_DATA_DIR -> /data; type exit (or Ctrl-D) to leave" >&2
exec docker compose run --rm "$service" "$@"
