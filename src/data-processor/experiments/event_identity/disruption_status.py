#!/usr/bin/env python3
"""Read-only status of the approved dtrain-v1 campaign; never creates a live client.

Uses the worker's pinned code to validate cached answers. Does not enter Budget,
write status files, refresh credentials, or start/stop workers. Validation/Test
totals are first-pass requests; future closure work is not included.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[4]
ROOT = REPO / "data/dev/events/identity_v2"
HOME = ROOT / "reference/v3"
SNAPSHOT = ROOT / "exec/a32c2ac049df"
MID = "dtrain-v1"
if not SNAPSHOT.is_dir():
    raise SystemExit(f"Pinned worker snapshot missing: {SNAPSHOT}; no fallback to edited code.")
os.environ["PROCESSOR_DATA_DIR"] = str(REPO / "data/dev")
sys.path[:0] = [str(SNAPSHOT / "src/data-processor/src"), str(SNAPSHOT / "src/event-extractor/src")]

from trade_risk_processor.event_identity import reference, shards  # noqa: E402
from trade_risk_processor.event_identity.budget import rows  # noqa: E402


def command(argv):
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        return result.stdout if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def ledger(path):
    records = rows(path)
    settled = [r for r in records if r["event"] == "settle"]
    closed = {r["rid"] for r in settled}
    reserved = sum(r["usd"] for r in records if r["event"] == "reserve" and r["rid"] not in closed)
    return sum(r["usd"] for r in settled), reserved


def validated(items, eng):
    done, latest = 0, "-"
    for item in items:
        results = eng.item(item)  # client=None: cache lookup + schema validation only
        if not results or any(r["status"] != "ok" for r in results):
            continue
        done += 1
        for result in results:
            record = eng.cache.get(result["key"])
            latest = max(latest, record.get("created_at", "-"))
    return done, latest


def main():
    shards.TAG = "v3"
    plan = reference.load_plan("v3", ROOT)
    mentions = reference.get_mentions(plan, ROOT)
    candidates = reference.candidate_table("v3", ROOT)
    manifest = shards.load_manifest(ROOT, MID)
    if manifest["plan_sha256"] != plan["plan_sha256"]:
        raise SystemExit("Manifest and plan differ; refusing a misleading status.")
    processes = command(["ps", "-axo", "command="])
    guard = json.loads((ROOT / "exec/guard_v3.status.json").read_text())
    campaigns = {}
    for provider in ("grok", "opus", "deepseek"):
        paths = list((HOME / "shards").glob(f"*/{'opus_cli' if provider == 'opus' else provider}/ledger/*.jsonl"))
        if provider != "deepseek":
            paths.append(HOME / f"ledger/{provider}.jsonl")
        values = [ledger(path) for path in paths]
        campaigns[provider] = (sum(v[0] for v in values), sum(v[1] for v in values), guard["cap"][provider])

    table = []
    for provider in manifest["shards"]:
        home = HOME / "shards" / MID / provider
        items = shards.shard_items(plan, mentions, manifest, provider)
        eng = shards.engine_for(plan, ROOT, MID, provider, False, reference.NoBudget())
        done, latest = validated(items, eng)
        spent, reserved = ledger(home / f"ledger/{provider}.jsonl")
        cap = {"grok": 22.0, "opus_cli": 47.0, "deepseek": 5.0}[provider]
        if provider == "opus_cli":
            running = None if processes is None else any(
                f"shards run --tag v3 --manifest-id {MID} --shard opus_cli" in p
                for p in processes.splitlines())
        else:
            state = command(["docker", "inspect", "--format",
                             '{"state":{{json .State}},"cmd":{{json .Config.Cmd}}}', f"ec-v3-shard-{provider}"])
            container = json.loads(state) if state is not None else None
            running = container["state"]["Running"] if container is not None else None
            if container is not None and "--cap" in container["cmd"]:
                cap = float(container["cmd"][container["cmd"].index("--cap") + 1])
        status = "UNKNOWN" if running is None else "running" if running else "complete" if done == len(items) else "stopped"
        table.append((f"Train/{provider}", f"{done}/{len(items)}", latest, status, spent, reserved, cap - spent - reserved))

    by = {m["id"]: m for m in mentions}
    for part in ("validation", "test"):
        for provider in plan["annotators"]:
            pairs = [(a, c) for a, c in zip(candidates.anchor, candidates.candidate)
                     if by[a]["partition"] == part and reference.in_scope(plan, provider, by[c], by[a])]
            used = {a for a, _ in pairs}
            lone = [a for a in plan["anchors"] if by[a]["partition"] == part and a not in used
                    and reference.in_scope(plan, provider, by[a], by[a])]
            items = reference.pair_items(mentions, pairs, lone, "pair")
            eng = reference.make_engine(plan, provider, ROOT, False, reference.NoBudget())
            done, latest = validated(items, eng)
            relevant = None if processes is None else [p for p in processes.splitlines()
                        if f"cli supervise --tag v3 --provider {provider}" in p]
            running = None if relevant is None else any(
                "--parts" not in p or part in p.split("--parts", 1)[1].split(" --", 1)[0].split() or
                part in p.split("--parts", 1)[1].split()[0].split(",") for p in relevant)
            status = "UNKNOWN" if running is None else "running" if running else "paused" if done else "not_started"
            # Plan-level ledger includes catalogue and both partitions: report its remaining campaign guard, not a split cost.
            spent, reserved, cap = campaigns[provider]
            table.append((f"{part.title()}/{provider}", f"{done}/{len(items)}", latest, status, None, None, cap - spent - reserved))

    print(f"UTC {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} | snapshot a32c2ac049df | valid cached requests")
    print(f"{'Dataset/provider':24} {'Valid/total':12} {'Last valid success UTC':21} {'State':12} {'Spent $':>9} {'Reserved $':>10} {'Left $':>9}")
    for name, count, latest, state, spent, reserved, left in table:
        fmt = lambda n: '-' if n is None else f'{n:.4f}'
        print(f"{name:24} {count:12} {latest:21} {state:12} {fmt(spent):>9} {fmt(reserved):>10} {left:9.4f}")
    print("Train Left = shard cap minus settled and open reservations; Val/Test Left = shared campaign guard headroom.")
    for provider, (spent, reserved, cap) in campaigns.items():
        print(f"Campaign {provider:8}: spent=${spent:.4f} reserved=${reserved:.4f} cap=${cap:.2f} left=${cap-spent-reserved:.4f}")
    keeper = "UNKNOWN" if processes is None else "RUNNING" if any("exec/keeper_v3.py" in p for p in processes.splitlines()) else "stopped"
    print(f"Keeper: {keeper}. Prices are ledger estimates; Opus CLI is subscription/list-equivalent usage.")
    completion = ROOT / "logs/codex_train_completion_20261203.json"
    if completion.exists():
        state = json.loads(completion.read_text())
        print(f"Train completion: {state['phase']}; Opus: {state.get('opus_status', '-')}; updated {state['at']}")
        if state.get("grok_blocker") or state.get("error"):
            print(f"Completion blocker: {state.get('grok_blocker') or state.get('error')}")
        if state["phase"].endswith("qc_written"):
            print(f"Train QC report: {state['qc_path']}")
    print("Live files can advance during this read. UNKNOWN means process/Docker inspection was unavailable.")


if __name__ == "__main__":
    main()
