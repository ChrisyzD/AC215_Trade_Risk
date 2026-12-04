#!/usr/bin/env bash
# The 2026 backfill (docs/official-verification/PLAN.md, "Backfill"): past GDELT weeks through layers 1-3 into a data
# folder of their own, for step 6's training and replay. Layer 3 reads only US policy news (LAYER3_INPUT=us_policy)
# and runs under layer3_guard (one ledger, one cap), each day on one model: L3_PROFILE_A, then B (below).
#
#   scripts/backfill2026.sh free WEEK...       collect, layer 1, layer 2 (student), then delete the week's batches
#   scripts/backfill2026.sh back WEEK          free stages week by week back from WEEK, each week's layer-3 cost
#                                              planned, until the planned total passes the cap (plans.jsonl)
#   scripts/backfill2026.sh plan WEEK...       layer 3's calls and cost per week with the prefilter (no calls)
#   scripts/backfill2026.sh layer3 WEEK...     layer 3 under the guard, day by day (paid; stops at the cap)
#   scripts/backfill2026.sh days PROFILE DAY...  layer 3 for these days on one profile, out of week order (paid)
#   scripts/backfill2026.sh l3back WEEK OLDEST layer 3 week by week back from WEEK to OLDEST: each week once its free
#                                              stages are done, and only if the ledger's spend plus the week's plan
#                                              (+5%, + one chunk) stays under the cap: the backfill covers whole weeks
#   scripts/backfill2026.sh status             what each week holds; the ledger's total and the answers' token cost
#   scripts/backfill2026.sh probe [PROFILE]    six test calls like layer 3's, as before each layer-3 retry (probes.log)
#
# WEEK is a Monday, YYYYMMDD; a week runs to its Sunday 23:45 UTC (layer 1 deduplicates by calendar week). Free stages
# cost nothing: GDELT, and the student API (src/model-deploy). Only layer 3's Gemini calls cost money.
#
#   BACKFILL_DATA       the data folder (default <repo>/data/backfill2026)
#   BACKFILL_CAP_USD    the ledger's cap for layer 3 (default 280, the plan's budget)
#   LAYER2_STUDENT_URL  the student API layer 2 calls (default http://localhost:8090): a local copy of the registered
#                       model, started with `student` below. The Cloud Run service serves the live path on one CPU
#                       (about 12 s for 256 articles, at most two instances); the local copy scores the same model with
#                       the same results (checked on 2026-09-21: max difference 5e-7, the same keep decisions) in ~1 s
#
#   scripts/backfill2026.sh student            the local student API on port 8090, the model the live path uses
#
# Edit this file only by writing a new copy and renaming it over this one: bash reads a running script as it goes.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
DATA=${BACKFILL_DATA:-$ROOT/data/backfill2026}
CAP=${BACKFILL_CAP_USD:-280}
LEDGER=$DATA/guards/l3_backfill.jsonl
MAX_CALLS_PER_DAY=2000          # the guard's per-day ceiling; a prefiltered day is about 350 articles
DAY_TRIES=50                    # a day left with unanswered articles (429s) is tried again: 2 min apart for the first
                                # five tries (test calls go first), then 30 min apart (about a day). On 2026-12-02 3.8
                                # on the global endpoint refused every call from 05:17 to 08:04 UTC, the project's
                                # quotas far from reached; it came back just after midnight Pacific
L3_CONCURRENCY=${BACKFILL_L3_CONCURRENCY:-50}  # Gemini calls at once (LLM_CONCURRENCY is 16). On 2026-12-02 Vertex
                                # answered up to 70% of them with 429 (not charged, retried); from 14:38 UTC it timed out
                                # (504) on most calls at 16 and at 6 alike
L3_CHUNK=${BACKFILL_L3_CHUNK:-100}  # calls per guard chunk (the guard's default is 20). A chunk ends with its slowest
                                # call: from 15:16 UTC, with calls taking up to ~2 min, chunks of 20 made ~550 calls/h.
                                # The guard reserves ~$0.06 per call of a chunk; l3back leaves room for one chunk
STOP_FAILED_PER_CALL=0.5        # the guard ends a day after a chunk with more charged failed attempts than this per
                                # call (timeouts: each charged at its worst case), instead of spending the cap on them
