#!/usr/bin/env bash
# Open a Bash shell in the collector's development container (compose service dev-collector), from any directory.
# The image is built the first time; after that it is reused until --build. Each start syncs the container's venv with
# pyproject.toml / uv.lock (docker-entrypoint.dev.sh). The container is removed on exit; the venv volume stays.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: src/data-collector/docker-shell.sh [--build] [--gcp] [COMMAND...]

  (no COMMAND)  a Bash shell in /app with the collector's venv on PATH: collect, pytest, python, uv
  COMMAND       run that instead of the shell, e.g. pytest -q
  --build       rebuild the image and reset the venv volume to it (after a Dockerfile change, or to recover a
                broken environment); not needed for code or dependency changes
  --gcp         use dev-collector-gcp: your Application Default Credentials, mounted read-only (opt-in)

Data: /data in the container is $PIPELINE_DATA_DIR on the host, ./data/dev by default (not the pipeline's ./data);
a relative path is relative to the repo root.
EOF
}

service=dev-collector
build=0
while [ $# -gt 0 ]; do
  case "$1" in
    --build) build=1; shift ;;
    --gcp) service=dev-collector-gcp; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    *) break ;;
  esac
done

command -v docker >/dev/null 2>&1 || { echo "docker-shell: docker not found; install Docker Desktop" >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker-shell: the Docker daemon is not running; start Docker Desktop" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "docker-shell: Docker Compose v2 is required" >&2; exit 1; }

if [ "$service" = dev-collector-gcp ]; then
  adc="${GCP_ADC_FILE:-$HOME/.config/gcloud/application_default_credentials.json}"
  [ -f "$adc" ] || { echo "docker-shell: no credentials file at $adc; run: gcloud auth application-default login" >&2; exit 1; }
fi

cd "$(dirname "${BASH_SOURCE[0]}")/../.."   # the repo root, where docker-compose.yml is
export PIPELINE_DATA_DIR="${PIPELINE_DATA_DIR:-./data/dev}"
mkdir -p "$PIPELINE_DATA_DIR"

image=$(docker compose config --images dev-collector)
if [ "$build" = 1 ] || ! docker image inspect "$image" >/dev/null 2>&1; then
  docker compose build dev-collector   # dev-collector-gcp uses the same image
  volume=$(docker volume ls -q --filter label=com.docker.compose.volume=dev-collector-venv)
  if [ -n "$volume" ]; then   # the next start copies the new image's venv into a fresh volume
    docker volume rm "$volume" >/dev/null \
      || { echo "docker-shell: $volume is in use; exit the other dev-collector shells and run --build again" >&2; exit 1; }
  fi
fi
echo "docker-shell: $service, data $PIPELINE_DATA_DIR -> /data; type exit (or Ctrl-D) to leave" >&2
exec docker compose run --rm "$service" "$@"
