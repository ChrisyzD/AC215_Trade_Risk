"""Jev question lab: try a set of Jev questions on the two gold weeks and compare it with the others.

    uv sync --group jev
    export TYPESAFE_API_KEY=...                       # or put it in the repo-root .env
    uv run jev-lab list                               # question sets and their last results
    uv run jev-lab run v2_scope                       # baseline first: ~3,000 calls if nothing is cached
    uv run jev-lab run <your_set>                     # threshold picked on the tune week, scored on the test week
    uv run jev-lab leaderboard                        # rebuild experiments/LEADERBOARD.md from results/

Rules that keep the comparison fair: design and tune on 9/21 only, never look at 9/28 labels, and report the
first 9/28 score. Results go to experiments/results/<set>.json with the git commit, so they can be checked.
"""

import argparse
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from trade_risk_processor import repo
from trade_risk_processor.jev_lab import client, evaluate, gold, questions
from trade_risk_processor.jev_lab.inputs import state

PKG = Path(__file__).resolve()
SERVICE = PKG.parents[3]                       # src/data-processor
GOLD_DIR = Path(os.environ.get("JEV_LAB_GOLD_DIR") or
                repo.root() / "src" / "data-collector" / "dev" / "gold")
EXP = SERVICE / "experiments"
COST_PER_TOKEN = 4.4454 / 127_020_172          # from the team's TypeSafe usage page, Oct 18-20 (USD)


def _load_env() -> None:
    """Read TYPESAFE_API_KEY from the repo-root .env if it is not already set."""
    env = repo.root() / ".env"
    if "TYPESAFE_API_KEY" not in os.environ and env.exists():
        for line in env.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "TYPESAFE_API_KEY" and v.strip():
                os.environ["TYPESAFE_API_KEY"] = v.strip().strip('"').strip("'")


def _git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=SERVICE, check=True).stdout.strip()
    except Exception:
        return "unknown"


def score_week(mod, week: str, all_articles: bool, concurrency: int, call=None) -> tuple[pd.DataFrame, dict]:
    d = gold.load(GOLD_DIR, week)
    ask_rows = d if all_articles else d[d["coarse"]]
    states = [state(r, mod.INPUTS) for r in ask_rows.to_dict("records")]
    cache = EXP / "cache" / f"{mod.NAME}-{questions.fingerprint(mod)}.jsonl"
    res = client.ask(states, mod.QUESTIONS, cache, concurrency, call)
    by_key = res["answers"]
    scores, tags = {}, {}
    for idx, s in zip(ask_rows.index, states):
        a = by_key.get(client.key(s))
        if a is None:
            continue
        scores[idx] = float(mod.score(a))
        if hasattr(mod, "tags"):
            tags[idx] = mod.tags(a)
    d["score"] = pd.Series(scores, dtype=float)
    T = pd.DataFrame.from_dict(tags, orient="index")
    for c in T.columns:
        d[f"tag_{c}"] = T[c]
    return d, res