L3_TIMEOUT_S=180                # each call's server deadline (LLM_TIMEOUT_S is 60): the 504s came at 60 s, the server
                                # still working, and a call answered late costs its tokens, a timed-out one the worst case
PROBE_CALLS=6                   # before a day's retry (and the first try after a start), six test calls configured as
PROBE_WAIT=1800                 # layer 3's must all answer within L3_TIMEOUT_S; until they do, they are sent
PROBE_TRIES=96                  # again every 30 min, for up to 48 h (each ~4,500 tokens in, 250 out, outside the ledger;
                                # short plain calls answered while layer 3's timed out, so they would not do)
PROBED=0
L3_PROFILE_A=quality            # gemini-3.8-flash, prompt v5 (the production profile): each Pacific day's first model
L3_PROFILE_B=quality-3.7        # gemini-3.7-flash, prompt v5: the rest of the Pacific day (the user's choice, 2026-12-02;
                                # dev week, paired with A: precision -1.6 pt, recall -4.9 pt; layer 3's PROMPTS.md)
A_PER_PACIFIC_DAY=5500          # A's answered calls per Pacific day: Vertex refused gemini-3.8-flash from this project
                                # after ~6,700 a day on 12-01 and 12-02, until midnight Pacific, and the live path needs
                                # ~1,000 of them
A_REFUSED=""                    # the Pacific midnight after which A refused: new days go to B until the next one
mkdir -p "$DATA/logs" "$DATA/guards"

export COLLECTOR_DATA_DIR=$DATA PROCESSOR_DATA_DIR=$DATA COLLECTOR_RUN_BUDGET_S=200000
export LAYER2_SCORER=student LAYER3_INPUT=us_policy LAYER3_PROFILE=quality LAYER3_EXPLICIT_CACHE=0
export LAYER2_STUDENT_URL=${LAYER2_STUDENT_URL:-http://localhost:8090}
PROD_STUDENT=https://trade-risk-student-api-ytkqp4ug3a-uc.a.run.app
export CODE_VERSION=$(git -C "$ROOT" rev-parse --short HEAD)$(git -C "$ROOT" diff --quiet HEAD -- src || echo "-dirty")
# Gemini through Vertex AI only, with gcloud's Application Default Credentials: the project from the repo's .env, never
# its API key (the guard refuses to run with one, so that layer 3 cannot fall back to it)
export GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT:-$(sed -n 's/^GOOGLE_CLOUD_PROJECT=//p' "$ROOT/.env" 2>/dev/null)}
export GOOGLE_CLOUD_LOCATION=${GOOGLE_CLOUD_LOCATION:-global}
unset GEMINI_API_KEY GOOGLE_APPLICATION_CREDENTIALS

log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$DATA/logs/backfill.log" >&2; }
monday() { [ "$(date -u -d "$1" +%u)" = 1 ] || { echo "$1 is not a Monday" >&2; exit 2; }; }
sunday() { date -u -d "$1 + 6 days" +%Y%m%d; }
days() { for i in 0 1 2 3 4 5 6; do date -u -d "$1 + $i days" +%Y%m%d; done; }
proc() { (cd "$ROOT/src/data-processor" && uv run --frozen processor "$@"); }
collect() { (cd "$ROOT/src/data-collector" && uv run --frozen collect "$@"); }

fix() {   # GDELT now and then puts rows of another crawl time in a batch; layer 1 refuses them (hist2024.sh, "fix")
  (cd "$ROOT/src/data-processor" && uv run --frozen python - "$DATA/clean/gkg" "$@" <<'PY'
import glob, os, sys
import pandas as pd
for day in sys.argv[2:]:
    for f in sorted(glob.glob(os.path.join(sys.argv[1], f"{day}*.parquet"))):
        ts = pd.Timestamp(os.path.basename(f)[:14]).tz_localize("UTC")
        d = pd.read_parquet(f)
        bad = d["crawl_time"] != ts
        if bad.any():
            os.replace(f, f + ".orig")
            d[~bad].to_parquet(f, index=False)
            print(f"{os.path.basename(f)}: dropped {int(bad.sum())} of {len(d)} rows")
PY
  )
}

