"""Reproducible Development comparison report (offline): every clustering run on the same matched population, under
the original lexical matching and, separately and labelled, under proposed match overrides; the ambiguous matches with
their evidence and the consequence of each decision; integrity checks; LLM calls, cost and latency from the manifests.

    python -m trade_risk_processor.event_eval.compare --run DIR [--run DIR ...] [--overrides FILE] --out DIR

Nothing is tuned here. Proposed overrides are never applied to the primary columns.
"""

import argparse
import json
import sys
from pathlib import Path

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_eval import data, score as sc
from trade_risk_processor.event_eval.matching import jaccard, token_f1

WARM_MIN = 10        # below this many warm queries, Recall@K is reported as not informative


def _r(x, n=3):
    return None if x is None else round(float(x), n)


def run_meta(run_dir: Path) -> dict:
    """Integrity, LLM calls, cost and latency of one run, from its own manifest."""
    m = json.loads((run_dir / runs.MANIFEST).read_text())
    meta = {"run_id": m["run_id"], "method": m.get("method"), "detail": m.get("method_detail"),
            "manifest_sha256": runs.sha256(run_dir / runs.MANIFEST), "outputs_valid": runs.valid(run_dir, m),
            "extraction_pin_ok": m.get("pins", {}).get("extraction", {}).get("run_id") ==
            data.PINS["extraction"]["run_id"],
            "protocol_pin_ok": m.get("pins", {}).get("protocol", {}).get("manifest_sha256") ==
            data.PINS["protocol"]["manifest_sha256"], "live": m.get("live")}
    if m.get("dataset") == "full_llm_stability":
        ok = [x for x in m["attempts"] if x["status"] != "api_error"]
        meta |= {"llm_calls": len(ok), "cost_usd_measured": m["cost_this_run_usd"],
                 "latency_s": round(sum(m["latency_ms"]) / 1000, 1), "wall_s": m["wall_seconds"],
                 "model": m["settings"]["model"], "clusters": m["stats"]["clusters"],
                 "settings": f"{m['experiment']}: seed {m['config']['seed']}, shuffle {m['config']['shuffle']}",
                 "first_attempt_valid": m["attempts"][0]["status"] == "valid"}
    elif m.get("method") == "full_llm":
        meta |= {"llm_calls": m["budget"]["requests_sent"], "cost_usd_measured": m["budget"]["cost_this_run_usd"],
                 "latency_s": round(sum(m["usage"]["latency_ms"]) / 1000, 1), "wall_s": m["usage"]["wall_seconds"],
                 "model": m["settings"]["model"], "settings": f"thinking {m['settings']['thinking_level']}, "
                 f"seed {m['settings']['seed']}", "clusters": m["stats"]["clusters"],
                 "note": "1 request + 1 repair; the namespace also spent $0.556704 on a failed HIGH-thinking run"}
    elif m.get("method") == "encoder_only":
        s = m["settings"]
        meta |= {"llm_calls": 0, "cost_usd_measured": 0.0, "model": f"{s['model']} @ {str(s['model_snapshot'])[:8]}",
                 "settings": f"{s['variant']}, cosine {s['threshold']}, {s['link']} link, K {s['k']}",
                 "clusters": m["stats"]["clusters"], "selection": m.get("selection")}
    elif m.get("method") == "encoder_selective_llm":
        meta |= {"llm_calls": m["usage"]["requests"], "attempts": m["usage"]["attempts"],
                 "cost_usd_measured": m["budget"]["cost_this_run_usd"],
                 "latency_s": round(sum(m["usage"]["latency_ms_new"]) / 1000, 1), "wall_s": m["usage"]["wall_seconds"],
                 "model": m["settings"]["llm"]["model"], "clusters": m["stats"]["clusters"],
                 "routes": m["stats"]["routes"]}
        rt = m["settings"]["routing"]
        meta["settings"] = (f"{rt['variant']}, accept >= {rt['accept_hi']}, "
                            f"LLM band [{rt['reject_lo']}, {rt['accept_hi']})")
    return meta


