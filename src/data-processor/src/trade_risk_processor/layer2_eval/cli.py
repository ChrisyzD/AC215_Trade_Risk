"""layer2-eval: score Jev question sets on layer 1's pass set (experiments/layer2/README.md).

    uv sync --group jev
    uv run layer2-eval passset --week 20260921          # freeze layer 1's pass set (mine_vocab_x) and its regions
    uv run layer2-eval sample --week 20260921           # freeze the retention sample drawn from it
    uv run layer2-eval plan <set>                       # calls a run would make and what they cost; nothing is called
    uv run layer2-eval run <set> --yes                  # ask Jev (after the user has seen the plan), freeze the scores
    uv run layer2-eval eval <set>                       # curves, retention at recall targets, cost
    uv run layer2-eval compare v2_scope <set>           # paired differences on the same bootstrap draws
    uv run layer2-eval working-point v4_nogate --vs v2_mean   # threshold, recall, kept, cost at retention budgets
    uv run layer2-eval baseline-report --set v2_mean    # the baseline set on the tune weeks -> BASELINE_REPORT.md
    uv run layer2-eval pin-check --week 20260921        # the pinned model vs the answers cached under jev-latest
    uv run layer2-eval subset-check v4_prod --ref v4 --thresholds ...   # fewer questions: do the other answers hold?
    uv run layer2-eval final-report v4_prod --vs v2_mean   # test week: fixed threshold and fixed budget (acceptance)
    uv run layer2-eval student-snapshot                 # the Jev student's training data (experiments/student)
    uv run layer2-eval student-inputs                   # its input files; --upload copies them to the bucket
    uv run layer2-eval student-snapshot --gcs gs://trade-risk-ml   # the pipeline's cloud build of the same snapshot
    uv run layer2-eval student-eval --predictions p.parquet --name <run>   # the student vs v2_mean, paired
    uv run layer2-eval list
Weeks default to the tune weeks; --week picks others (a mining week for design); the sealed test week needs --final.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab import client, questions
from trade_risk_processor.layer1_eval import config as l1
from trade_risk_processor.layer1_eval import jev as l1_jev
from trade_risk_processor.layer1_eval import manifest
from trade_risk_processor.layer2_eval import config, data, jev, report
from trade_risk_processor.layer2_eval.evaluate import Evaluator

CALL = None   # tests inject a fake Jev here; None means the real client


def _weeks(a) -> list[str]:
    if a.final:
        if a.week:
            raise SystemExit("--final scores the sealed test week; do not give --week with it")
        return [config.TEST_WEEK]
    weeks = list(a.week) if a.week else list(config.TUNE_WEEKS)
    if config.TEST_WEEK in weeks:
        raise SystemExit(f"{config.TEST_WEEK} is the sealed test week: only --final reads it")
    if "20261012" in weeks:
        print("note: 20261012 has coarse-miss labels only (no coarse-hit labels), so its recall is not that of the "
              "pass set; use it to look at misses, not to estimate recall", file=sys.stderr)
    return weeks


def _tag_weeks(a, weeks) -> str:
    """Result files of a non-default week set carry the weeks in their name."""
    return "" if a.final or weeks == list(config.TUNE_WEEKS) else ".w" + "_".join(weeks)


def _check_final(name: str) -> None:
    """At most FINAL_MAX sets ever reach the test week, each once, and only after their tune-week evaluation."""
    done = [r["set"] for r in report.final_log()]
    if name in done:
        raise SystemExit(f"{name} was already scored on the test week; each set runs there once")
    if len(set(done)) >= config.FINAL_MAX:
        raise SystemExit(f"{config.FINAL_MAX} sets have been scored on the test week ({', '.join(sorted(set(done)))}); "
                         "no more can enter")
    if not (report.RESULTS / f"{name}.json").exists() and _stand_in(questions.load(name)) is None:
        raise SystemExit(f"evaluate {name} on the tune weeks first (layer2-eval eval {name}), or show with "
                         "subset-check that its answers match those of an evaluated set with the same score()")


def subset_verdict(res: dict) -> dict:
    """The subset check's rules (config.SUBSET_RULES) on all its rows: no shift in the score, no more keep-decision
    flips than the repeat's, and the score's questions agreeing about as often as the repeat; other questions that
    agree much less often are flagged, not decisive."""
    r, x, name = config.SUBSET_RULES, res["all"], res["set"]
    lo, hi = x["score_diff"][name]["mean_ci95"]
    extra = x["flips"][name]["any"] - x["flips"]["repeat"]["any"]
    drop = {q: v[name]["agree"] - v["repeat"]["agree"] for q, v in x["questions"].items()}
    checks = {"no_shift": bool(-r["max_shift"] <= lo and hi <= r["max_shift"]),
              "flips": bool(extra <= r["max_extra_flips"] + 1e-12),
              **{f"agree_{q}": bool(drop[q] >= -r["max_agree_drop"] - 1e-12) for q in res["score_questions"]}}
    return {"consistent": all(checks.values()), "checks": checks, "extra_flips": extra, "agree_diff": drop,
            "flagged": [q for q, d in drop.items() if q not in res["score_questions"] and d < -r["tag_flag"]],
            "rules": r}


def _stand_in(mod) -> str | None:
    """The evaluated set whose place `mod` may take on the test week: a subset check of `mod`, with its questions as
    they are now, passed against answers with that set's fingerprint, and the two score the same way."""
    fp, src = questions.fingerprint(mod), jev.score_source(mod)
    for p in sorted(config.EXP.glob(f"subset_check_{mod.NAME}_vs_*.json")):
        res = json.loads(p.read_text())
        if res.get("fingerprint") != fp or "score_questions" not in res or not subset_verdict(res)["consistent"]:
            continue
        for r in sorted(report.RESULTS.glob("*.json")):          # a set's tune-week result is results/<set>.json
            x = json.loads(r.read_text())
            if x.get("set") == r.stem != mod.NAME and x.get("weeks") == list(config.TUNE_WEEKS) \
                    and (x.get("fingerprint"), x.get("score_source")) == (res["ref_fingerprint"], src):
                return r.stem
    return None