free_week() {
  local mon=$1 sun; monday "$mon"; sun=$(sunday "$mon")
  log "week $mon: collect"
  # a batch GDELT published malformed (a row with too many fields) fails to parse every time: it is left out, and
  # layer 1 records it as missing; a week short of more than 5% of its 672 batches stops here
  collect --backfill "${mon}000000" "${sun}234500" >> "$DATA/logs/$mon.log" 2>&1 \
    || log "week $mon: collect $(grep -oE 'errors: .*' "$DATA/logs/$mon.log" | tail -n 1) (left out, recorded as missing)"
  local have; have=$(ls "$DATA/clean/gkg" | grep -cE "^($(days "$mon" | paste -sd'|'))[0-9]{6}\.parquet$" || true)
  [ "$have" -ge 638 ] || { log "week $mon: only $have of 672 batches collected; stopping"; exit 1; }
  fix $(days "$mon") | tee -a "$DATA/logs/$mon.log"
  log "week $mon: layer 1"
  proc layer1 "${mon}000000" "${sun}234500" --allow-missing >> "$DATA/logs/$mon.log" 2>&1
  # the student behind LAYER2_STUDENT_URL must be the model the live path serves
  local want got; want=$(curl -sf "$PROD_STUDENT/v1/model" | python3 -c "import json,sys; print(json.load(sys.stdin)['run_id'])")
  got=$(curl -sf "$LAYER2_STUDENT_URL/v1/model" | python3 -c "import json,sys; print(json.load(sys.stdin)['run_id'])") \
    || { log "no student API at $LAYER2_STUDENT_URL: run \`$0 student\` first"; exit 1; }
  [ "$got" = "$want" ] || { log "the student at $LAYER2_STUDENT_URL is $got, production serves $want"; exit 1; }
  log "week $mon: layer 2 (student $got at $LAYER2_STUDENT_URL)"
  proc layer2 "${mon}000000" "${sun}234500" >> "$DATA/logs/$mon.log" 2>&1
  for d in $(days "$mon"); do rm -f "$DATA"/raw/gkg/"$d"* "$DATA"/clean/gkg/"$d"*; done   # layers 2-3 read layer 1
  log "week $mon: free stages done, batches deleted"
}

plan_week() {   # prints the week's planned layer-3 calls and USD as one JSON line, and keeps it in plans.jsonl
  local mon=$1 sun; monday "$mon"; sun=$(sunday "$mon")
  proc layer3 "${mon}000000" "${sun}234500" --plan 2>>"$DATA/logs/$mon.log" | python3 -c "
import json, sys
p = json.load(sys.stdin)
print(json.dumps({'week': '$mon', 'articles': sum(d['articles'] for d in p['days'].values()), 'to_call': p['to_call'],
                  'usd': p['usd'], 'input': p['input'], 'fingerprint': p['fingerprint'], 'days': p['days']}))" \
    | tee -a "$DATA/plans.jsonl"
}

fits() {   # SPENT USD CHUNK: spent, the week's plan +5% and a chunk's reservation (~$0.06 a call, with a margin)
           # stay within the cap
  python3 -c "import sys; sys.exit(0 if $1 + 1.05 * $2 + 0.08 * $3 <= $CAP else 1)"
}

spent() {   # the ledger's running total
  python3 -c "
import json, os
p = '$LEDGER'
rows = [json.loads(x) for x in open(p) if x.strip()] if os.path.exists(p) else []
print(round(rows[-1]['spent_usd'], 4) if rows else 0)"
}

spend() {   # the ledger's total (what the cap counts) and the answers' tokens at the guard's list prices
  [ -f "$LEDGER" ] || { echo "ledger: empty"; return 0; }
  (cd "$ROOT/src/data-processor" && uv run --frozen python - "$LEDGER" <<'PY'
import json, sys
from collections import Counter
from trade_risk_processor.layer3_guard import LIST_PRICES
rows = [json.loads(x) for x in open(sys.argv[1]) if x.strip()]
price = LIST_PRICES["gemini-3.8-flash"]
tokens = sum((r["usage"]["prompt"] * price["in"] + (r["usage"]["output"] + r["usage"]["thoughts"]) * price["out"]) / 1e6
             for r in rows)
print(f"ledger: {len(rows)} chunks {dict(Counter(r['guard'] for r in rows))}, {sum(r['calls'] for r in rows)} calls, "
      f"{sum(r['errors'] for r in rows)} failed; spent ${rows[-1]['spent_usd']:.2f} of ${rows[-1]['cap_usd']:.0f}; "
      f"the answers' tokens ${tokens:.2f}")
PY
  )
}