def _row(cl: dict) -> dict:
    a = cl["aligned"]["full/exclude_uncertain"]
    b = cl["aligned"]["full/uncertain_as_assigned"]
    e = cl["end_to_end"]["full/exclude_uncertain"]
    d = a["diagnostics"]
    return {"n": a["n"], "pair_p": _r(a["pairwise"]["precision"]), "pair_r": _r(a["pairwise"]["recall"]),
            "pair_f1": _r(a["pairwise"]["f1"]), "b3_p": _r(a["bcubed"]["precision"]),
            "b3_r": _r(a["bcubed"]["recall"]), "b3_f1": _r(a["bcubed"]["f1"]),
            "b3_f1_ci": [_r(a["bcubed_f1_ci95"]["lo"]), _r(a["bcubed_f1_ci95"]["hi"])],
            "as_assigned_pair_f1": _r(b["pairwise"]["f1"]), "as_assigned_b3_f1": _r(b["bcubed"]["f1"]),
            "E2_f1": _r(e["E2"]["f1"]), "oracle_E2": _r(e["oracle_clustering_E2"]["f1"]),
            "impure_clusters": d["over_merge"]["impure_pred_clusters"],
            "largest_impure": d["over_merge"]["largest_impure_size"],
            "split_events": d["over_split"]["gold_events_split"],
            "fragments_per_event": _r(d["over_split"]["mean_fragments_per_gold_event"]),
            "as_assigned_impure": b["diagnostics"]["over_merge"]["impure_pred_clusters"],
            "as_assigned_split": b["diagnostics"]["over_split"]["gold_events_split"]}


def ambiguous_cases(data_dir: Path, run_dirs: list[Path], proposed: list[dict]) -> list[dict]:
    """Each ambiguous match: evidence, the alternative, the proposal, and every run's metrics under each choice."""
    P = sc.prepare(data_dir)
    R = P["RM"].set_index("reference_mention_id")
    X = P["XM"].set_index("event_mention_id")
    prop_preds = {o["pred"] for o in proposed}

    def ev(pid, rid):
        return {"jaccard_chunks": _r(jaccard(X.at[pid, "supporting_chunk_ids"], R.at[rid, "supporting_chunk_ids"])),
                "desc_token_f1": _r(token_f1(X.at[pid, "description"], R.at[rid, "description"]))}

    out = []
    for amb in P["ambiguous"]:
        alt = [{"pred": r["pred"], "ref": r["ref"], "status": "alternative"} for r in amb["rivals"]]
        alt_preds = {o["pred"] for o in alt}
        if amb["pred"] not in alt_preds:
            alt.append({"pred": amb["pred"], "ref": None, "status": "alternative"})
        prop = [o for o in proposed if o["pred"] in ({amb["pred"]} | alt_preds)]
        case = {"article_id": amb["article_id"],
                "assigned": {"pred": amb["pred"], "ref": amb["ref"], "score": _r(amb["score"]),
                             **ev(amb["pred"], amb["ref"]), "pred_description": X.at[amb["pred"], "description"],
                             "ref_description": R.at[amb["ref"], "description"],
                             "ref_event": R.at[amb["ref"], "reference_event_id"],
                             "ref_status": R.at[amb["ref"], "status"]},
                "rivals": [{"pred": r["pred"], "ref": r["ref"], "score": _r(r["score"]), **ev(r["pred"], r["ref"]),
                            "pred_description": X.at[r["pred"], "description"],
                            "ref_description": R.at[r["ref"], "description"]} for r in amb["rivals"]],
                "proposal": prop or "keep the lexical assignment",
                "proposal_status": sorted({o.get("status") for o in prop}) if prop else ["keep"],
                "in_proposed_file": bool(prop_preds & ({amb["pred"]} | alt_preds)), "consequence": {}}
        for rd in run_dirs:
            meta = run_meta(rd)
            name = f"{meta['method']}:{meta['run_id'][-6:]}"
            keep = _row(sc.score(data_dir, rd)["clustering"])
            switch = _row(sc.score(data_dir, rd, overrides=alt)["clustering"])
            case["consequence"][name] = {k: {"keep": keep[k], "alternative": switch[k]}
                                         for k in ("pair_f1", "b3_f1", "as_assigned_b3_f1", "E2_f1", "split_events",
                                                   "impure_clusters")}
        out.append(case)
    return out