def cmd_passset(a) -> None:
    out = config.passset_path(a.week)
    manifest.guard(out)
    P, info = data.build_passset(a.week)
    out.parent.mkdir(parents=True, exist_ok=True)
    P.to_parquet(out, index=False)
    print(json.dumps(manifest.register(out, **info), indent=1))


def cmd_sample(a) -> None:
    out = config.sample_path(a.week)
    manifest.guard(out)
    S, info = data.draw_sample(a.week, data.load_passset(a.week), a.n_coarse_hit, a.n_coarse_miss, a.seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    S.to_parquet(out, index=False)
    print(json.dumps(manifest.register(out, **info), indent=1))


def _plan(a, mod, weeks):
    L = data.load_labels(weeks)
    pv = jev.preview(mod, weeks, a.scope, L, a.limit)
    print(json.dumps(pv, indent=1))
    return L, pv


def cmd_plan(a) -> None:
    mod = questions.load(a.set)
    weeks = _weeks(a)
    if a.final:
        _check_final(a.set)
    _plan(a, mod, weeks)


def _confirmed(pv: dict, yes: bool) -> bool:
    if pv["to_call"] == 0 or yes:
        return True
    try:
        ans = input(f"Call Jev on {pv['to_call']:,} articles (~{pv['tokens']:,} tokens, ~${pv['usd']:.2f})? type yes: ")
    except EOFError:
        ans = ""
    return ans.strip().lower() == "yes"


def cmd_run(a) -> None:
    l1.load_env()
    mod = questions.load(a.set)
    weeks = _weeks(a)
    if a.final:
        _check_final(a.set)
    L, pv = _plan(a, mod, weeks)
    if not _confirmed(pv, a.yes):
        raise SystemExit("nothing called: run `plan`, show it to the user, and pass --yes once they agree")
    fp = pv["fingerprint"]
    summary = {}
    for w in weeks:
        ids = jev.scope_rows(w, a.scope, L)
        sts = jev.states(w, ids, mod)
        r = jev.ask(mod, w, sts, a.concurrency, call=CALL, limit=a.limit)
        S, failed = jev.scores(mod, r["answers"], r["tokens_by_key"], sts, ids)
        summary[w] = {"rows": len(ids), "new_calls": r["new_calls"], "errors": r["errors"], "tokens": r["tokens"],
                      "seconds": r["seconds"], "score_failed": failed, "unscored": int(S["score"].isna().sum())}
        if a.limit is not None:
            summary[w]["note"] = "pilot (--limit): nothing frozen"
            continue
        if r["errors"] or S["score"].isna().any():
            summary[w]["note"] = "not frozen: errors or rows without a score; run again (cached calls are kept)"
            continue
        by_row = S.set_index("row_id")
        for scope in ("labels", a.scope):
            out = config.scores_path(mod.NAME, fp, w, scope)
            if str(out.relative_to(l1.data_dir())) in manifest._read():
                summary[w][scope] = "already frozen"
                continue
            manifest.guard(out)
            part = by_row.loc[data.rows_in_scope(w, scope, L)].reset_index()
            out.parent.mkdir(parents=True, exist_ok=True)
            part.to_parquet(out, index=False)
            manifest.register(out, kind="l2_jev_scores", question_set=mod.NAME, fingerprint=fp, week=w, scope=scope,
                              rows=len(part), score_source=jev.score_source(mod), inputs=list(mod.INPUTS),
                              tokens_mean=float(part["tokens"].dropna().mean()) if part["tokens"].notna().any() else None)
            summary[w][scope] = f"frozen, {len(part):,} rows"
    print(json.dumps(summary, indent=1))


def cmd_eval(a) -> None:
    mod = questions.load(a.set)
    weeks = _weeks(a)
    if a.final:
        _check_final(a.set)
    ev = Evaluator(weeks, a.n_boot)
    res = ev.result(mod)
    res["set"] = res["set"] + _tag_weeks(a, weeks)
    res = report.write_result(res, a.final)
    if a.final:
        report.log_final(res | {"set": mod.NAME})
    print((report.RESULTS / f"{res['set']}{'.final' if a.final else ''}.md").read_text())


def cmd_compare(a) -> None:
    weeks = _weeks(a)
    ma, mb = questions.load(a.a), questions.load(a.b)
    ev = Evaluator(weeks, a.n_boot)
    c = ev.compare(ma, mb, tuple(a.at_recall), tuple(a.threshold) if a.threshold else None, tuple(a.at_share))
    tag = f"compare_{a.a}_vs_{a.b}{_tag_weeks(a, weeks)}{'.final' if a.final else ''}"
    report.write_compare(c, tag)
    print(report.compare_md(c))


def cmd_working_point(a) -> None:
    weeks = _weeks(a)
    if a.include_test:
        if a.final:
            raise SystemExit("--include-test adds the test week to the other weeks; do not give --final with it")
        done = {r["set"] for r in report.final_log()}
        need = [n for n in (a.set, a.vs) if n and n not in done]
        if need:
            raise SystemExit(f"{', '.join(need)} not scored on the test week: the sealed week is pooled only for sets "
                             "whose test-week result is already in")
        weeks = weeks + [config.TEST_WEEK]
    mod = questions.load(a.set)
    vs = questions.load(a.vs) if a.vs else None
    ev = Evaluator(weeks, a.n_boot)
    wp = ev.working_points(mod, tuple(a.budget), vs)
    tag = f"working_point_{a.set}{_tag_weeks(a, weeks)}{'.final' if a.final else ''}"
    report.write_working_point(wp, tag)
    print(report.working_point_md(wp))


def cmd_final_report(a) -> None:
    """The test-week report of a set against a baseline at the acceptance budget (config.FINAL_BUDGET), two ways:
    each set at its tune-week threshold for the budget (what it then keeps on the test week, and its recall), and each
    set at the threshold that keeps the budget on the test week (the paired recall difference: the acceptance test,
    upper bound >= 0). A set that entered through a subset check takes its tune-week threshold from its stand-in."""
    mod, vs = questions.load(a.set), questions.load(a.vs)
    done = {r["set"] for r in report.final_log()}
    missing = [m.NAME for m in (vs, mod) if m.NAME not in done]
    if missing:
        raise SystemExit(f"score {', '.join(missing)} on the test week first (run --final, then eval --final)")
    budget = config.FINAL_BUDGET
    tune = Evaluator(list(config.TUNE_WEEKS), a.n_boot)
    tune_t = {}
    for m in (vs, mod):
        src = m.NAME if (report.RESULTS / f"{m.NAME}.json").exists() else _stand_in(m)
        tune_t[m.NAME] = {"from": src, "threshold": tune.threshold_for_share(tune.load_set(questions.load(src)), budget)}
    ev = Evaluator([config.TEST_WEEK], a.n_boot)
    scopes = ev.common_scopes(vs, mod)
    c = ev.compare(vs, mod, targets=(), shares=tuple(sorted(set(config.WORKING_BUDGETS) | {budget})))
    acc = c["at_share"][str(budget)]
    fr = {"set": mod.NAME, "vs": vs.NAME, "week": config.TEST_WEEK, "budget": budget, "tune_thresholds": tune_t,
          "fixed_threshold": ev.at_own_thresholds(vs, mod, tune_t[vs.NAME]["threshold"], tune_t[mod.NAME]["threshold"]),
          "at_budget": {m.NAME: ev.at_share(ev.load_set(m, scopes), budget) for m in (vs, mod)},
          "compare": c,
          "acceptance": {"budget": budget, "recall": {vs.NAME: acc["recall_a"], mod.NAME: acc["recall_b"]},
                         "diff": acc["recall_diff"], "ci95": acc["recall_diff_ci95"],
                         "passed": bool(acc["recall_diff_ci95"][1] >= 0)}}
    report.write_final_report(fr, f"final_report_{mod.NAME}_vs_{vs.NAME}")
    print(report.final_report_md(fr))


def cmd_baseline(a) -> None:
    ev = Evaluator(list(config.TUNE_WEEKS), a.n_boot)
    res = report.write_result(ev.result(questions.load(a.set)))
    config.EXP.mkdir(parents=True, exist_ok=True)
    (config.EXP / "BASELINE_REPORT.md").write_text(report.baseline_report(res))
    print(f"-> {(config.EXP / 'BASELINE_REPORT.md').relative_to(l1.SERVICE)}")


def cmd_pin_check(a) -> None:
    """Ask the pinned model again on design rows of a tune week whose v2_scope answers were cached under
    `jev-latest`, and compare: n random rows, plus n_band rows whose v2_mean score lies in --band (where a small
    shift in the answers changes the keep decision). The same model gives the 97.8-99.2% agreement of the layer-1
    repeat; a version change would show as more. The answers go to a side file that is never read as a cache."""
    l1.load_env()
    v2 = questions.load("v2_scope")
    fp = questions.fingerprint(v2)
    out = config.pincheck_path(fp, a.week, a.seed)
    if out.exists():
        raise SystemExit(f"{out} exists: pick another --seed")
    first_all = pd.read_parquet(l1.scores_path(a.week)).set_index("row_id")
    first_all["mean_score"] = (1 - first_all["p_none"] + first_all["trade_effect"]) / 2
    rng = np.random.default_rng(a.seed)
    rand = rng.choice(first_all.index.to_numpy(), size=a.n, replace=False)
    lo, hi = a.band
    pool = first_all.index[(first_all["mean_score"] >= lo) & (first_all["mean_score"] <= hi)].difference(rand).to_numpy()
    band = rng.choice(pool, size=min(a.n_band, len(pool)), replace=False) if a.n_band else np.array([], dtype=int)
    ids = np.sort(np.concatenate([rand, band]))
    group = pd.Series(np.where(np.isin(ids, band), "band", "random"), index=ids)
    sts = jev.states(a.week, ids, v2)
    pv = {"to_call": len(sts), "random": int(len(rand)), "band": int(len(band)), "band_scores": list(a.band),
          "tokens": len(sts) * config.TOKENS_PER_CALL_DEFAULT,
          "usd": round(len(sts) * config.TOKENS_PER_CALL_DEFAULT * jev.COST_PER_TOKEN, 4), "model": client.MODEL}
    print(json.dumps(pv, indent=1))
    if not _confirmed(pv, a.yes):
        raise SystemExit("nothing called: show the plan to the user and pass --yes once they agree")
    r = l1_jev.ask(sts, out, a.concurrency, call=CALL)
    if r["errors"]:
        raise SystemExit(f"{r['errors']} calls failed (a model other than {client.MODEL} answering counts as one); "
                         f"run again with the same --seed to finish")
    second = jev.scores(v2, r["answers"], {}, sts, ids)[0].set_index("row_id")
    mean_mod = questions.load("v2_mean")
    second["mean_score"] = jev.scores(mean_mod, r["answers"], {}, sts, ids)[0].set_index("row_id")["score"]
    first = first_all.loc[second.index]
    models = {json.loads(x).get("model") for x in out.read_text().splitlines() if x.strip()}

    def stats(sel) -> dict:
        f, s2 = first[sel], second[sel]
        d, dm = (f["score"] - s2["score"]).abs(), (f["mean_score"] - s2["mean_score"]).abs()
        return {"n": int(sel.sum()),
                "v2_scope_agree_at_0.55": float(((f["score"] >= 0.55) == (s2["score"] >= 0.55)).mean()),
                "v2_scope_agree_at_0.8": float(((f["score"] >= 0.8) == (s2["score"] >= 0.8)).mean()),
                "v2_mean_agree_at_0.535": float(((f["mean_score"] >= 0.535) == (s2["mean_score"] >= 0.535)).mean()),
                "category_tag_agree": float((f["tag_category"] == s2["tag_category"]).mean()),
                "v2_scope_abs_diff_median_p95_max": [float(d.median()), float(d.quantile(0.95)), float(d.max())],
                "v2_mean_abs_diff_median_p95_max": [float(dm.median()), float(dm.quantile(0.95)), float(dm.max())]}

    g = group.loc[second.index].to_numpy()
    res = {"week": a.week, "seed": a.seed, "model_asked": client.MODEL, "models_answered": sorted(map(str, models)),
           "all": stats(np.ones(len(second), bool)), "random": stats(g == "random"), "band": stats(g == "band"),
           "band_scores": list(a.band),
           "layer1_repeat_reference": "experiments/layer1/jev_repeat_<week>.json (same model asked twice, 500 random)",
           "tokens": r["tokens"], "usd": round(r["tokens"] * jev.COST_PER_TOKEN, 4)}
    config.EXP.mkdir(parents=True, exist_ok=True)
    (config.EXP / f"pin_check_{a.week}_s{a.seed}.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def _subset_rows(a, mod, ref, weeks) -> dict:
    """Per week, rows the reference has answered: labelled relevant English layer-1-pass rows, retention-sample rows
    whose score (mod's score on the reference's cached answers) lies in --band, random retention-sample rows."""
    L = data.load_labels(weeks)
    fp_ref = questions.fingerprint(ref)
    rng = np.random.default_rng(a.seed)
    out = {}
    for w in weeks:
        Lw = L[(L["week"] == w) & L["l1"] & L["english"]]
        rel = np.sort(Lw.loc[Lw["llm_label"] == "relevant", "row_id"].to_numpy())
        smp = np.setdiff1d(data.rows_in_scope(w, "sample", L), rel)
        ids = np.concatenate([rel, smp])
        sts = jev.states(w, ids, ref)
        have, _ = jev.cached(fp_ref, w, {client.key(s) for s in sts})
        score = pd.Series([mod.score(have[client.key(s)]) if client.key(s) in have else np.nan for s in sts], index=ids)
        rel, smp = rel[score.loc[rel].notna().to_numpy()], smp[score.loc[smp].notna().to_numpy()]
        lo, hi = a.band
        pick_rel = rng.choice(rel, size=min(a.n_relevant, len(rel)), replace=False)
        band = smp[((score.loc[smp] >= lo) & (score.loc[smp] <= hi)).to_numpy()]
        pick_band = rng.choice(band, size=min(a.n_band, len(band)), replace=False)
        pool = np.setdiff1d(smp, pick_band)
        pick_rand = rng.choice(pool, size=min(a.n_random, len(pool)), replace=False)
        rows = np.concatenate([pick_rel, pick_band, pick_rand])
        out[w] = pd.DataFrame({"row_id": rows, "group": ["relevant"] * len(pick_rel) + ["band"] * len(pick_band)
                               + ["random"] * len(pick_rand)})
    return out


def _answer_stats(q: str, a0: list, a1: list) -> dict:
    """Agreement of one question's answers on the same rows: the choice for a Choice, the side of 0.5 for a Noul;
    plus the mean absolute probability difference (total variation for a Choice)."""
    if "choice" in a0[0]:
        agree = [x["choice"] == y["choice"] for x, y in zip(a0, a1)]
        diff = [0.5 * sum(abs(x["probabilities"].get(k, 0.0) - y["probabilities"].get(k, 0.0))
                          for k in set(x["probabilities"]) | set(y["probabilities"])) for x, y in zip(a0, a1)]
    else:
        agree = [(x["noul"] >= 0.5) == (y["noul"] >= 0.5) for x, y in zip(a0, a1)]
        diff = [abs(x["noul"] - y["noul"]) for x, y in zip(a0, a1)]
    return {"agree": float(np.mean(agree)), "mean_abs_diff": float(np.mean(diff))}


def _diff_stats(d: np.ndarray, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    boot = np.array([d[rng.integers(0, len(d), len(d))].mean() for _ in range(1000)])
    ad = np.abs(d)
    bins = [-np.inf, -0.1, -0.03, -0.01, 0.01, 0.03, 0.1, np.inf]
    hist = pd.Series(pd.cut(d, bins, right=False)).value_counts(sort=False)
    return {"n": len(d), "mean": float(d.mean()), "mean_ci95": [float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))],
            "abs_median": float(np.median(ad)), "abs_p90": float(np.quantile(ad, 0.9)), "abs_p95": float(np.quantile(ad, 0.95)),
            "abs_max": float(ad.max()), "histogram": {str(k): int(v) for k, v in hist.items()}}


def cmd_subset_check(a) -> None:
    """Does asking fewer questions change the other answers? Ask `set` (a subset of `--ref`'s questions, verbatim, same
    inputs) on rows the reference already answered, and ask the reference again on the same rows: Jev is not
    deterministic, so the repeat is the yardstick. Compares every shared question and `set`'s score (the reference's
    cached answers scored the same way), with the keep decision at --thresholds. Answers go to side files under
    layer2/jev/check/, which are never read as caches."""
    l1.load_env()
    mod, ref = questions.load(a.set), questions.load(a.ref)
    fp, fp_ref = questions.fingerprint(mod), questions.fingerprint(ref)

    def dump(q):
        return q.model_dump(mode="json", exclude_none=True)
    if list(mod.INPUTS) != list(ref.INPUTS) or any(k not in ref.QUESTIONS or dump(q) != dump(ref.QUESTIONS[k])
                                                   for k, q in mod.QUESTIONS.items()):
        raise SystemExit(f"{a.set} must ask a subset of {a.ref}'s questions, verbatim, on the same inputs")
    weeks = _weeks(a)
    picks = _subset_rows(a, mod, ref, weeks)
    n = sum(len(x) for x in picks.values())
    per_ref, _ = jev.tokens_per_call(ref.NAME, fp_ref)
    pv = {"to_call": 2 * n, "rows": {w: x["group"].value_counts().to_dict() for w, x in picks.items()},
          "calls": {a.set: n, f"{a.ref} (repeat)": n}, "tokens_per_call_ref": round(per_ref),
          "tokens": round(2 * n * per_ref), "usd": round(2 * n * per_ref * jev.COST_PER_TOKEN, 4),
          "note": f"{a.set} asks fewer questions, so tokens and usd are an upper bound", "model": client.MODEL}
    print(json.dumps(pv, indent=1))
    if not _confirmed(pv, a.yes):
        raise SystemExit("nothing called: show the plan to the user and pass --yes once they agree")
    check = config.root() / "jev" / "check"
    rows, tokens, errors = [], {a.set: [], "repeat": []}, 0
    for w, P in picks.items():
        sts = jev.states(w, P["row_id"].to_numpy(), ref)
        keys = [client.key(s) for s in sts]
        cached, _ = jev.cached(fp_ref, w, set(keys))
        got = {}
        for who, m, f in ((a.set, mod, fp), ("repeat", ref, fp_ref)):
            out = check / f"{m.NAME}-{f}-{w}-s{a.seed}.jsonl"
            r = l1_jev.ask(sts, out, a.concurrency, call=CALL, questions=m.QUESTIONS)
            errors += r["errors"]
            got[who] = r["answers"]
            tokens[who] += [json.loads(x)["tokens"] for x in out.read_text().splitlines() if x.strip()]
        for (rid, grp), k in zip(P[["row_id", "group"]].itertuples(index=False), keys):
            if k in got[a.set] and k in got["repeat"]:
                rows.append({"week": w, "row_id": int(rid), "group": grp, "cache": cached[k], "set": got[a.set][k],
                             "repeat": got["repeat"][k]})
    if errors:
        raise SystemExit(f"{errors} calls failed; run again with the same --seed to finish (answers so far are kept)")

    def stats(sel: list) -> dict:
        if not sel:
            return {"n": 0}
        s0 = np.array([mod.score(r["cache"]) for r in sel])
        sB = np.array([mod.score(r["set"]) for r in sel])
        s1 = np.array([mod.score(r["repeat"]) for r in sel])
        out = {"n": len(sel), "score_diff": {a.set: _diff_stats(sB - s0, a.seed), "repeat": _diff_stats(s1 - s0, a.seed)},
               "flips": {}, "questions": {}}
        for who, s in ((a.set, sB), ("repeat", s1)):
            out["flips"][who] = {"any": float(np.mean(np.any([(s0 >= t) != (s >= t) for t in a.thresholds], axis=0))),
                                 **{str(t): int(((s0 >= t) != (s >= t)).sum()) for t in a.thresholds}}
        for q in mod.QUESTIONS:
            a0 = [r["cache"][q] for r in sel]
            out["questions"][q] = {who: _answer_stats(q, a0, [r[key][q] for r in sel])
                                   for who, key in ((a.set, "set"), ("repeat", "repeat"))}
        return out

    res = {"set": a.set, "fingerprint": fp, "ref": a.ref, "ref_fingerprint": fp_ref, "weeks": weeks, "seed": a.seed,
           "band": list(a.band), "thresholds": list(a.thresholds), "score_questions": list(a.score_questions),
           "model": client.MODEL,
           "tokens_per_call": {k: float(np.mean(v)) if v else None for k, v in tokens.items()},
           "usd": round(sum(sum(v) for v in tokens.values()) * jev.COST_PER_TOKEN, 4),
           "all": stats(rows), **{g: stats([r for r in rows if r["group"] == g]) for g in ("relevant", "band", "random")}}
    res["verdict"] = subset_verdict(res)
    config.EXP.mkdir(parents=True, exist_ok=True)
    (config.EXP / f"subset_check_{a.set}_vs_{a.ref}_s{a.seed}.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def cmd_student_snapshot(a) -> None:
    from trade_risk_processor.layer2_eval import student
    if a.gcs:
        if a.final:
            raise SystemExit("the cloud build makes the training snapshot only; the test snapshot is built locally")
        import tempfile
        work = Path(a.work) if a.work else Path(tempfile.mkdtemp(prefix="student-snapshot-"))
        res = student.build_in_cloud(a.gcs, work)
        print(json.dumps(res, indent=1))
        for path, value in ((a.uri_out, res["uri"]), (a.stats_out, json.dumps(res))):
            if path:                             # the pipeline step's outputs (KFP OutputPath)
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_text(value)
        return
    man = student.build(final=a.final)
    print(json.dumps({k: man[k] for k in ("snapshot_id", "splits", "pass_set", "counts", "outputs")}, indent=1))
    print(f"\nlocal: {student.root() / man['snapshot_id']}")


def cmd_student_inputs(a) -> None:
    from trade_risk_processor.layer2_eval import student
    if not a.upload:
        plan = student.inputs_plan(a.bucket)
        for f in plan["files"]:
            print(f"{f['bytes'] / 1e6:10.1f} MB  {'frozen ' if f['frozen'] else 'working'}  {f['path']}")
        print(f"{plan['total_bytes'] / 1e9:.3f} GB to {plan['to']}, about ${plan['usd_per_month']}/month "
              f"({plan['note']})\nnothing uploaded: run again with --upload once this is agreed")
        return
    res = student.upload_inputs(a.bucket)
    print(json.dumps({k: res[k] for k in ("to", "total_bytes", "uploaded", "already_there")}, indent=1))


def cmd_student_eval(a) -> None:
    from trade_risk_processor.layer2_eval import student
    if a.final:
        weeks = [config.TEST_WEEK]
        student.check_final(a.name)
    else:
        weeks = a.week or [w for w, s in student.SPLITS.items() if s == "val"]
        if config.TEST_WEEK in weeks:
            raise SystemExit(f"{config.TEST_WEEK} is the sealed test week: only --final reads it")
    res = student.evaluate_predictions(pd.read_parquet(a.predictions), weeks, a.name, n_boot=a.n_boot)
    out = student.EXP / "results" / f"{a.name}.w{'_'.join(weeks)}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=float) + "\n")
    if a.final:
        student.log_final(a.name, res)
    for s, x in res["at_share"].items():
        st, base = x["student"], x[student.SET]
        print(f"budget {float(s):.0%}: student recall {st['recall']:.4f} {st['recall_ci95_at_share']} "
              f"(policy {st['recall_by_category']['policy']:.4f}, disruption {st['recall_by_category']['disruption']:.4f}); "
              f"v2_mean {base['recall']:.4f}; diff {x['recall_diff']:+.4f} {x['recall_diff_ci95']}")
    print(f"kept at recall 0.95: student {res['at_recall_0.95']['student']:.4f}, "
          f"v2_mean {res['at_recall_0.95'][student.SET]:.4f}\n{out}")


def cmd_list(a) -> None:
    frozen = manifest._read()
    for name in questions.available():
        if name == "template":
            continue
        mod = questions.load(name)
        fp = questions.fingerprint(mod)
        weeks = sorted({(e["week"], e["scope"]) for rel, e in frozen.items()
                        if e.get("kind") == "l2_jev_scores" and e.get("question_set") == name and e.get("fingerprint") == fp})
        print(f"{name:24s} {fp}  {getattr(mod, 'DESCRIPTION', '')}")
        print(f"{'':24s} frozen: " + (", ".join(f"{w}/{s}" for w, s in weeks) or "nothing yet"))


def main() -> None:
    p = argparse.ArgumentParser(description="Score Jev question sets on layer 1's pass set.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def weeks_args(s):
        s.add_argument("--week", nargs="+", help="weeks (default: the tune weeks); the test week needs --final")
        s.add_argument("--final", action="store_true", help="the sealed test week")

    s = sub.add_parser("passset", help="freeze layer 1's pass set of a week")
    s.add_argument("--week", required=True)
    s.set_defaults(fn=cmd_passset)
    s = sub.add_parser("sample", help="freeze the retention sample of a week")
    s.add_argument("--week", required=True)
    s.add_argument("--n-coarse-hit", type=int, default=config.N_COARSE_HIT)
    s.add_argument("--n-coarse-miss", type=int, default=config.N_COARSE_MISS)
    s.add_argument("--seed", type=int, default=config.SEED)
    s.set_defaults(fn=cmd_sample)
    for name, fn, help_ in (("plan", cmd_plan, "calls and cost a run would need; nothing is called"),
                            ("run", cmd_run, "ask Jev on the labelled pass rows and the retention scope, freeze scores")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("set")
        weeks_args(s)
        s.add_argument("--scope", choices=("sample", "full"), default="sample",
                       help="retention rows besides the labelled ones: the frozen sample (default) or the whole pass set")
        s.add_argument("--limit", type=int, help="call at most this many uncached rows per week (a pilot; nothing frozen)")
        if name == "run":
            s.add_argument("--yes", action="store_true", help="skip the confirmation (only after the user has agreed)")
            s.add_argument("--concurrency", type=int, default=50)
        s.set_defaults(fn=fn)
    s = sub.add_parser("eval", help="curves, retention at recall targets, cost")
    s.add_argument("set")
    weeks_args(s)
    s.add_argument("--n-boot", type=int, default=1000)
    s.set_defaults(fn=cmd_eval)
    s = sub.add_parser("compare", help="b minus a on the same bootstrap draws")
    s.add_argument("a")
    s.add_argument("b")
    weeks_args(s)
    s.add_argument("--at-recall", type=float, nargs="+", default=list(config.TARGETS))
    s.add_argument("--at-share", type=float, nargs="+", default=list(config.SHARE_TARGETS),
                   help="also compare recall at these retention budgets (shares of the pass set)")
    s.add_argument("--threshold", type=float, nargs="+", help="also compare at these thresholds")
    s.add_argument("--n-boot", type=int, default=1000)
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("working-point", help="the set at retention budgets: threshold, recall, what is kept, cost")
    s.add_argument("set")
    weeks_args(s)
    s.add_argument("--budget", type=float, nargs="+", default=list(config.WORKING_BUDGETS),
                   help="retention budgets (shares of the pass set)")
    s.add_argument("--vs", help="also the paired recall difference against this set at the same budgets")
    s.add_argument("--include-test", action="store_true",
                   help="pool the test week with the weeks, for sets already scored there (the production threshold)")
    s.add_argument("--n-boot", type=int, default=1000)
    s.set_defaults(fn=cmd_working_point)
    s = sub.add_parser("final-report", help="the test week at the acceptance budget: fixed tune-week thresholds and "
                                            "fixed budget (the acceptance test)")
    s.add_argument("set")
    s.add_argument("--vs", required=True, help="the baseline the acceptance compares against")
    s.add_argument("--n-boot", type=int, default=1000)
    s.set_defaults(fn=cmd_final_report)
    s = sub.add_parser("baseline-report", help="the baseline set on the tune weeks -> experiments/layer2/BASELINE_REPORT.md")
    s.add_argument("--set", default="v2_scope")
    s.add_argument("--n-boot", type=int, default=1000)
    s.set_defaults(fn=cmd_baseline)
    s = sub.add_parser("pin-check", help="ask the pinned model on rows cached under jev-latest and compare")
    s.add_argument("--week", required=True)
    s.add_argument("--n", type=int, default=150, help="random design rows")
    s.add_argument("--n-band", type=int, default=150, help="rows drawn from the v2_mean score band")
    s.add_argument("--band", type=float, nargs=2, default=(0.4, 0.7), help="v2_mean score band for --n-band")
    s.add_argument("--seed", type=int, default=217)
    s.add_argument("--yes", action="store_true")
    s.add_argument("--concurrency", type=int, default=50)
    s.set_defaults(fn=cmd_pin_check)
    s = sub.add_parser("subset-check", help="ask a set with fewer questions where a reference set has answered, and "
                                            "the reference again as the yardstick; compare the shared answers")
    s.add_argument("set")
    s.add_argument("--ref", required=True, help="the set whose questions `set` is a subset of")
    weeks_args(s)
    s.add_argument("--n-relevant", type=int, default=50, help="labelled relevant rows per week")
    s.add_argument("--n-band", type=int, default=50, help="retention-sample rows per week with a score in --band")
    s.add_argument("--n-random", type=int, default=50, help="random retention-sample rows per week")
    s.add_argument("--band", type=float, nargs=2, default=(0.18, 0.65))
    s.add_argument("--thresholds", type=float, nargs="+", required=True, help="keep decisions compared at these")
    s.add_argument("--score-questions", nargs="+", default=["category", "trade_effect"],
                   help="the questions the score reads: their agreement decides, the others' is flagged")
    s.add_argument("--seed", type=int, default=219)
    s.add_argument("--yes", action="store_true")
    s.add_argument("--concurrency", type=int, default=50)
    s.set_defaults(fn=cmd_subset_check)
    s = sub.add_parser("student-snapshot", help="freeze the Jev student's data: pass rows with Jev's fields, the "
                                                "cached v2_mean answers, labels and retention samples")
    s.add_argument("--final", action="store_true", help="the sealed test week alone, after the final student is chosen")
    s.add_argument("--gcs", metavar="BUCKET", help="the cloud build (the pipeline's step): inputs from "
                   "BUCKET/frozen/layer1, the snapshot to BUCKET/snapshots/<id>, e.g. gs://trade-risk-ml")
    s.add_argument("--work", help="with --gcs: an empty folder to build in (default: a new temporary one)")
    s.add_argument("--uri-out", help="with --gcs: write the snapshot's uri to this file")
    s.add_argument("--stats-out", help="with --gcs: write what happened (JSON) to this file")
    s.set_defaults(fn=cmd_student_snapshot)
    s = sub.add_parser("student-inputs", help="the training snapshot's input files and their sizes; --upload copies "
                                              "them to the bucket the pipeline builds from")
    s.add_argument("--bucket", default="gs://trade-risk-ml")
    s.add_argument("--upload", action="store_true", help="upload (only after the plan has been agreed)")
    s.set_defaults(fn=cmd_student_inputs)
    s = sub.add_parser("student-eval", help="a student's predictions against v2_mean, paired, with intervals")
    s.add_argument("--predictions", required=True, help="parquet with week, row_id, score (local path)")
    s.add_argument("--name", required=True, help="the student run id")
    s.add_argument("--week", nargs="+", help="default: the validation week")
    s.add_argument("--final", action="store_true", help="the sealed test week, once, for the final candidate")
    s.add_argument("--n-boot", type=int, default=1000)
    s.set_defaults(fn=cmd_student_eval)
    s = sub.add_parser("list", help="question sets and what is frozen for them")
    s.set_defaults(fn=cmd_list)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
