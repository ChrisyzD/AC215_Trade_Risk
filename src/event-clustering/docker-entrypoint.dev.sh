#!/bin/sh
# Frozen image environment only: no uv sync, lockfile rewrite, shared volume reset or credential mount.
set -eu
exec "$@"
