#!/bin/sh
# Frozen image environment. No startup dependency sync, artifact mutation, or worker management.
set -eu
exec "$@"
