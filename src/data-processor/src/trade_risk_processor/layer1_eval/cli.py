"""layer1-eval: freeze weekly frames and Jev answers, then score layer-1 methods on them.

    uv sync --group jev
    uv run layer1-eval build-frame --week 20260921      # deduped week with every GKG field (needs clean batches)
  tune weeks (Jev design):
    uv run layer1-eval design --week 20260921           # coarse-hit rows + a random sample of the coarse-miss rows
    uv run layer1-eval gold-map --week 20260921         # link the gold week, check the copied rules
    uv run layer1-eval jev --pilot 2000                 # time and price a small run first
    uv run layer1-eval jev --week 20260921              # Jev on every design row, then freeze the scores
    uv run layer1-eval jev-repeat --week 20260921       # ask 500 again: how stable are Jev's positives?
    uv run layer1-eval label-sample --version 3         # stratified sample of design rows (1, then 2, then 3)
    uv run layer1-eval label-batches --version 3 --workdir DIR   # blind batches of the titles new in that version
    uv run layer1-eval label-ingest --version 3 --workdir DIR    # check the labeller's output, freeze the labels
  a new week, e.g. the test week (Jev-free design):
    uv run layer1-eval screen-check-batches --workdir DIR   # first, test the screen on tune-week relevant + none titles
    uv run layer1-eval screen-check-ingest --workdir DIR    # its yes rates: experiments/layer1/screen_check.json
    uv run layer1-eval screen-sample --week W           # phase 1: random samples of coarse-hit and coarse-miss
    uv run layer1-eval screen-batches --week W --workdir DIR     # blind loose screen of the coarse-miss sample
    uv run layer1-eval screen-ingest --week W --workdir DIR      # check and freeze the screen answers
    uv run layer1-eval label-sample --week W            # phase 2: all screen yes, a sample of the no's, coarse-hit
    uv run layer1-eval label-batches --week W --workdir DIR; uv run layer1-eval label-ingest --week W --workdir DIR
  mining weeks (20261005, 20261012; the same Jev-free steps, a larger coarse-miss sample), then:
    uv run layer1-eval mine-table --week W              # labelled rows + every frame field (local, frozen)
    uv run layer1-eval mine-summary                     # experiments/layer1/MINING_WEEKS.md
  scoring:
    uv run layer1-eval review-export                    # every coarse-miss relevant/borderline title, for a human check
    uv run layer1-eval eval <method>                    # tune weeks: metrics, selection checklist, leaderboard
    uv run layer1-eval eval <method> --final            # the sealed test week: at most 3 methods, once each
    uv run layer1-eval compare <a> <b>
    uv run layer1-eval leaderboard
    uv run layer1-eval baseline-report
    uv run layer1-eval verify                           # sha256 of every frozen file
"""

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor.layer1_eval import (config, design, frame, gold, jev, label, manifest, methods, mine,
                                               report, rules, screen)
from trade_risk_processor.layer1_eval.evaluate import MAIN, Evaluator, load_week


def cmd_build_frame(a) -> None:
    out = config.frame_path(a.week)
    manifest.guard(out)
    info = frame.build(a.week, a.clean_dir or config.clean_dir(), out, a.allow_missing)
    print(json.dumps(manifest.register(out, **info), indent=1))


