"""Offline scoring CLI (no model call, no network; Development only).

    python -m trade_risk_processor.event_eval.cli score [--run RUN_DIR ...] [--out REPORT.json]
    python -m trade_risk_processor.event_eval.cli matches [--out MATCHES.json]

--run takes a clustering run directory holding student_assignments.parquet (full_llm, embedding baselines, the
storyline adapter, ...). Each run is scored on the same matched population. The report goes to --out (a new file;
an existing file is never overwritten) and a short summary to stdout.
"""

import argparse
import json
import sys
from pathlib import Path

from trade_risk_processor import config as proc
from trade_risk_processor.event_eval import score as sc


def _r(x):
    return None if x is None else round(float(x), 3)


def summary(rep: dict) -> dict:
    ex = rep["extraction"]
    s = {"population": rep["population"], "match_overrides": len(rep.get("match_overrides") or []),
         "overrides_human_approved": rep.get("overrides_human_approved"),
         "extraction": {k: {m: _r(ex[k][m]) for m in ("precision", "recall", "f1")} | {"f1_ci95": [
             _r(ex[k]["f1_ci95"]["lo"]), _r(ex[k]["f1_ci95"]["hi"])]} for k in ("full", "primary")},
         "extraction_errors": {"spurious": ex["errors"]["spurious_by_kind"], "missed": ex["errors"]["missed_by_kind"]}}
    for name, c in rep.get("runs", {}).items():
        cl = c["clustering"]
        s[name] = {
            "aligned": {k: {"n": v["n"], "pairwise_f1": _r(v["pairwise"]["f1"]),
                            "pair_p": _r(v["pairwise"]["precision"]),
                            "pair_r": _r(v["pairwise"]["recall"]), "bcubed_f1": _r(v["bcubed"]["f1"]),
                            "b3_p": _r(v["bcubed"]["precision"]), "b3_r": _r(v["bcubed"]["recall"]),
                            "b3_f1_ci95": [_r(v["bcubed_f1_ci95"]["lo"]), _r(v["bcubed_f1_ci95"]["hi"])]}
                        for k, v in cl["aligned"].items()},
            "end_to_end": {k: {e: _r(v[e]["f1"]) for e in ("E1", "E2", "E3")} | {
                "oracle_E2": _r(v["oracle_clustering_E2"]["f1"])} for k, v in cl["end_to_end"].items()},
            "merge_errors_by_reference_relation": cl["merge_errors_by_reference_relation"]}
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(prog="event_eval")
    ap.add_argument("cmd", choices=["score", "matches"])
    ap.add_argument("--run", action="append", default=[], help="clustering run dir (repeatable)")
    ap.add_argument("--data-dir", default=str(proc.DATA_DIR))
    ap.add_argument("--out", help="write the full report here (must not exist)")
    ap.add_argument("--overrides", help="JSON list of adjudicated matches (see score.prepare)")
    a = ap.parse_args(argv)
    dd = Path(a.data_dir)
    ov = json.loads(Path(a.overrides).read_text()) if a.overrides else None
    if a.out and Path(a.out).exists():
        sys.exit(f"refused: {a.out} exists (reports are never overwritten)")
    if a.cmd == "matches":
        P = sc.prepare(dd, overrides=ov)
        rep = {"tau": P["tau"], "ambiguous": P["ambiguous"], "overrides": P["overrides"],
               "matches": [{"pred": p, "ref": r} for p, r in sorted(P["twin"].items())],
               "adjudicate": P["adjudicate"], "candidates": P["candidates"]}
        out = {"matched": len(P["twin"]), "adjudicate": len(P["adjudicate"]), "ambiguous": P["ambiguous"]}
    else:
        base = sc.score(dd, overrides=ov)
        rep = {**base, "runs": {}}
        for r in a.run:
            one = sc.score(dd, Path(r), overrides=ov)
            meta = one["clustering_run"]
            rep["runs"][f"{meta['method'] or 'run'}:{str(meta['run_id'])[-6:]}"] = {
                "clustering_run": one["clustering_run"], "clustering": one["clustering"]}
        out = summary(rep)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