def cmd_run(args) -> None:
    _load_env()
    mod = questions.load(args.set)
    tune, r1 = score_week(mod, args.tune, args.all_articles, args.concurrency)
    test, r2 = score_week(mod, args.test, args.all_articles, args.concurrency)
    failed = r1["errors"] + r2["errors"]
    if failed:
        raise SystemExit(f"{failed} Jev calls failed; nothing was scored. Run again to retry them "
                         f"(the {r1['new_calls'] + r2['new_calls'] - failed} successful answers are cached).")
    t = args.threshold if args.threshold is not None else evaluate.pick_threshold(tune, args.target_recall,
                                                                                  not args.unweighted)
    tokens = r1["tokens"] + r2["tokens"]
    result = {
        "set": mod.NAME, "author": mod.AUTHOR, "description": mod.DESCRIPTION, "inputs": list(mod.INPUTS),
        "questions": list(mod.QUESTIONS), "fingerprint": questions.fingerprint(mod),
        "threshold_rule": ("fixed" if args.threshold is not None else
                           f"largest t with {'unweighted' if args.unweighted else 'weighted'} tune recall >= {args.target_recall}"),
        "tune_week": args.tune, "test_week": args.test, "all_articles": args.all_articles,
        "tune": evaluate.report(tune, t), "test": evaluate.report(test, t),
        "calls_this_run": r1["new_calls"] + r2["new_calls"], "errors": r1["errors"] + r2["errors"],
        "tokens_this_run": tokens, "est_cost_this_run_usd": round(tokens * COST_PER_TOKEN, 4),
        "git_commit": _git_sha(), "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    out = EXP / "results" / f"{mod.NAME}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    write_leaderboard()
    _print(result)
    print(f"\n-> {out.relative_to(SERVICE)}, experiments/LEADERBOARD.md")


def _print(r: dict) -> None:
    print(f"{r['set']} ({r['author']}): threshold {r['test']['threshold']:.3f}, "
          f"{r['calls_this_run']} new calls, {r['errors']} errors, ~${r['est_cost_this_run_usd']}")
    print(f"  {'':6s}{'kept/wk':>9s}{'recall_w':>10s}{'95% CI':>13s}{'recall':>8s}{'policy':>8s}{'disrupt':>8s}"
          f"{'prec_w':>8s}{'prec':>7s}")
    for w in ("tune", "test"):
        m = r[w]
        print(f"  {w:6s}{m['kept_per_week']:9,d}{m['recall_weighted']:10.2f}   "
              f"[{m['recall_weighted_ci95'][0]:.2f}-{m['recall_weighted_ci95'][1]:.2f}]"
              f"{m['recall_unweighted']:8.2f}{m['recall_policy_unweighted']:8.2f}{m['recall_disruption_unweighted']:8.2f}"
              f"{m['precision_weighted']:8.2f}{m['precision_unweighted']:7.2f}")
    if r["test"]["missed_relevant"]:
        print("  missed on test week:", *[f"    - {x}" for x in r["test"]["missed_relevant"][:8]], sep="\n")


def write_leaderboard() -> Path:
    rows = [json.loads(p.read_text()) for p in sorted((EXP / "results").glob("*.json"))]
    # A layer-2 filter is better when it loses almost nothing (test recall >= 0.95) and keeps fewer stories
    rows.sort(key=lambda r: (r["test"]["recall_unweighted"] < 0.95, r["test"]["kept_per_week"]))
    lines = ["# Jev question lab: leaderboard", "",
             "Generated by `uv run jev-lab leaderboard`. Threshold picked on the tune week, scored once on the test week.",
             "Sorted: sets with test recall >= 0.95 first, then fewer stories kept per week. `recall` is unweighted "
             "(1,500 sampled articles); `recall_w` is weighted to the whole week and is noisy.", "",
             "| set | author | questions | inputs | threshold | kept/week | recall | recall_w [95% CI] | policy | disruption "
             "| precision_w | category tag | sector tag | commit |",
             "|---|---|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        m = r["test"]
        lines.append(
            f"| {r['set']} | {r['author']} | {len(r['questions'])} | {', '.join(r['inputs'])} | {m['threshold']:.3f} "
            f"| {m['kept_per_week']:,} | {m['recall_unweighted']:.2f} | {m['recall_weighted']:.2f} "
            f"[{m['recall_weighted_ci95'][0]:.2f}-{m['recall_weighted_ci95'][1]:.2f}] | {m['recall_policy_unweighted']:.2f} "
            f"| {m['recall_disruption_unweighted']:.2f} | {m['precision_weighted']:.2f} "
            f"| {m.get('category_tag_correct', '')} | {m.get('sector_tag_matches_gold', '')} | {r['git_commit']} |")
    lines += ["", "Descriptions:", ""] + [f"- **{r['set']}**: {r['description']}" for r in rows]
    path = EXP / "LEADERBOARD.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


def cmd_list(args) -> None:
    for name in questions.available():
        res = EXP / "results" / f"{name}.json"
        tail = ""
        if res.exists():
            m = json.loads(res.read_text())["test"]
            tail = f"  test recall {m['recall_unweighted']:.2f}, kept/week {m['kept_per_week']:,}"
        print(f"{name}{tail}")


def main() -> None:
    p = argparse.ArgumentParser(prog="jev-lab", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="ask Jev on both gold weeks, pick the threshold, score, update the leaderboard")
    r.add_argument("set", help="question set name (a file in jev_lab/questions/)")
    r.add_argument("--tune", default=gold.TUNE_WEEK)
    r.add_argument("--test", default=gold.TEST_WEEK)
    r.add_argument("--target-recall", type=float, default=0.95)
    r.add_argument("--unweighted", action="store_true", help="pick the threshold on unweighted tune recall")
    r.add_argument("--threshold", type=float, help="use this threshold instead of picking one")
    r.add_argument("--all-articles", action="store_true", help="also ask Jev on articles layer 1 rejects")
    r.add_argument("--concurrency", type=int, default=50)
    r.set_defaults(func=cmd_run)
    sub.add_parser("list", help="question sets and their last test result").set_defaults(func=cmd_list)
    sub.add_parser("leaderboard", help="rebuild experiments/LEADERBOARD.md").set_defaults(
        func=lambda a: print(write_leaderboard()))
    b = sub.add_parser("build-inputs", help="add GKG Locations / Organizations to a gold week")
    b.add_argument("--week", required=True)
    b.add_argument("--clean-dir", type=Path, required=True, help="collector output, e.g. ../../data/clean/gkg")
    b.set_defaults(func=lambda a: gold.build_inputs(GOLD_DIR, a.week, a.clean_dir))
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