def cmd_design(a) -> None:
    out = config.design_path(a.week)
    manifest.guard(out)
    manifest.require(config.frame_path(a.week))
    D, info = design.draw(frame.load(a.week, rules.COMPONENT_COLUMNS), a.n_dropped, a.seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    D.to_parquet(out, index=False)
    print(json.dumps(manifest.register(out, week=a.week, **info), indent=1))


def cmd_gold_map(a) -> None:
    out = config.gold_map_path(a.week)
    manifest.guard(out)
    manifest.require(config.frame_path(a.week))
    M, info = gold.build_map(a.week)
    out.parent.mkdir(parents=True, exist_ok=True)
    M.to_parquet(out, index=False)
    print(json.dumps(manifest.register(out, **info), indent=1))


def cmd_jev(a) -> None:
    config.load_env()
    if a.pilot:
        res = jev.pilot(a.week or list(config.TUNE_WEEKS), a.pilot, a.seed, a.concurrency)
        (config.EXP / "jev_pilot.json").write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps(res, indent=1))
        return
    for w in a.week or []:
        out, cache = config.scores_path(w), config.jev_cache(w, jev.FINGERPRINT)
        manifest.guard(out)
        manifest.require(config.design_path(w))
        D = pd.read_parquet(config.design_path(w))
        sts = jev.design_states(w, D)
        print(f"{w}: {len(sts):,} design rows")
        r = jev.ask(sts, cache, a.concurrency)
        if r["errors"]:
            raise SystemExit(f"{r['errors']} Jev calls failed; run again to retry them (the rest are cached)")
        S = jev.scores(w, r["answers"], sts, D)
        if S["score"].isna().any():
            raise SystemExit(f"{int(S['score'].isna().sum())} design rows have no answer; run again")
        out.parent.mkdir(parents=True, exist_ok=True)
        S.to_parquet(out, index=False)
        info = {"week": w, "question_set": "v2_scope", "fingerprint": jev.FINGERPRINT, "inputs": list(jev.V2.INPUTS)}
        manifest.register(cache, kind="jev_cache", rows=len(cache.read_text().splitlines()), **info)
        print(json.dumps(manifest.register(out, kind="jev_scores", rows=len(S), new_calls=r["new_calls"],
                                           tokens_this_run=r["tokens"], seconds=r["seconds"], **info), indent=1))


