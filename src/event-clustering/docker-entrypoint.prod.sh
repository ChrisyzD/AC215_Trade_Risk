#!/bin/sh
set -eu
exec python -m trade_risk_event_clustering.production_cli "$@"