def build(data_dir: Path, run_dirs: list[Path], proposed: list[dict] | None, sweep: Path | None = None) -> dict:
    base = sc.score(data_dir)
    rep = {"status": sc.STATUS_NOTE, "pins": data.pin_record(data_dir), "tau": base["tau"],
           "population": base["population"],
           "extraction": {k: {m: _r(base["extraction"][k][m]) for m in ("precision", "recall", "f1")} |
                          {"f1_ci": [_r(base["extraction"][k]["f1_ci95"]["lo"]),
                                     _r(base["extraction"][k]["f1_ci95"]["hi"])]} for k in ("full", "primary")},
           "extraction_errors": {"spurious": base["extraction"]["errors"]["spurious_by_kind"],
                                 "missed": base["extraction"]["errors"]["missed_by_kind"]},
           "runs": {}, "proposed_overrides": proposed or [],
           "proposed_overrides_human_approved": bool(proposed) and all(o.get("status") == "human_approved"
                                                                       for o in proposed)}
    for rd in run_dirs:
        meta = run_meta(rd)
        name = f"{meta['method']}:{meta['run_id'][-6:]}"
        orig = sc.score(data_dir, rd)["clustering"]
        entry = {"meta": meta, "original": _row(orig),
                 "pair_relations": orig["merge_errors_by_reference_relation"],
                 "unassigned": orig["unassigned_population_mentions"]}
        if proposed:
            entry["proposed"] = _row(sc.score(data_dir, rd, overrides=proposed)["clustering"])
        rep["runs"][name] = entry
    rep["ambiguous_cases"] = ambiguous_cases(data_dir, run_dirs, proposed or [])
    if sweep and Path(sweep).exists():
        sw = json.loads(Path(sweep).read_text())
        rep["retrieval"] = {k: {vk: {kk: v[vk][kk] for kk in ("warm", "cold_start", "recall@5", "recall@10", "mrr")}
                                for vk in ("stream_excl_same_batch", "offline_whole_day")}
                            for k, v in sw["retrieval"].items()}
        rep["retrieval_informative"] = all(v["stream_excl_same_batch"]["warm"] >= WARM_MIN
                                           for v in rep["retrieval"].values())
    return rep