def cmd_jev_repeat(a) -> None:
    config.load_env()
    cache = config.jev_cache(a.week, jev.FINGERPRINT, repeat=True)
    manifest.guard(cache)
    manifest.require(config.scores_path(a.week))
    D = pd.read_parquet(config.design_path(a.week))
    take = D.iloc[np.sort(np.random.default_rng(a.seed).choice(len(D), size=a.n, replace=False))]
    sts = jev.design_states(a.week, take)
    r = jev.ask(sts, cache, a.concurrency)
    if r["errors"]:
        cache.unlink(missing_ok=True)
        raise SystemExit(f"{r['errors']} repeat calls failed; the repeat cache was removed, run again")
    second = jev.scores(a.week, r["answers"], sts, take).set_index("row_id")
    first = pd.read_parquet(config.scores_path(a.week)).set_index("row_id").loc[second.index]
    d = (first["score"] - second["score"]).abs()
    res = {"week": a.week, "n": len(second), "seed": a.seed,
           "agree": {str(t): float(((first["score"] >= t) == (second["score"] >= t)).mean())
                     for t in (config.T_REF, config.T_REF_ALSO)},
           "positives_first_second": {str(t): [int((first["score"] >= t).sum()), int((second["score"] >= t).sum())]
                                      for t in (config.T_REF, config.T_REF_ALSO)},
           "category_tag_agree": float((first["tag_category"] == second["tag_category"]).mean()),
           "abs_diff_median": float(d.median()), "abs_diff_p95": float(d.quantile(0.95)), "abs_diff_max": float(d.max())}
    manifest.register(cache, kind="jev_repeat_cache", week=a.week, rows=len(second), fingerprint=jev.FINGERPRINT)
    (config.EXP / f"jev_repeat_{a.week}.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def _weeks(final: bool) -> list[str]:
    return [config.TEST_WEEK] if final else list(config.TUNE_WEEKS)


def _t_refs(t: float) -> tuple:
    return tuple(dict.fromkeys((t, config.T_REF_ALSO)))


FINAL_MAX = 3


def _check_final(name: str) -> None:
    """At most FINAL_MAX methods ever reach the test week, each once, and only after their tune-week evaluation."""
    done = [r["method"] for r in report.final_log()]
    if name in done:
        raise SystemExit(f"{name} was already scored on the test week; each method runs there once")
    if len(set(done)) >= FINAL_MAX:
        raise SystemExit(f"{FINAL_MAX} methods have been scored on the test week ({', '.join(sorted(set(done)))}); "
                         "no more can enter")
    tune = report.RESULTS / f"{name}.json"
    if not tune.exists():
        raise SystemExit(f"evaluate {name} on the tune weeks first (layer1-eval eval {name})")
    if not json.loads(tune.read_text())["selection"]["eligible"]:
        print(f"note: {name} is not eligible on the tune weeks; scoring it on the test week anyway")


def cmd_eval(a) -> None:
    mod = methods.load(a.method)
    if a.final:
        _check_final(a.method)
    ev = Evaluator(_weeks(a.final), (), a.n_boot)
    res = report.write_method(a.method, mod, ev, ev.run(mod), a.final)
    if a.final:
        report.log_final(res)
    else:
        report.write_leaderboard()
    print((report.RESULTS / f"{a.method}{'.final' if a.final else ''}.md").read_text())


def cmd_compare(a) -> None:
    ev = Evaluator(_weeks(a.final), (a.t_ref,), a.n_boot)
    ref = a.ref or MAIN
    if ref not in ev.refs:
        raise SystemExit(f"no reference '{ref}' here; available: {', '.join(ev.refs)}")
    ma, mb = methods.load(a.a), methods.load(a.b)
    ka, kb = ev.keep(ma, ev.run(ma)), ev.keep(mb, ev.run(mb))
    if ka is None or kb is None:
        raise SystemExit("compare needs keep decisions: give score methods a THRESHOLD")
    res = {"a": a.a, "b": a.b, "fingerprints": [methods.fingerprint(ma), methods.fingerprint(mb)], "weeks": ev.weeks,
           **ev.compare(ka, kb, ref)}
    out = report.RESULTS / f"compare_{a.a}_vs_{a.b}{'.final' if a.final else ''}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report._jsonable(res), indent=1) + "\n")
    print(json.dumps(report._jsonable(res), indent=1))


def cmd_baseline(a) -> None:
    ev = Evaluator(config.TUNE_WEEKS, _t_refs(a.t_ref), a.n_boot)
    out = config.EXP / "BASELINE_REPORT.md"
    out.write_text(report.baseline_report(ev))
    print(f"-> {out.relative_to(config.SERVICE)}, LEADERBOARD.md")


def cmd_leaderboard(a) -> None:
    win = report.write_leaderboard()
    print((config.EXP / "LEADERBOARD.md").read_text())
    print(f"winner: {win or 'none yet'}")


def cmd_label_sample(a) -> None:
    if a.week:                                          # Jev-free design, after the screen: phase 2
        _new_week(a.week)
        out = config.label_file(a.week, "sample.parquet")
        manifest.guard(out)
        p1, sc = config.screen_file(a.week, "phase1.parquet"), config.screen_file(a.week, "screen.parquet")
        for p in (p1, sc):
            manifest.require(p)
        S, info = screen.phase2(pd.read_parquet(p1), pd.read_parquet(sc), a.seed)
        if a.week in config.WEEK_LABEL_ROUND:
            info["round"], info["why"] = config.WEEK_LABEL_ROUND[a.week]
    else:
        D = pd.concat([load_week(w) for w in config.TUNE_WEEKS], ignore_index=True)
        out = config.label_sample_path(a.version)
        manifest.guard(out)
        if a.version == 1:
            S, info = label.draw(D, a.seed)
        else:
            prev = config.label_sample_path(a.version - 1)
            manifest.require(prev)
            S, info = label.extend(pd.read_parquet(prev), D, a.seed + a.version - 1, a.version)
    out.parent.mkdir(parents=True, exist_ok=True)
    S.to_parquet(out, index=False)
    print(json.dumps(manifest.register(out, **info), indent=1))


def _label_round(a) -> dict:
    """Files of one labelling round: the tune weeks' sample version (titles new in it) or one Jev-free week."""
    if a.week:
        f = lambda n: config.label_file(a.week, n)                      # noqa: E731
        return {"sample": f("sample.parquet"), "map": f("batch_map.parquet"), "archive": f("batches"),
                "labels": f("labels.parquet"), "earlier": [], "tag": "",
                "consistency": f"label_consistency_{f('labels.parquet').stem.replace('labels', a.week)}.json"}
    v = a.version
    return {"sample": config.label_sample_path(v), "map": config.batch_map_path(v), "archive": config.batch_archive(v),
            "labels": config.labels_path(v), "earlier": [config.labels_path(v - 1)] if v > 2 else [],
            "tag": f"v{v}" if v > 2 else "", "consistency": "label_consistency.json" if v <= 2 else
            f"label_consistency_v{v}.json"}


def _round_titles(r: dict) -> tuple[pd.DataFrame, pd.DataFrame, list[pd.DataFrame]]:
    """(whole sample, titles first labelled in this round, earlier rounds' labels)."""
    for p in (r["sample"], *r["earlier"]):
        manifest.require(p)
    S = pd.read_parquet(r["sample"])
    old = [pd.read_parquet(p) for p in r["earlier"]]
    done = set().union(*(set(t["label_id"]) for t in old))
    return S, S[~S["label_id"].isin(done)], old


def cmd_label_batches(a) -> None:
    r = _label_round(a)
    manifest.guard(r["map"])
    _, new, _ = _round_titles(r)
    M = label.make_batches(new, a.workdir, a.seed, r["tag"], a.batch_size)
    M.to_parquet(r["map"], index=False)
    info = {"kind": "batch_map", "rows": len(M), "titles": len(new), "batches": int(M["batch"].nunique()),
            "repeat_titles": int(M["repeat"].sum()), "seed": a.seed, "batch_size": a.batch_size}
    print(json.dumps(manifest.register(r["map"], **info), indent=1))
    print(f"batch files in {a.workdir}: guideline.md, instructions.md, in/*.json; answers go to out/<batch>.jsonl")


def _answers(M: pd.DataFrame, workdir: Path, check) -> tuple[dict, dict]:
    """Every batch's answers checked with check(path, ids); (records by blind id, model by batch), or exit."""
    models = json.loads((workdir / "models.json").read_text())
    recs, bad = {}, {}
    for b, g in M.groupby("batch"):
        rs, problems = check(workdir / "out" / f"{b}.jsonl", g["blind_id"].tolist())
        if problems or b not in models:
            bad[b] = problems or ["no model recorded in models.json"]
        recs.update({x["id"]: x for x in rs})
    if bad:
        for b, p in sorted(bad.items()):
            print(f"{b}: " + "; ".join(p[:5]))
        raise SystemExit(f"{len(bad)} batches need to be answered again")
    return recs, models


def cmd_label_ingest(a) -> None:
    if a.week and not a.effort:
        raise SystemExit("--effort is required for a week's labels (the reasoning effort the labellers ran at)")
    r = _label_round(a)
    manifest.guard(r["labels"])
    manifest.require(r["map"])
    M = pd.read_parquet(r["map"])
    recs, models = _answers(M, a.workdir, label.check_batch)
    S, new, old = _round_titles(r)
    T = label.carry(S, *old, label.table(new, M, recs, models))
    if a.week:                                          # the tune weeks' labels predate this column (all xhigh)
        T["llm_effort"] = a.effort
    cons = label.consistency(M, recs)
    shutil.copytree(a.workdir, r["archive"], dirs_exist_ok=False)
    T.to_parquet(r["labels"], index=False)
    info = {"kind": "labels", "rows": len(T), "new_in_this_round": len(new), "labeller": sorted(set(models.values())),
            "batches": int(M["batch"].nunique()), "labels": T["llm_label"].value_counts().to_dict(),
            **({"effort": a.effort} if a.week else {}),
            "consistency": {k: v for k, v in cons.items() if k != "confusion"}}
    (config.EXP / r["consistency"]).write_text(json.dumps(report._jsonable(cons), indent=1) + "\n")
    print(json.dumps(manifest.register(r["labels"], **info), indent=1))


def _new_week(week: str) -> None:
    if week in config.TUNE_WEEKS:
        raise SystemExit(f"{week} is a tune week; it keeps its Jev design")


def cmd_screen_sample(a) -> None:
    _new_week(a.week)
    out = config.week_file(a.week, "phase1.parquet")
    manifest.guard(out)
    manifest.require(config.frame_path(a.week))
    P, info = screen.phase1(frame.load(a.week, rules.COMPONENT_COLUMNS), a.week, a.seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    P.to_parquet(out, index=False)
    print(json.dumps(manifest.register(out, **info), indent=1))


def cmd_screen_batches(a) -> None:
    if a.week in config.WEEK_SCREEN_ROUND:
        raise SystemExit(f"{a.week} screens a subset of its frozen screen map: use screen-subsample")
    p1, out = config.week_file(a.week, "phase1.parquet"), config.week_file(a.week, "screen_map.parquet")
    manifest.guard(out)
    manifest.require(p1)
    M = screen.screen_batches(pd.read_parquet(p1), a.workdir, a.seed)
    M.to_parquet(out, index=False)
    info = {"kind": "screen_map", "week": a.week, "rows": len(M), "batches": int(M["batch"].nunique()), "seed": a.seed}
    print(json.dumps(manifest.register(out, **info), indent=1))
    print(f"batch files in {a.workdir}: guideline.md, instructions.md, in/*.json; answers go to out/<batch>.jsonl")


def cmd_screen_subsample(a) -> None:
    """A week in config.WEEK_SCREEN_ROUND: freeze a random subset of its frozen screen batches (screen_map_v<n>) and the
    phase-1 sample cut to it (phase1_v<n>), then write their batch files. Once frozen, only the batch files are
    written again (for a workdir that was lost)."""
    if a.week not in config.WEEK_SCREEN_ROUND:
        raise SystemExit(f"{a.week} has no screen subset in config.WEEK_SCREEN_ROUND")
    v, n_batches, why = config.WEEK_SCREEN_ROUND[a.week]
    p1, mp = config.week_file(a.week, "phase1.parquet"), config.week_file(a.week, "screen_map.parquet")
    p2, m2 = config.screen_file(a.week, "phase1.parquet"), config.screen_file(a.week, "screen_map.parquet")
    if m2.exists():
        for p in (p2, m2):
            manifest.require(p)
        M2 = pd.read_parquet(m2)
    else:
        for p in (p1, mp):
            manifest.require(p)
        for p in (p2, m2):
            manifest.guard(p)
        P2, M2, info = screen.subsample(pd.read_parquet(p1), pd.read_parquet(mp), n_batches, a.seed)
        P2.to_parquet(p2, index=False)
        M2.to_parquet(m2, index=False)
        info |= {"week": a.week, "round": v, "why": why}
        print(json.dumps(manifest.register(p2, kind="phase1", **info), indent=1))
        manifest.register(m2, kind="screen_map", **info)
    screen.write_batch_files(M2, a.workdir)
    print(f"{M2['batch'].nunique()} batch files in {a.workdir}: guideline.md, instructions.md, in/*.json; answers go to "
          "out/<batch>.jsonl")


def cmd_screen_ingest(a) -> None:
    mp, out = config.screen_file(a.week, "screen_map.parquet"), config.screen_file(a.week, "screen.parquet")
    manifest.guard(out)
    manifest.require(mp)
    M = pd.read_parquet(mp)
    recs, models = _answers(M, a.workdir, screen.check_screen)
    # 20261005's screen predates the column (it ran at xhigh); every screen since records its effort
    effort = None if a.week == "20261005" else a.effort
    Sc = screen.screen_table(M, recs, models, effort)
    shutil.copytree(a.workdir, config.screen_file(a.week, "screen_batches"), dirs_exist_ok=False)
    Sc.to_parquet(out, index=False)
    info = {"kind": "screen", "week": a.week, "rows": len(Sc), "yes": int((Sc["screen"] == "yes").sum()),
            "screener": sorted(set(models.values())), "batches": int(M["batch"].nunique()),
            **({"effort": effort} if effort else {})}
    print(json.dumps(manifest.register(out, **info), indent=1))


def cmd_screen_check_batches(a) -> None:
    out = config.screen_check_file("map.parquet")
    manifest.guard(out)
    manifest.require(config.labels_path())
    T = pd.read_parquet(config.labels_path())
    M = screen.write_batches(screen.check_sample(T, a.seed), a.workdir, a.seed, prefix="c")
    out.parent.mkdir(parents=True, exist_ok=True)
    M.to_parquet(out, index=False)
    info = {"kind": "screen_check_map", "label_version": config.LABEL_VERSION, "rows": len(M),
            "relevant": int((M["check_pi"] == 1).sum()), "none": int((M["check_pi"] < 1).sum()),
            "batches": int(M["batch"].nunique()), "seed": a.seed}
    print(json.dumps(manifest.register(out, **info), indent=1))
    print(f"batch files in {a.workdir}: guideline.md, instructions.md, in/*.json; answers go to out/<batch>.jsonl")


def cmd_screen_check_ingest(a) -> None:
    mp, out = config.screen_check_file("map.parquet"), config.screen_check_file("screen.parquet")
    manifest.guard(out)
    for p in (mp, config.labels_path()):
        manifest.require(p)
    M, T = pd.read_parquet(mp), pd.read_parquet(config.labels_path())
    recs, models = _answers(M, a.workdir, screen.check_screen)
    Sc = screen.screen_table(M, recs, models).merge(M[["blind_id", "check_pi"]], on="blind_id", validate="1:1")
    res = {"label_version": config.LABEL_VERSION, "screener": sorted(set(models.values()))} | screen.check_summary(Sc, T)
    rel_no = Sc.merge(T[T["llm_label"] == "relevant"], on=["week", "row_id"]).query("screen == 'no'")
    res["relevant_screened_no"] = [
        {"week": r.week, "row_id": int(r.row_id), "lstratum": r.lstratum, "category": r.llm_category,
         "title": frame.load_rows(r.week, ["title"], [r.row_id])["title"].iloc[0]} for r in rel_no.itertuples()]
    shutil.copytree(a.workdir, config.screen_check_file("batches"), dirs_exist_ok=False)
    Sc.to_parquet(out, index=False)
    (config.EXP / "screen_check.json").write_text(json.dumps(report._jsonable(res), indent=1, ensure_ascii=False) + "\n")
    info = {"kind": "screen_check", "rows": len(Sc), "yes": int((Sc["screen"] == "yes").sum()),
            "screener": res["screener"], "batches": int(M["batch"].nunique())}
    print(json.dumps(manifest.register(out, **info), indent=1))
    print(json.dumps({k: res[k] for k in ("relevant", "none", "all_checked", "coarse_miss_yes_rate",
                                          "expected_yes_in_sample")}, indent=1))


def cmd_mine_table(a) -> None:
    out = config.week_file(a.week, "mining_table.parquet")
    manifest.guard(out)
    manifest.require(config.label_file(a.week, "labels.parquet"))
    M = mine.table(a.week)
    M.to_parquet(out, index=False)
    info = {"kind": "mining_table", "week": a.week, "rows": len(M), "columns": len(M.columns),
            "labels": M["llm_label"].value_counts().to_dict()}
    print(json.dumps(manifest.register(out, **info), indent=1))


def cmd_mine_summary(a) -> None:
    weeks = [w for w in config.MINE_WEEKS if config.label_file(w, "labels.parquet").exists()]
    for w in weeks:
        for p in (config.screen_file(w, "phase1.parquet"), config.screen_file(w, "screen.parquet"),
                  config.label_file(w, "labels.parquet")):
            manifest.require(p)
    if not weeks:
        raise SystemExit("no mining week is labelled yet")
    (config.EXP / "MINING_WEEKS.md").write_text(mine.summary(weeks))
    print(f"wrote {config.EXP / 'MINING_WEEKS.md'} ({', '.join(weeks)})")


def cmd_review_export(a) -> None:
    manifest.require(config.labels_path())
    T = pd.read_parquet(config.labels_path())
    pool = T[(T["region"] == "dropped") & T["llm_label"].isin(["relevant", "borderline"])]
    n = min(a.n, len(pool))
    pick = pool.iloc[np.sort(np.random.default_rng(a.seed).choice(len(pool), size=n, replace=False))].copy()
    pick["review_pi"] = n / len(pool)
    info = []
    for w, g in pick.groupby("week"):
        f = frame.load(w, ["title", "SourceCommonName", "DocumentIdentifier"]).loc[g["row_id"]]
        info.append(g.reset_index(drop=True).join(f.reset_index(drop=True)))
    R = pd.concat(info, ignore_index=True).sample(frac=1, random_state=a.seed).reset_index(drop=True)
    R["review_id"] = [f"R{i:03d}" for i in range(1, len(R) + 1)]
    R = R.rename(columns={"SourceCommonName": "source", "DocumentIdentifier": "url"})
    R["human_label"] = R["human_category"] = R["human_note"] = ""
    cols = ["review_id", "title", "source", "url", "human_label", "human_category", "human_note", "llm_label",
            "llm_category", "llm_borderline_type", "llm_confidence", "llm_note", "week", "label_id", "lstratum",
            "final_weight", "review_pi"]
    out = config.EXP / "review" / f"human_review_{len(R)}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    R[cols].to_csv(out, index=False, encoding="utf-8-sig")              # BOM so Excel opens non-ASCII titles right
    print(f"{len(R)} of {len(pool)} dropped relevant/borderline titles -> {out.relative_to(config.SERVICE)}")


def main() -> None:
    p = argparse.ArgumentParser(prog="layer1-eval", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-frame", help="freeze one week's deduplicated frame")
    b.add_argument("--week", required=True)
    b.add_argument("--clean-dir", type=Path)
    b.add_argument("--allow-missing", action="store_true", help="freeze even if some 15-min batches are missing")
    b.set_defaults(func=cmd_build_frame)
    d = sub.add_parser("design", help="freeze which rows Jev is asked on")
    d.add_argument("--week", required=True)
    d.add_argument("--n-dropped", type=int, default=40_000)
    d.add_argument("--seed", type=int, default=config.SEED)
    d.set_defaults(func=cmd_design)
    g = sub.add_parser("gold-map", help="link a gold week to its frame rows")
    g.add_argument("--week", required=True, choices=config.TUNE_WEEKS)
    g.set_defaults(func=cmd_gold_map)
    j = sub.add_parser("jev", help="Jev on the design rows (--pilot N: time and price N first)")
    j.add_argument("--week", nargs="+")
    j.add_argument("--pilot", type=int)
    j.add_argument("--seed", type=int, default=config.SEED)
    j.add_argument("--concurrency", type=int, default=50)
    j.set_defaults(func=cmd_jev)
    r = sub.add_parser("jev-repeat", help="ask Jev again on a random subset")
    r.add_argument("--week", required=True)
    r.add_argument("--n", type=int, default=500)
    r.add_argument("--seed", type=int, default=config.SEED + 1)
    r.add_argument("--concurrency", type=int, default=50)
    r.set_defaults(func=cmd_jev_repeat)
    for name, fn, help_ in (("eval", cmd_eval, "score one method"), ("compare", cmd_compare, "B minus A, paired")):
        e = sub.add_parser(name, help=help_)
        if name == "eval":
            e.add_argument("method")
        else:
            e.add_argument("a")
            e.add_argument("b")
        if name == "compare":
            e.add_argument("--ref", help=f"reference (default: {MAIN})")
            e.add_argument("--t-ref", type=float, default=config.T_REF, help="also build the Jev reference jev>=T")
        e.add_argument("--n-boot", type=int, default=1000)
        e.add_argument("--final", action="store_true", help=f"score the sealed test week {config.TEST_WEEK}")
        e.set_defaults(func=fn)
    ls = sub.add_parser("label-sample", help="freeze the sample of titles to label")
    ls.add_argument("--seed", type=int, default=config.SEED)
    for x in (ls, lb := sub.add_parser("label-batches", help="write blind batch files for the labeller"),
              li := sub.add_parser("label-ingest", help="check every batch's answers and freeze the labels")):
        w = x.add_mutually_exclusive_group()
        w.add_argument("--version", type=int, choices=sorted(label.ALLOCS), default=config.LABEL_VERSION,
                       help="tune weeks: label sample version (default %(default)s)")
        w.add_argument("--week", help="a week with the Jev-free design (after screen-ingest), e.g. the test week")
    ls.set_defaults(func=cmd_label_sample)
    lb.add_argument("--workdir", type=Path, required=True)
    lb.add_argument("--seed", type=int, default=config.SEED + 2)
    lb.add_argument("--batch-size", type=int, default=label.BATCH, help="titles per batch (default %(default)s)")
    lb.set_defaults(func=cmd_label_batches)
    li.add_argument("--workdir", type=Path, required=True, help="the label-batches dir, with out/ and models.json")
    li.add_argument("--effort", help="labeller reasoning effort, recorded on a new week's labels (required with --week)")
    li.set_defaults(func=cmd_label_ingest)
    for name, fn, help_ in (("screen-sample", cmd_screen_sample, "Jev-free design, phase 1: the random samples"),
                            ("screen-batches", cmd_screen_batches, "blind loose-screen batches of the coarse-miss sample"),
                            ("screen-subsample", cmd_screen_subsample,
                             "a random subset of a frozen screen map (weeks in config.WEEK_SCREEN_ROUND)"),
                            ("screen-ingest", cmd_screen_ingest, "check the screen answers and freeze them")):
        x = sub.add_parser(name, help=help_)
        x.add_argument("--week", required=True)
        if name == "screen-sample":
            x.add_argument("--seed", type=int, default=config.SEED)
        else:
            x.add_argument("--workdir", type=Path, required=True)
        if name == "screen-batches":
            x.add_argument("--seed", type=int, default=config.SEED + 3)
        if name == "screen-subsample":
            x.add_argument("--seed", type=int, default=config.SEED + 5)
        if name == "screen-ingest":
            x.add_argument("--effort", required=True, help="screener reasoning effort, recorded with the screen")
        x.set_defaults(func=fn)
    sc = sub.add_parser("screen-check-batches", help="blind screen batches of tune-week relevant + random none titles")
    sc.add_argument("--workdir", type=Path, required=True)
    sc.add_argument("--seed", type=int, default=config.SEED + 4)
    sc.set_defaults(func=cmd_screen_check_batches)
    si = sub.add_parser("screen-check-ingest", help="check those answers, freeze them, report the screen's yes rates")
    si.add_argument("--workdir", type=Path, required=True, help="the screen-check-batches dir, with out/ and models.json")
    si.set_defaults(func=cmd_screen_check_ingest)
    mt = sub.add_parser("mine-table", help="a mining week's labelled rows with every frame field")
    mt.add_argument("--week", required=True, choices=config.MINE_WEEKS)
    mt.set_defaults(func=cmd_mine_table)
    sub.add_parser("mine-summary", help="MINING_WEEKS.md: label counts, coarse-miss relevant titles").set_defaults(
        func=cmd_mine_summary)
    rv = sub.add_parser("review-export", help="CSV of coarse-miss relevant/borderline titles for a human check")
    rv.add_argument("--n", type=int, default=10**9, help="how many to draw (default: all of them)")
    rv.add_argument("--seed", type=int, default=config.SEED)
    rv.set_defaults(func=cmd_review_export)
    br = sub.add_parser("baseline-report", help="the existing rules on the tune weeks")
    br.add_argument("--t-ref", type=float, default=config.T_REF)
    br.add_argument("--n-boot", type=int, default=1000)
    br.set_defaults(func=cmd_baseline)
    sub.add_parser("leaderboard", help="rebuild LEADERBOARD.md from results/").set_defaults(func=cmd_leaderboard)
    sub.add_parser("verify", help="sha256 of every frozen file").set_defaults(
        func=lambda a: None if manifest.verify() else SystemExit(1))
    sub.add_parser("list", help="layer-1 methods").set_defaults(
        func=lambda a: print("\n".join(f"{n}: {methods.load(n).DESCRIPTION}" for n in methods.available())))
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