l3_day() {   # one day under the guard with a layer-3 profile; its output goes to logs/l3_DAY.out and the week's log.
             # A guard that crashes outside Python (2026-12-02: "free(): invalid pointer" while fetching a day's pages)
             # leaves its lock: nothing else uses this ledger, so a lock whose process is gone is removed
  local w=$1 d=$2 prof=$3 rc=0 lp
  if [ -f "$LEDGER.lock" ]; then
    lp=$(cat "$LEDGER.lock" 2>/dev/null || true)
    if [ -z "$lp" ] || ! kill -0 "$lp" 2>/dev/null; then
      rm -f "$LEDGER.lock"; log "day $d: removed the guard's lock left by process ${lp:-?}, which is gone"
    fi
  fi
  (cd "$ROOT/src/data-processor" && LAYER3_PROFILE=$prof uv run --frozen python -m trade_risk_processor.layer3_guard \
     "$d" --cap-usd "$CAP" --max-calls "$MAX_CALLS_PER_DAY" --ledger "$LEDGER" --concurrency "$L3_CONCURRENCY" \
     --stop-failed-per-call "$STOP_FAILED_PER_CALL" --timeout-s "$L3_TIMEOUT_S" --chunk "$L3_CHUNK") \
     > "$DATA/logs/l3_$d.out" 2>&1 || rc=$?
  cat "$DATA/logs/l3_$d.out" >> "$DATA/logs/$w.log"
  return $rc
}

vertex_ok() {   # PROFILE: PROBE_CALLS calls at once, configured exactly as that profile's layer-3 calls
                # (backfill2026_probe.py); true if they answer within layer 3's deadline (a few 429s allowed). A line
                # per call in logs/probes.log; prints what failed
  (cd "$ROOT/src/data-processor" && LAYER3_PROFILE=$1 uv run --frozen python \
     "$ROOT/src/api-service/scripts/backfill2026_probe.py" "$DATA/logs/probes.log" "$PROBE_CALLS" "$L3_TIMEOUT_S" \
     2>> "$DATA/logs/probes.err")
}

wait_vertex() {   # PROFILE: until its test calls answer, every PROBE_WAIT s, PROBE_TRIES times at most
  local n msg
  for n in $(seq 1 $PROBE_TRIES); do
    if msg=$(vertex_ok "$1"); then [ "$n" = 1 ] || log "Vertex answers again ($1)"; return 0; fi
    [ "$n" = "$PROBE_TRIES" ] && { log "Vertex ($1): $msg; no answer after $PROBE_TRIES probes, stopping"; exit 1; }
    log "Vertex ($1): $msg; next test in $((PROBE_WAIT / 60)) min"
    sleep $PROBE_WAIT
  done
}

pacific_midnight() {   # the last midnight in Los Angeles, in UTC as the ledger writes times (they compare as text)
  python3 -c "
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
now = datetime.now(ZoneInfo('America/Los_Angeles'))
print(now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat(timespec='seconds'))"
}

a_used() {   # gemini-3.8-flash calls answered since the last Pacific midnight, from the ledger (rows written before the
             # second model came in have no model field: they were all 3.8)
  python3 -c "
import json, os
p, since = '$LEDGER', '$(pacific_midnight)'
rows = [json.loads(x) for x in open(p) if x.strip()] if os.path.exists(p) else []
print(sum(r['calls'] - r['errors'] for r in rows
          if r['at'] >= since and r.get('model', 'gemini-3.8-flash') == 'gemini-3.8-flash'))"
}

day_articles() {   # DAY's articles in its week's latest plan (plans.jsonl)
  python3 -c "
import json
plans = [json.loads(x)['days'] for x in open('$DATA/plans.jsonl') if x.strip()]
print(next((p['$1']['articles'] for p in reversed(plans) if '$1' in p), 500))"
}

