#!/usr/bin/env bash
# How the 2024 history was built: one month of 2024 GDELT (2024-09-10 .. 2024-10-10, development period; 2025 is the
# team's sealed period) through the team's layers 1-3, then the stories as the relevance tuner reads them. It trained
# the one-week odds, which step 7 of docs/official-verification/PLAN.md removed; kept as the record of how it was made.
#
# Layer 3 lives on milestone3 (the processor there); M3 points at a checkout of it. Costs (README of the processor):
# layer 2 ~$0.77/day (Jev), layer 3 ~$3/day (Gemini, profile "quality"); run each step with --plan first.
#
#   M3=../Trade_Risk-m3 src/api-service/scripts/hist2024.sh collect|fix|layer1|plan|layer2|layer3|stories
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
M3=${M3:-$ROOT/../Trade_Risk-m3}
DATA=${HIST_DATA:-$ROOT/data/hist2024}
START=20240910000000
END=20241010234500
export COLLECTOR_DATA_DIR=$DATA PROCESSOR_DATA_DIR=$DATA COLLECTOR_RUN_BUDGET_S=100000
export GOOGLE_APPLICATION_CREDENTIALS= GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT:-dulcet-record-511903-t2}
set -a; . "$ROOT/.env"; set +a           # TYPESAFE_API_KEY for Jev
export GOOGLE_APPLICATION_CREDENTIALS=

proc() { (cd "$M3/src/data-processor" && CODE_VERSION=$(git rev-parse --short HEAD) uv run processor "$@"); }

case "${1:-}" in
  collect) (cd "$M3/src/data-collector" && uv run collect --backfill 20240909000000 $END) ;;   # 09-09: layer 1's lookback
  fix)     # 5 of 2024's batches hold 15 rows whose crawl time is not the batch's (GDELT glitches); layer 1 refuses
           # them. Drop those rows, keep the original next to it as .orig.
           (cd "$M3/src/data-processor" && uv run python - "$DATA/clean/gkg" <<'PY'
import glob, os, sys
import pandas as pd
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.parquet"))):
    ts = pd.Timestamp(os.path.basename(f)[:14]).tz_localize("UTC")
    d = pd.read_parquet(f)
    bad = d["crawl_time"] != ts
    if bad.any():
        os.replace(f, f + ".orig")
        d[~bad].to_parquet(f, index=False)
        print(f"{os.path.basename(f)}: dropped {int(bad.sum())} of {len(d)} rows")
PY
           ) ;;
  layer1)  proc layer1 20240909000000 $END ;;
  plan)    proc layer2 $START $END --plan; proc layer3 $START $END --plan ;;
  layer2)  proc layer2 $START $END ;;
  layer3)  proc layer3 $START $END ;;
  stories) mkdir -p "$DATA/stories"
           (cd "$ROOT/src/relevance-tuner" && TUNER_PROCESSED_DIR=$DATA/processed TUNER_WORK_DIR=$DATA/stories \
              uv run python -m trade_risk_tuning.cli events 20240910 20241010) ;;
  *) echo "usage: $0 collect|fix|layer1|plan|layer2|layer3|stories" >&2; exit 2 ;;
esac
