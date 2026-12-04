"""Materialize a real daily Policy Extractor output in a NEW scratch directory, using cache only.

This integration helper needs event-extractor on PYTHONPATH. Production clustering never imports it.
Source runs/caches and research artifacts remain read-only. No provider client can be constructed here.
"""

import argparse
import json
import shutil
from pathlib import Path

from trade_risk_event_extractor import extractrun, runs, unified


def replay(source_data: Path, scratch: Path, day: str) -> dict:
    if scratch.exists():
        raise ValueError(f"scratch already exists: {scratch}")
    source_data, scratch = source_data.resolve(), scratch.resolve()
    if scratch.is_relative_to(source_data):
        raise ValueError("scratch must be outside the source data directory")
    source = source_data / "events/l3_event" / day
    dest = scratch / "events/l3_event" / day
    inputs = {}
    for name in ("dataset", "fulltext"):
        run, m = runs.current(source / name)
        runs.check(run, m)
        inputs[name] = (run, m)
    # First verify every eligible request key. The selected day must be complete in this cache; a missing key is an
    # error, never a reason to create a client or accept a partial selection.
    data = extractrun.load(source / "dataset", source / "fulltext")
    ids, _ = extractrun.select(data, "tiers", None, ("A_core", "B_adjacent"))
    cache_dir = source_data / "events/llm_cache"
    cache = extractrun.llm.Cache(cache_dir)
    missing = [a.article_id for a in extractrun.articles(data, ids)
               if cache.get(extractrun.llm.request_key(extractrun.request(a))) is None]
    if missing:
        raise ValueError(f"{len(missing)} eligible articles have no cached first response")
    for name, (run, m) in inputs.items():
        target = dest / name
        shutil.copytree(run, target / "runs" / m["run_id"])
        target.joinpath("CURRENT.json").write_text(json.dumps({"run_id": m["run_id"],
                                                              "manifest_sha256": runs.sha256(run / "manifest.json")}))

    def forbidden():
        raise AssertionError("cache-only replay must never create a provider client")

    m = extractrun.run("tiers", tiers=("A_core", "B_adjacent"), scope="policy", allow_live=False,
                       allow_large=True, dataset_dir=dest / "dataset", text_dir=dest / "fulltext",
                       out_dir=dest / "llm_extraction", cache_dir=cache_dir, client_factory=forbidden)
    if m["live"] or m["budget"]["spent_usd"] != 0 or any(
            m["stats"].get("status", {}).get(s, 0) for s in ("api_error", "invalid_output", "budget_stopped")):
        raise AssertionError("replay must be complete and free")
    er = runs.run_dir(dest / "llm_extraction", m["run_id"])
    u = unified.publish([er], dest / "event_mentions")
    report = {"day": day, "eligible_articles": len(ids), "cached_first_requests": len(ids),
              "extraction_run": m["run_id"], "unified_run": u["run_id"], "stats": m["stats"],
              "counts": u["counts"], "live": m["live"], "new_api_usd": m["budget"]["spent_usd"],
              "source_data": str(source_data), "scratch_data": str(scratch)}
    (scratch / "replay-report.json").write_text(json.dumps(report, indent=2))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-data", type=Path, required=True)
    p.add_argument("--scratch", type=Path, required=True)
    p.add_argument("--day", default="20261012")
    a = p.parse_args()
    print(json.dumps(replay(a.source_data, a.scratch, a.day), indent=2))


if __name__ == "__main__":
    main()