day_done() {   # true if DAY's current layer-3 run judged every article; prints its profile and model
  python3 -c "
import json, sys
from pathlib import Path
d = Path('$DATA/processed/layer3/$1')
try:
    m = json.loads((d / 'runs' / json.loads((d / 'CURRENT.json').read_text())['run_id'] / 'manifest.json').read_text())
except (OSError, KeyError, ValueError):
    sys.exit(1)
if m['counts']['unjudged']:
    sys.exit(1)
print(m['prompt'].get('profile'), m['prompt'].get('model'))"
}

day_profile() { grep -E "^$1 " "$DATA/l3_profiles.txt" 2>/dev/null | tail -n 1 | cut -d' ' -f2 || true; }

pick_profile() {   # DAY's profile: the one it was started with; else A while the Pacific day's share for A lasts and A
                   # has not refused since the last Pacific midnight; else B
  local d=$1 p
  p=$(day_profile "$d")
  if [ -n "$p" ]; then echo "$p"
  elif [ "$A_REFUSED" != "$(pacific_midnight)" ] && \
       [ $(( $(a_used) + $(day_articles "$d") )) -le "$A_PER_PACIFIC_DAY" ]; then echo "$L3_PROFILE_A"
  else echo "$L3_PROFILE_B"
  fi
}

l3_week() {   # a day left with unanswered articles is tried again (its answers so far are cached, so free); a day
              # the cap stops ends the backfill. A day runs one profile from start to end (l3_profiles.txt): a day A
              # refuses before it is done starts again on B, and its A answers are not used
  local w=$1 d try prof msg prev; monday "$w"
  for d in $(days "$w"); do
    if prev=$(day_done "$d"); then log "day $d: layer 3 done earlier ($prev)"; continue; fi
    for try in $(seq 1 $DAY_TRIES); do
      prof=$(pick_profile "$d")
      if [ "$try" -gt 1 ] || [ "$PROBED" = 0 ]; then
        if [ "$prof" = "$L3_PROFILE_A" ] && ! msg=$(vertex_ok "$prof"); then
          A_REFUSED=$(pacific_midnight); prof=$L3_PROFILE_B
          log "day $d: gemini-3.8-flash: $msg; the day goes to $prof, and so do new days until the next Pacific midnight"
        fi
        [ "$prof" = "$L3_PROFILE_A" ] || wait_vertex "$prof"
        PROBED=1
      fi
      [ "$(day_profile "$d")" = "$prof" ] || echo "$d $prof" >> "$DATA/l3_profiles.txt"
      log "day $d: layer 3 ($prof) under the guard (cap \$$CAP), try $try"
      if l3_day "$w" "$d" "$prof"; then break; fi
      if grep -q "exceeds the cap" "$DATA/logs/l3_$d.out"; then log "day $d: the cap stops layer 3"; exit 1; fi
      if [ "$try" = "$DAY_TRIES" ]; then log "day $d: layer 3 stopped after $DAY_TRIES tries (logs/l3_$d.out)"; exit 1; fi
      local wait=120; [ "$try" -ge 6 ] && wait=1800
      log "day $d: layer 3 failed: $({ grep -m1 -oE '[0-9,]+ of [0-9,]+ articles have no Gemini answer' "$DATA/logs/l3_$d.out" \
        || grep -m1 -oE 'USD guard.*|[A-Za-z]*Error.*|free\(\).*|Segmentation.*|Abort.*' "$DATA/logs/l3_$d.out"; } \
        | cut -c1-160); again in $((wait / 60)) min"
      sleep $wait
    done
  done
  log "week $w: layer 3 done, spent \$$(spent) of \$$CAP"
}

