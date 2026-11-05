#!/usr/bin/env bash
# Development container entrypoint (Dockerfile target dev): brings /opt/venv in line with the mounted pyproject.toml
# and uv.lock, then runs the command (bash by default). Production images do not use it.
#
# /opt/venv is a named volume, so packages synced here persist across `docker compose run --rm` sessions. It starts
# as a copy of the image's venv; when it was copied from an older image, it is rebuilt from uv.lock instead.
set -euo pipefail

if [ "$(cat /opt/venv/.image-id 2>/dev/null)" != "$(cat /etc/dev-image-id)" ]; then
  echo "dev: /opt/venv comes from an older image; reinstalling it from uv.lock" >&2
  find /opt/venv -mindepth 1 -delete
fi

# `uv sync` first relocks if pyproject.toml changed (uv.lock is rewritten on the host through the bind mount; versions
# already locked are kept), then installs exactly the lock's packages for the project and the dev group, removing any
# others. It fails, and nothing runs, when the dependencies cannot be resolved or installed.
lock_before=$(sha256sum uv.lock)
if ! uv sync --no-default-groups --group dev; then
  echo "dev: uv sync failed; fix pyproject.toml / uv.lock, or rebuild: docker-shell.sh --build" >&2
  exit 1
fi
cp /etc/dev-image-id /opt/venv/.image-id
if [ "$(sha256sum uv.lock)" != "$lock_before" ]; then
  echo "dev: uv.lock was updated to match pyproject.toml; review it (git diff uv.lock) and commit both" >&2
fi

exec "$@"