def markdown(rep: dict, extra: dict | None = None) -> str:
    L = ["# Development comparison (silver reference, provisional)", "",
         f"Status: {rep['status']}. Matching tau: {rep['tau']}.", "",
         f"Population: {rep['population']['reference_annotated_articles']} reference-annotated articles of "
         f"{rep['population']['development_articles']}; {rep['population']['reference_mentions']} reference / "
         f"{rep['population']['predicted_mentions']} predicted mentions, {rep['population']['matched']} matched; "
         f"{rep['population']['reference_uncertain_mentions']} reference mentions uncertain; "
         f"{rep['population']['ambiguous_matches']} ambiguous matches.", "",
         f"Shared extraction (full scope): P {rep['extraction']['full']['precision']}, R "
         f"{rep['extraction']['full']['recall']}, F1 {rep['extraction']['full']['f1']} "
         f"(95% CI {rep['extraction']['full']['f1_ci']}). Errors: {rep['extraction_errors']}.", ""]
    cols = ["pair_p", "pair_r", "pair_f1", "b3_p", "b3_r", "b3_f1", "b3_f1_ci", "as_assigned_b3_f1", "E2_f1",
            "oracle_E2", "impure_clusters", "split_events", "fragments_per_event"]
    for which, title in (("original", "Original lexical matching (primary)"),
                         ("proposed", "Proposed overrides (NOT human-approved; sensitivity only)")):
        if not any(which in r for r in rep["runs"].values()):
            continue
        L += [f"## {title}", "", "Aligned population, uncertain reference mentions excluded (n = "
              f"{next(iter(rep['runs'].values()))[which]['n']}); E2 = strict end-to-end B-cubed.", "",
              "| run | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
        for name, r in rep["runs"].items():
            L.append(f"| {name} | " + " | ".join(str(r[which][c]) for c in cols) + " |")
        L.append("")
    L += ["## Calls, cost, latency", "", "| run | LLM calls | measured cost USD | latency | clusters | settings |",
          "|---|---|---|---|---|---|"]
    for name, r in rep["runs"].items():
        m = r["meta"]
        lat = f"{m.get('latency_s')} s LLM ({m.get('wall_s')} s wall)" if "latency_s" in m else m.get("latency", "-")
        L.append(f"| {name} | {m.get('llm_calls')} | {m.get('cost_usd_measured')} | {lat} | {m.get('clusters')} | "
                 f"{m.get('settings', '')} |")
    for k, v in (extra or {}).items():
        L.append(f"| {k} | {v.get('llm_calls')} | {v.get('cost')} | {v.get('latency')} | {v.get('clusters', '-')} | "
                 f"{v.get('settings', '')} |")
    L += ["", "## Ambiguous matches", ""]
    for i, c in enumerate(rep["ambiguous_cases"], 1):
        a = c["assigned"]
        L += [f"### Case {i}: article `{c['article_id']}`", "",
              f"- Assigned (lexical): `{a['pred'].split(':')[1]}` -> `{a['ref'].split(':')[-1]}`, score {a['score']} "
              f"(chunk Jaccard {a['jaccard_chunks']}, description F1 {a['desc_token_f1']}); reference event "
              f"`{a['ref_event']}` ({a['ref_status']})",
              f"  - predicted: {a['pred_description']}", f"  - reference: {a['ref_description']}"]
        for rv in c["rivals"]:
            L += [f"- Rival: `{rv['pred'].split(':')[1]}` -> `{rv['ref'].split(':')[-1]}`, score {rv['score']} "
                  f"(chunk Jaccard {rv['jaccard_chunks']}, description F1 {rv['desc_token_f1']})",
                  f"  - predicted: {rv['pred_description']}", f"  - reference: {rv['ref_description']}"]
        L += [f"- Proposal: {c['proposal'] if isinstance(c['proposal'], str) else 'switch to the rival'} "
              f"(status {c['proposal_status']})", "",
              "| run | metric | keep lexical | switch to rival |", "|---|---|---|---|"]
        for run, cons in c["consequence"].items():
            for k, v in cons.items():
                if v["keep"] != v["alternative"]:
                    L.append(f"| {run} | {k} | {v['keep']} | {v['alternative']} |")
        if not any(v["keep"] != v["alternative"] for cons in c["consequence"].values() for v in cons.values()):
            L.append("| (all runs) | every metric | unchanged | unchanged |")
        L.append("")
    if "retrieval" in rep:
        L += ["## Candidate Recall@K (BGE-small vectors)", "",
              f"Informative: {rep['retrieval_informative']} (needs >= {WARM_MIN} warm queries per setting).", "",
              "| variant / reference treatment | warm (stream) | R@5 | R@10 | MRR | warm (offline) | R@5 offline |",
              "|---|---|---|---|---|---|---|"]
        for k, v in rep["retrieval"].items():
            s, o = v["stream_excl_same_batch"], v["offline_whole_day"]
            L.append(f"| {k} | {s['warm']} | {_r(s['recall@5'])} | {_r(s['recall@10'])} | {_r(s['mrr'])} | "
                     f"{o['warm']} | {_r(o['recall@5'])} |")
        L.append("")
    L += ["## Integrity", "", "| run | manifest SHA-256 | outputs valid | extraction pin | protocol pin |",
          "|---|---|---|---|---|"]
    for name, r in rep["runs"].items():
        m = r["meta"]
        L.append(f"| {name} | `{m['manifest_sha256'][:16]}` | {m['outputs_valid']} | {m['extraction_pin_ok']} | "
                 f"{m['protocol_pin_ok']} |")
    L += ["", "## Disclosures", "",
          "- Silver reference (Gemini 4 Argon), not human-verified; 25 articles; 5 SAME_EVENT reference pairs in the "
          "aligned population with uncertain mentions excluded. Differences between runs are inside the bootstrap "
          "intervals; nothing here supports a claim of superiority or generalisation.",
          "- BGE-small configurations (variant, threshold) and B1 routing thresholds were chosen on this same "
          "Development set (in-sample). The plateau BGE run was picked after looking at the sweep under the original "
          "matching; no configuration was selected using the proposed overrides.",
          "- Matching is lexical (protocol section 3) and provisional; one ambiguous case changes the ranking.",
          "- The largest reference event (EU-China hybrid vehicles, 5 mentions) is `uncertain` and is excluded from "
          "the primary aligned score; see the as-assigned column.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="event_eval.compare")
    ap.add_argument("--run", action="append", required=True)
    ap.add_argument("--overrides")
    ap.add_argument("--sweep", help="embed_baseline sweep report (for Recall@K)")
    ap.add_argument("--extra", help="JSON: rows for runs not yet executed (planned calls, estimated cost)")
    ap.add_argument("--data-dir", default=str(proc.DATA_DIR))
    ap.add_argument("--out", required=True, help="new folder for report.json and report.md")
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        sys.exit(f"refused: {out} exists")
    proposed = json.loads(Path(a.overrides).read_text()) if a.overrides else None
    rep = build(Path(a.data_dir), [Path(r) for r in a.run], proposed, Path(a.sweep) if a.sweep else None)
    extra = json.loads(Path(a.extra).read_text()) if a.extra else None
    rep["extra_rows"] = extra
    out.mkdir(parents=True)
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    (out / "report.md").write_text(markdown(rep, extra))
    print(out / "report.md")


if __name__ == "__main__":
    main()
