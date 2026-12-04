#!/usr/bin/env bash
# Step 6 of docs/official-verification/PLAN.md, end to end: the 2026 backfill's finished weeks -> the news model fitted
# and validated on the weeks before the sealed test period (scripts/forecast_train.py says how). It only reads the
# backfill and the official record, calls no model, and writes to the history folder. Run it again, unchanged, when
# the backfill has more weeks: the weeks are found here, and the test period's dates are fixed in forecast_train.py.
#
#   scripts/forecast_step6.sh [--open-test] [other forecast_train.py options]
#
#   BACKFILL_DATA     the backfill's data folder (default $COLLECTOR_DATA_DIR/backfill2026, with COLLECTOR_DATA_DIR from
#                     the environment or the repo's .env; else <repo>/data/backfill2026)
#   FORECAST_HISTORY  where the export, the replay cache and the results go
#                     (default the folder beside the backfill's, forecast-history/step6)
#   OFFICIAL_DIR      a `registry official-build` folder (default <repo>/data/official)
#
# The weeks used are the whole weeks (Monday to Sunday) with a layer 3 run on all seven days, back from the week of
# 2026-08-31 without a gap. A week the backfill is still working on is left out.
#
# Before --open-test: wait for the backfill to end, and rebuild the record (`registry official-pull --build`) on or
# after 2026-12-07, when the last forecast of the test period has come due.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
COLLECTOR_DATA_DIR=${COLLECTOR_DATA_DIR:-$(sed -n 's/^COLLECTOR_DATA_DIR=//p' "$ROOT/.env" 2>/dev/null)}
DATA=${BACKFILL_DATA:-${COLLECTOR_DATA_DIR:+$COLLECTOR_DATA_DIR/backfill2026}}
DATA=${DATA:-$ROOT/data/backfill2026}
OUT=${FORECAST_HISTORY:-$(dirname "$DATA")/forecast-history/step6}
RECORD=${OFFICIAL_DIR:-$ROOT/data/official}
LAST=20260906                   # the backfill's last day, a Sunday
[ -d "$DATA/processed/layer3" ] || { echo "no layer 3 output in $DATA (set BACKFILL_DATA)" >&2; exit 1; }
[ -f "$RECORD/measures.json" ] || { echo "no official record in $RECORD (set OFFICIAL_DIR)" >&2; exit 1; }

week=20260831
first=""
while :; do
    for i in 0 1 2 3 4 5 6; do
        d=$(date -u -d "$week +$i day" +%Y%m%d)
        [ -f "$DATA/processed/layer3/$d/CURRENT.json" ] || break 2
    done
    first=$week
    week=$(date -u -d "$week -7 day" +%Y%m%d)
done
[ -n "$first" ] || { echo "no whole week with layer 3 in $DATA" >&2; exit 1; }
STORIES=$OUT/stories_${first}_${LAST}.jsonl
mkdir -p "$OUT"
echo "weeks $first to $LAST -> $STORIES" >&2

(cd "$ROOT/src/data-processor" && PROCESSOR_DATA_DIR=$DATA uv run --frozen processor stories "${first}000000" "${LAST}234500" \
    --out "$STORIES" >"$OUT/export.json")
python3 - "$OUT/export.json" <<'EOF'
import json, sys
e = json.load(open(sys.argv[1]))
print(f"exported {e['stories']} stories of {len(e['days'])} days", file=sys.stderr)
if e["missing"]:
    sys.exit(f"days without a layer 3 run inside the stretch: {e['missing']}")
EOF

cd "$ROOT/src/api-service"
exec uv run --with scikit-learn python scripts/forecast_train.py --stories "$STORIES" --record "$RECORD" --work "$OUT" "$@"