case "${1:-}" in
  student) uri=$(curl -sf "$PROD_STUDENT/v1/model" | python3 -c "import json,sys; print(json.load(sys.stdin)['registry']['uri'])")
          cd "$ROOT/src/model-deploy" && STUDENT_MODEL_URI=$uri STUDENT_MODEL_DIR=$DATA/student-model STUDENT_THREADS=8 \
            PORT=${LAYER2_STUDENT_URL##*:} exec uv run --frozen student-api ;;
  free)   shift; for w in "$@"; do free_week "$w"; done ;;
  plan)   shift; for w in "$@"; do plan_week "$w"; done ;;
  back)   w=$2; total=0
          while :; do
            free_week "$w"
            usd=$(plan_week "$w" | python3 -c "import json,sys; print(json.load(sys.stdin)['usd'])")
            total=$(python3 -c "print(round($total + $usd, 2))")
            log "week $w: planned \$$usd, total \$$total of \$$CAP"
            python3 -c "import sys; sys.exit(0 if $total > $CAP else 1)" && break
            w=$(date -u -d "$w - 7 days" +%Y%m%d)
          done
          log "back: stopped at week $w (planned total \$$total passes the cap \$$CAP; that week does not fit)" ;;
  layer3) shift; for w in "$@"; do l3_week "$w"; done ;;
  days)   prof=$2; shift 2   # 2026-12-03: days gemini-3.8-flash could take while the day before them waited for 3.7,
                             # and the last of them, which l3back's plan overstated (it plans with profile A, so days
                             # answered on B look unanswered). Each try waits until the profile's test calls answer
          for d in "$@"; do
            if prev=$(day_done "$d"); then log "day $d: layer 3 done earlier ($prev)"; continue; fi
            p=$(day_profile "$d")
            if [ -n "$p" ] && [ "$p" != "$prof" ]; then log "day $d: started on $p, not $prof; left out"; continue; fi
            [ "$p" = "$prof" ] || echo "$d $prof" >> "$DATA/l3_profiles.txt"
            w=$(date -u -d "$d - $(( $(date -u -d "$d" +%u) - 1 )) days" +%Y%m%d)
            for try in 1 2 3 4 5; do
              wait_vertex "$prof"
              log "day $d: layer 3 ($prof) under the guard (cap \$$CAP), try $try"
              if l3_day "$w" "$d" "$prof"; then break; fi
              if grep -q "exceeds the cap" "$DATA/logs/l3_$d.out"; then log "day $d: the cap stops layer 3"; exit 1; fi
              [ "$try" = 5 ] && { log "day $d: layer 3 left unfinished after 5 tries"; exit 1; }
              sleep 120
            done
          done ;;
  l3back) w=$2; oldest=$3; monday "$w"; monday "$oldest"
          while [ "$w" -ge "$oldest" ]; do
            until grep -q "week $w: free stages done" "$DATA/logs/backfill.log"; do sleep 60; done
            usd=$(plan_week "$w" | python3 -c "import json,sys; print(json.load(sys.stdin)['usd'])")
            spent=$(spent)
            # +5%, and room for the guard's reservation of one more chunk (L3_CHUNK calls at ~$0.06, with a margin); a
            # week that fits only with the guard's default chunks of 20 runs with them (slower when Gemini is slow)
            if ! fits "$spent" "$usd" "$L3_CHUNK"; then
              if [ "$L3_CHUNK" -gt 20 ] && fits "$spent" "$usd" 20; then
                log "week $w: planned \$$usd fits only with chunks of 20 (spent \$$spent of \$$CAP); it runs with them"
                L3_CHUNK=20
              else
                log "week $w: planned \$$usd does not fit (spent \$$spent of \$$CAP); the backfill stops before it"
                break
              fi
            fi
            log "week $w: layer 3, planned \$$usd, spent so far \$$spent of \$$CAP, chunks of $L3_CHUNK"
            l3_week "$w"
            w=$(date -u -d "$w - 7 days" +%Y%m%d)
          done
          log "l3back: done; $(spend)" ;;
  status) for d in "$DATA"/processed/layer1/2026*; do [ -d "$d" ] && basename "$d"; done | python3 -c "
import sys, os, datetime as dt
from collections import defaultdict
weeks = defaultdict(lambda: [0, 0, 0])
for line in sys.stdin:
    day = line.strip(); mon = (dt.date(int(day[:4]), int(day[4:6]), int(day[6:])) - dt.timedelta(days=dt.date(int(day[:4]), int(day[4:6]), int(day[6:])).weekday())).strftime('%Y%m%d')
    for i, layer in enumerate(('layer1', 'layer2', 'layer3')):
        weeks[mon][i] += os.path.exists(f'$DATA/processed/{layer}/{day}/CURRENT.json')
for mon in sorted(weeks): print(mon, 'days with layer 1/2/3:', '/'.join(map(str, weeks[mon])))"
          spend ;;
  probe)  vertex_ok "${2:-$L3_PROFILE_A}" && echo "Vertex answers" ;;
  *) sed -n '2,30p' "$0" >&2; exit 2 ;;
esac
