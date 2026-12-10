"""One layer-3 day -> event mentions, for any day layer 3 has a selected run (`event-extractor day DAY`):

    inputs.main (event-input-v1)  ->  l3input.make (dataset and full-text runs)
    ->  extractrun.run per scope over its tiers  ->  unified.publish (one event_mentions run)

under <events_dir>/event_input/<day> and <events_dir>/l3_event/<day>/{dataset, fulltext, llm_extraction,
llm_extraction_disruption, event_mentions}. Each step keeps its selected run when nothing changed. Without live only
cached answers are used (a day never extracted is refused, as extract is); with live, paid requests within the
budget arguments of extractrun.run (max_cost_usd, ledger, ledger_cap_usd, endpoint, model).
"""

from pathlib import Path

from trade_risk_event_extractor import config, extractrun, inputs, l3input, runs, unified

VERSION = "event-input-v1"
TIERS = {"policy": ("A_core", "B_adjacent"), "disruption": ("D_core", "E_adjacent")}
OUT = {"policy": "llm", "disruption": "llm_disruption"}        # l3input.dirs keys


def day(day: str, live: bool = False, scopes: tuple[str, ...] = ("policy", "disruption"),
        events_dir: Path | None = None, gold_dir: Path | None = None, **extract) -> dict:
    E = Path(events_dir or config.DATA_DIR / "events")
    inputs.main(day, out_dir=E / "event_input", version=VERSION)
    l3input.make(day, policy_dir=E / "event_input", root=E / "l3_event", gold_dir=gold_dir, input_version=VERSION)
    d = l3input.dirs(day, E / "l3_event", VERSION)
    done = {}
    for s in scopes:
        kw = extract if s == "disruption" else {k: v for k, v in extract.items() if k not in ("model", "accept")}   # policy: frozen
        m = extractrun.run("tiers", tiers=TIERS[s], scope=s, allow_live=live, allow_large=True, allow_cost=live,
                           dataset_dir=d["dataset"], text_dir=d["text"], out_dir=d[OUT[s]], **kw)
        done[s] = runs.run_dir(d[OUT[s]], m["run_id"])
    u = unified.publish(list(done.values()), E / "l3_event" / day / "event_mentions")
    return {"day": day, "extraction_runs": {s: str(p) for s, p in done.items()}, "event_mentions_run": u["run_id"],
            "counts": u["counts"]}
