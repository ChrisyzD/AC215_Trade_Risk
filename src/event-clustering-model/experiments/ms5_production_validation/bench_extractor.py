"""B4 + B2: Extractor day-input rebuild time, and a full-day vs hourly cache-only extraction replay (both scopes).

Runs in the event-extractor image with no network. The source data folder is mounted read-only; every output goes under
--scratch, whose processed/ is a symlink to the source's. No provider client can be created: client_factory raises.
Cache hit rate = cached requests / requests over the runs; an article nobody answered stays api_error (allow_uncached).
"""

import argparse
import json
import time
from pathlib import Path

import pandas as pd

TIERS = {"policy": ("A_core", "B_adjacent"), "disruption": ("D_core", "E_adjacent")}
ACCEPT = {"policy": (), "disruption": ("deepseek",)}


def forbidden():
    raise AssertionError("cache-only benchmark must never create a provider client")


def extract(extractrun, d, scope, out, cache, **kw):
    t = time.monotonic()
    m = extractrun.run(scope=scope, allow_live=False, allow_large=True, dataset_dir=d["dataset"], text_dir=d["text"],
                       out_dir=out, cache_dir=cache, client_factory=forbidden, accept=ACCEPT[scope],
                       allow_uncached=True, sleep=lambda s: None, **kw)
    st = m["stats"]
    return {"seconds": round(time.monotonic() - t, 2), "articles": st["articles"], "status": st["status"],
            "mentions": st["mentions"], "requests": st["requests"], "cached_requests": st["cached_requests"],
            "live": m["live"], "new_usd": m["budget"]["spent_usd"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True, help="read-only data/dev")
    p.add_argument("--scratch", type=Path, required=True, help="new folder; becomes PROCESSOR_DATA_DIR")
    p.add_argument("--day", default="20261012")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    import os
    if a.scratch.exists():
        raise SystemExit(f"{a.scratch} exists")
    a.scratch.mkdir(parents=True)
    (a.scratch / "processed").symlink_to(a.source / "processed")
    os.environ["PROCESSOR_DATA_DIR"] = str(a.scratch)
    from trade_risk_event_extractor import extractrun, inputs, l3input, pipeline

    E, cache = a.scratch / "events", a.source / "events/llm_cache"
    t0 = time.monotonic()
    inputs.main(a.day, out_dir=E / "event_input", version=pipeline.VERSION)
    t1 = time.monotonic()
    l3input.make(a.day, policy_dir=E / "event_input", root=E / "l3_event", input_version=pipeline.VERSION)
    t2 = time.monotonic()
    d = l3input.dirs(a.day, E / "l3_event", pipeline.VERSION)
    report = {"day": a.day, "b4_input_rebuild": {"event_input_s": round(t1 - t0, 2), "dataset_fulltext_s": round(t2 - t1, 2),
                                                 "total_s": round(t2 - t0, 2)},
              "b2_full_day": {}, "b2_hourly": {}}
    data = extractrun.load(d["dataset"], d["text"])
    A = pd.read_parquet(d["dataset"] / "runs" / json.loads((d["dataset"] / "CURRENT.json").read_text())["run_id"]
                        / "articles.parquet")
    crawl = pd.to_datetime(A.set_index("article_id")["crawl_time"], utc=True)
    for scope, tiers in TIERS.items():
        report["b2_full_day"][scope] = extract(extractrun, d, scope, E / f"full_{scope}", cache, mode="tiers", tiers=tiers)
        ids, _ = extractrun.select(data, "tiers", None, tiers)
        hours = pd.Series(crawl.loc[list(ids)].dt.hour.values, index=list(ids))
        runs_ = []
        for h, g in hours.groupby(hours):
            r = extract(extractrun, d, scope, E / f"hourly_{scope}", cache, mode="ids", ids=sorted(g.index))
            runs_.append({"hour": int(h)} | r)
        tot = {k: sum(r[k] for r in runs_) for k in ("seconds", "articles", "mentions", "requests", "cached_requests")}
        report["b2_hourly"][scope] = {"runs": len(runs_), "empty_hours": 24 - len(runs_), "totals": tot,
                                      "max_articles_per_hour": max(r["articles"] for r in runs_),
                                      "seconds_per_run": {"max": max(r["seconds"] for r in runs_),
                                                          "mean": round(tot["seconds"] / len(runs_), 2)},
                                      "cache_hit_rate": round(tot["cached_requests"] / max(tot["requests"], 1), 4),
                                      "any_live": any(r["live"] for r in runs_),
                                      "new_usd": sum(r["new_usd"] for r in runs_), "per_hour": runs_}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({k: v for k, v in report.items() if k != "b2_hourly"} | {
        "b2_hourly": {s: {k: v for k, v in r.items() if k != "per_hour"} for s, r in report["b2_hourly"].items()}},
        indent=1, default=str))


if __name__ == "__main__":
    main()
