#!/usr/bin/env bash
# Open a Bash shell in the processor's development container (compose service dev-processor), from any directory.
# The image is built the first time; after that it is reused until --build. Each start syncs the container's venv with
# pyproject.toml / uv.lock (docker-entrypoint.dev.sh). The container is removed on exit; the venv volume stays.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: src/data-processor/docker-shell.sh [--build] [--jev | --gemini] [COMMAND...]

  (no COMMAND)  a Bash shell in /repo/src/data-processor with the processor's venv on PATH: processor, jev-lab,
                layer1-eval, layer2-eval, layer3-eval, pytest, python, uv
  COMMAND       run that instead of the shell, e.g. pytest -q
  --build       rebuild the image and reset the venv volume to it (after a Dockerfile change, or to recover a
                broken environment); not needed for code or dependency changes
  --jev         use dev-processor-jev: TYPESAFE_API_KEY from the shell or .env, for real (paid) Jev calls (opt-in)
  --gemini      use dev-processor-gemini: the layer-3 variables (GOOGLE_CLOUD_PROJECT, GEMINI_API_KEY, ...) from the
                shell or .env and ~/.config/gcloud read-only, for real (paid) Gemini calls (opt-in)

Data: /data in the container is $PIPELINE_DATA_DIR on the host, ./data/dev by default (not the pipeline's ./data);
a relative path is relative to the repo root.
EOF
}

service=dev-processor
build=0
while [ $# -gt 0 ]; do
  case "$1" in
    --build) build=1; shift ;;
    --jev) service=dev-processor-jev; shift ;;
    --gemini) service=dev-processor-gemini; shift ;;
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

image=$(docker compose config --images dev-processor)
if [ "$build" = 1 ] || ! docker image inspect "$image" >/dev/null 2>&1; then
  docker compose build dev-processor   # dev-processor-jev and dev-processor-gemini use the same image
  volume=$(docker volume ls -q --filter label=com.docker.compose.volume=dev-processor-venv)
  if [ -n "$volume" ]; then   # the next start copies the new image's venv into a fresh volume
    docker volume rm "$volume" >/dev/null \
      || { echo "docker-shell: $volume is in use; exit the other dev-processor shells and run --build again" >&2; exit 1; }
  fi
fi
echo "docker-shell: $service, data $PIPELINE_DATA_DIR -> /data; type exit (or Ctrl-D) to leave" >&2
# dev-processor-jev and dev-processor-gemini check their credentials first and stop when they are missing
exec docker compose run --rm "$service" "$@"
