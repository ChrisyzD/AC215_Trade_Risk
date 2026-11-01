"""Write a question set's result (json + md + curve csv + missed csv), a paired comparison (json + md + rows csv), the
baseline report, and the test-week log."""

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from trade_risk_processor.layer1_eval import manifest
from trade_risk_processor.layer1_eval.report import _ci, _jsonable, _pct
from trade_risk_processor.layer2_eval import config
from trade_risk_processor.layer2_eval.evaluate import CATEGORIES

RESULTS = config.EXP / "results"


def _n(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:,.0f}"


def _t(x) -> str:
    return "-" if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))) else f"{x:.3f}"


def result_md(res: dict) -> str:
    weeks = res["weeks"]
    L = res["labels"]
    out = [f"# {res['set']}{' (final)' if res.get('final') else ''}", "", res.get("description", ""), "",
           (f"Weeks {', '.join(weeks)}; fingerprint {res['fingerprint']}, score() {res['score_source']}; inputs "
            f"{', '.join(res['inputs'])}; questions {', '.join(res['questions'])}. Retention scope: "
            + ", ".join(f"{w} {s}" for w, s in res["retention_scope"].items()) + "."), "",
           "## Layer 1's pass set and its labels", "",
           "| week | pass set | labelled, pass layer 1 (English) | relevant sampled (policy / disruption) | relevant weighted | borderline sampled | borderline weighted | layer-1 recall |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for w in weeks:
        x = L[w]
        cats = " / ".join(str(x["relevant_by_category"][c]) for c in CATEGORIES)
        out.append(f"| {w} | {x['pass_set']:,} | {x['labelled_l1_pass']:,} | {x['relevant_sampled']} ({cats}) | "
                   f"{_n(x['relevant_weighted'])} | {x['borderline_sampled']} | {_n(x['borderline_weighted'])} | "
                   f"{_pct(x['l1_recall'])} |")
    out += ["", "## Retention at recall targets", "",
            ("Recall is against every relevant article layer 1 passes, English titles, all weeks pooled; the "
             "threshold is the largest whose pooled recall reaches the target. Retention is the share of layer 1's "
             "pass set kept, with an interval that takes both the label and the retention sampling into account."), "",
            "| target | threshold [95% CI] | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |",
            "|---|---|---|---|---|---|---|---|---:|---:|"]
    for r, x in res["at_recall"].items():
        out.append(_row(r, x, weeks, x["kept_share_ci95_at_target"], x["threshold_ci95"]))
    out += ["", "## Recall at retention budgets", "",
            ("The smallest threshold that keeps at most the budget share of the pass set, and the recall there. The "
             "recall interval takes both errors: per replicate the threshold from the retention draw, then the recall "
             "on the label draw."), "",
            "| budget | threshold [95% CI] | kept share | recall [95% CI] | policy / disruption [95% CI] | per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |",
            "|---|---|---|---|---|---|---|---:|---:|"]
    for s, x in res.get("at_share", {}).items():
        out.append(_share_row(s, x, weeks))
    out += ["", "## At fixed thresholds", "",
            "| threshold | recall [95% CI] | policy / disruption | per week | kept share [95% CI] | kept per week | kept: relevant / borderline / none | end-to-end recall | conservative lower bound |",
            "|---|---|---|---|---|---|---|---:|---:|"]
    for t, x in res["at_threshold"].items():
        out.append(_row(None, x, weeks, x["kept_share_ci95"], None))
    if res.get("confusion"):
        out += ["", *confusion_md(res["confusion"])]
    c, e = res["cost"], res["e2e_check"]
    out += ["", "## Cost and checks", "",
            (f"- Tokens per article {c['tokens_per_article']:,.0f} (measured on {c['articles_measured']:,} calls), "
             f"${c['usd_per_article']:.5f} per article; at layer 1's volume "
             + ", ".join(f"{w} ${v:.2f}" for w, v in c["usd_per_week_at_l1_volume"].items()) + " per week."),
            (f"- End-to-end recall with everything kept {_pct(e['e2e_recall_at_minus_inf'])} = layer-1 recall "
             f"{_pct(e['l1_recall_pooled'])} (check)."),
            f"- Scores missing or failed: {res['nan_scores']} (never kept).",
            ("- The conservative lower bound sets every label stratum's dropped relevant articles to their 97.5% "
             "Clopper-Pearson upper limit at once; the label strata follow v2_scope's score bins, so for any set it "
             "says how much the low bins (0 relevant among their labels) could hide."),
            "", f"Full curve: `results/{res['set']}{'.final' if res.get('final') else ''}_curve.csv`."]
    return "\n".join(out) + "\n"


def _comp(x) -> str:
    return " / ".join(f"{_n(x['kept_by_label'][lab])} ({_pct(x['kept_share_by_label'][lab])})"
                      for lab in ("relevant", "borderline", "none"))


def _row(target, x, weeks, share_ci, t_ci) -> str:
    cats = " / ".join(_pct(x["recall_by_category"][c]) for c in CATEGORIES)
    per_week = ", ".join(f"{w} {_pct(v)}" for w, v in x["recall_by_week"].items())
    kept = ", ".join(f"{_n(x['kept'][w])} ({_pct(x['kept_share_by_week'][w])})" for w in weeks)
    head = (f"| {target} | {_t(x['threshold'])} {_ci_t(t_ci)} " if target is not None else f"| {_t(x['threshold'])} ")
    return (head + f"| {_pct(x['recall'])} {_ci(x['recall_ci95'])} | {cats} | {per_week} | "
            f"{_pct(x['kept_share'])} {_ci(share_ci)} | {kept} | {_comp(x)} | {_pct(x['e2e_recall'])} | "
            f"{_pct(x['recall_cp_lower'])} |")


def _share_row(share, x, weeks) -> str:
    cats = " / ".join(f"{_pct(x['recall_by_category'][c])} {_ci(x['recall_by_category_ci95_at_share'][c])}"
                      for c in CATEGORIES)
    per_week = ", ".join(f"{w} {_pct(v)}" for w, v in x["recall_by_week"].items())
    return (f"| {_pct(float(share))} | {_t(x['threshold'])} {_ci_t(x['threshold_ci95'])} | {_pct(x['kept_share'])} | "
            f"{_pct(x['recall'])} {_ci(x['recall_ci95_at_share'])} | {cats} | {per_week} | {_comp(x)} | "
            f"{_pct(x['e2e_recall'])} | {_pct(x['recall_cp_lower'])} |")


def _ci_t(c) -> str:
    return "" if c is None or any(v is None or np.isnan(v) or np.isinf(v) for v in c) else f"[{c[0]:.3f}, {c[1]:.3f}]"


def confusion_md(conf: dict) -> list[str]:
    """Jev's tag against the label class: weighted articles, sampled rows in parentheses; row shares at the end."""
    W, S = conf["weighted"], conf["sampled"]
    cols = list(W.columns)
    out = [f"## Jev `{conf['tag']}` against the label", "",
           "Labelled English rows that pass layer 1: weighted articles (sampled rows). The last column is the share "
           "of the row's articles in the tag that matches it, where one does.", "",
           "| label \\ " + conf["tag"] + " | " + " | ".join(cols) + " | total |", "|---|" + "---:|" * (len(cols) + 1)]
    for lab in sorted(W.index, key=_label_order):
        cells = [f"{_n(W.loc[lab, c])} ({int(S.loc[lab, c]) if c in S.columns else 0})" for c in cols]
        out.append(f"| {lab} | " + " | ".join(cells) + f" | {_n(W.loc[lab].sum())} ({int(S.loc[lab].sum())}) |")
    out.append("| total | " + " | ".join(f"{_n(W[c].sum())} ({int(S[c].sum()) if c in S.columns else 0})" for c in cols)
               + f" | {_n(W.to_numpy().sum())} ({int(S.to_numpy().sum())}) |")
    return out


def _label_order(lab: str) -> tuple:
    head = lab.split("/")[0]
    return ({"relevant": 0, "borderline": 1, "none": 2}.get(head, 3), lab)


def write_result(res: dict, final: bool = False) -> dict:
    tag = f"{res['set']}{'.final' if final else ''}"
    RESULTS.mkdir(parents=True, exist_ok=True)
    res = res | {"final": final, "git_commit": manifest.git_sha(),
                 "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    res["curve"].to_csv(RESULTS / f"{tag}_curve.csv", index=False)
    res["missed"].to_csv(RESULTS / f"{tag}_missed.csv", index=False)
    js = _jsonable(res)
    if res.get("confusion"):
        js["confusion"] = {"tag": res["confusion"]["tag"],
                           "weighted": _jsonable(res["confusion"]["weighted"].to_dict()),
                           "sampled": _jsonable(res["confusion"]["sampled"].astype(int).to_dict())}
    (RESULTS / f"{tag}.json").write_text(json.dumps(js, indent=1) + "\n")
    (RESULTS / f"{tag}.md").write_text(result_md(res))
    return res


def compare_md(c: dict) -> str:
    out = [f"# {c['b']} minus {c['a']}", "", f"Weeks {', '.join(c['weeks'])}; same bootstrap draws for both sets.", "",
           "## At matched recall", "",
           "| target | threshold a / b | kept share a / b | difference [95% CI] | kept difference per week | kept relevant / borderline / none: a | b |",
           "|---|---|---|---|---|---|---|"]
    for r, x in c["at_recall"].items():
        out.append(f"| {r} | {_t(x['threshold_a'])} / {_t(x['threshold_b'])} | {_pct(x['kept_share_a'])} / "
                   f"{_pct(x['kept_share_b'])} | {_pt(x['kept_share_diff'])} {_ci_pt(x['kept_share_diff_ci95'])} | "
                   + ", ".join(f"{w} {v:+,.0f}" for w, v in x["kept_diff_by_week"].items())
                   + f" | {_shares(x['kept_share_by_label_a'])} | {_shares(x['kept_share_by_label_b'])} |")
    if c.get("at_share"):
        out += ["", "## At matched retention", "",
                "| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption | kept relevant / borderline / none: a | b |",
                "|---|---|---|---|---|---|---|---|---|"]
        for s, x in c["at_share"].items():
            cats = " | ".join(f"{_pt(x['recall_diff_by_category'][k]['diff'])} {_ci_pt(x['recall_diff_by_category'][k]['ci95'])}"
                              for k in CATEGORIES)
            out.append(f"| {_pct(float(s))} | {_t(x['threshold_a'])} / {_t(x['threshold_b'])} | {_pct(x['kept_share_a'])} / "
                       f"{_pct(x['kept_share_b'])} | {_pct(x['recall_a'])} / {_pct(x['recall_b'])} | "
                       f"{_pt(x['recall_diff'])} {_ci_pt(x['recall_diff_ci95'])} | {cats} | "
                       f"{_shares(x['kept_share_by_label_a'])} | {_shares(x['kept_share_by_label_b'])} |")
    if c["at_threshold"]:
        out += ["", "## At fixed thresholds", "",
                "| threshold | recall a / b | difference [95% CI] | policy | disruption | kept share difference [95% CI] | borderline share difference [95% CI] |",
                "|---|---|---|---|---|---|---|"]
        for t, x in c["at_threshold"].items():
            cats = " | ".join(f"{_pt(x['recall_diff_by_category'][k]['diff'])} {_ci_pt(x['recall_diff_by_category'][k]['ci95'])}"
                              for k in CATEGORIES)
            out.append(f"| {t} | {_pct(x['recall_a'])} / {_pct(x['recall_b'])} | {_pt(x['recall_diff'])} "
                       f"{_ci_pt(x['recall_diff_ci95'])} | {cats} | {_pt(x['kept_share_diff'])} "
                       f"{_ci_pt(x['kept_share_diff_ci95'])} | {_pt(x['borderline_share_diff'])} "
                       f"{_ci_pt(x['borderline_share_diff_ci95'])} |")
    rows = c.get("rows")
    if isinstance(rows, pd.DataFrame) and len(rows):
        n = rows.groupby(["point", "kind"]).size()
        out += ["", "Relevant rows kept by one set only (`_rows.csv`): "
                + "; ".join(f"{p} {k} {v}" for (p, k), v in n.items()) + "."]
    return "\n".join(out) + "\n"


def working_point_md(wp: dict) -> str:
    c = wp["cost"]
    vs = wp["vs"]
    weeks = wp["weeks"]
    out = [f"# Working points: {wp['set']}", "",
           (f"Weeks {', '.join(weeks)} pooled; fingerprint {wp['fingerprint']}, score() {wp['score_source']}; retention "
            "scope " + ", ".join(f"{w} {s}" for w, s in wp["retention_scope"].items()) + "; layer 1 passes "
            + ", ".join(f"{w} {n:,}" for w, n in wp["pass_set"].items()) + " articles."), "",
           ("At each budget: the smallest threshold that keeps at most that share of layer 1's pass set, and what it "
            "keeps. Recall is against the relevant English articles layer 1 passes; its interval takes the retention "
            "and the label sampling into account. What is kept is split by label over the labelled English pass rows "
            "(shares of the kept articles). Articles per week are the mean of the weeks."
            + (f" The last column is recall minus {vs}'s at the same budget, paired, both sets read on the same "
               "retention rows." if vs else "")), "",
           ("| budget | threshold [95% CI] | kept share | articles / week | recall [95% CI] | policy [95% CI] | "
            "disruption [95% CI] | kept: relevant / borderline / none | Jev $ / week |"
            + (f" recall − {vs} [95% CI] |" if vs else "")),
           "|---|---|---|---:|---|---|---|---|---:|" + ("---|" if vs else "")]
    for s, x in wp["at_share"].items():
        cats = " | ".join(f"{_pct(x['recall_by_category'][k])} {_ci(x['recall_by_category_ci95_at_share'][k])}"
                          for k in CATEGORIES)
        row = (f"| {_pct(float(s))} | {_t(x['threshold'])} {_ci_t(x['threshold_ci95'])} | {_pct(x['kept_share'])} | "
               f"{_n(x['kept_per_week_mean'])} | {_pct(x['recall'])} {_ci(x['recall_ci95_at_share'])} | {cats} | "
               f"{_shares(x['kept_share_by_label'])} | {c['usd_per_week_mean']:.2f} |")
        if vs:
            row += f" {_pt(x['vs']['recall_diff'])} {_ci_pt(x['vs']['recall_diff_ci95'])} |"
        out.append(row)
    out += ["", (f"Jev's cost is the same at every budget: it answers every article layer 1 passes before the threshold "
                 f"is applied. {c['tokens_per_article']:,.0f} tokens per article (measured on "
                 f"{c['articles_measured']:,} calls), " + ", ".join(f"{w} ${v:.2f}" for w, v in c["usd_per_week"].items())
                 + " per week."), "",
            "| budget | kept per week | " + " | ".join(f"recall {w}" for w in weeks) + " | kept relevant / borderline / none (weighted, all weeks) |",
            "|---|---|" + "---|" * len(weeks) + "---|"]
    for s, x in wp["at_share"].items():
        out.append(f"| {_pct(float(s))} | " + ", ".join(f"{w} {_n(x['kept'][w])} ({_pct(x['kept_share_by_week'][w])})"
                                                   for w in weeks) + " | "
                   + " | ".join(_pct(x["recall_by_week"][w]) for w in weeks) + " | "
                   + " / ".join(_n(x["kept_by_label"][lab]) for lab in ("relevant", "borderline", "none")) + " |")
    return "\n".join(out) + "\n"


def write_working_point(wp: dict, tag: str) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    wp = wp | {"git_commit": manifest.git_sha(), "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (RESULTS / f"{tag}.json").write_text(json.dumps(_jsonable(wp), indent=1) + "\n")
    (RESULTS / f"{tag}.md").write_text(working_point_md(wp))


def final_report_md(fr: dict) -> str:
    a, b, tt = fr["vs"], fr["set"], fr["tune_thresholds"]
    ft, acc = fr["fixed_threshold"], fr["acceptance"]
    head = ("| set | threshold | kept share [95% CI] | articles | recall [95% CI] | policy [95% CI] | disruption [95% CI] "
            "| kept: relevant / borderline / none |")
    out = [f"# Test week {fr['week']}: {b} against {a}", "",
           (f"Budget {_pct(fr['budget'])} of layer 1's pass set (experiments/layer2/QUESTION_SETS.md, step 4). "
            "Retention from the test week's retention sample; recall against the relevant English articles layer 1 "
            "passes; intervals from the paired bootstrap (seed 215). What is kept is split by label over the labelled "
            "English pass rows."), "",
           "## 1. Fixed threshold: each set's tune-week threshold for the budget", "",
           ("The threshold that kept the budget on the tune weeks, applied to the test week as production would: what "
            "it keeps there and the recall. The kept-share interval is the retention sampling only."
            + "".join(f" {n}'s threshold is {tt[n]['from']}'s on the tune weeks (it entered the test week through a "
                      f"subset check against {tt[n]['from']}'s answers)." for n in (a, b) if tt[n]["from"] != n)), "",
           head, "|---|---|---|---:|---|---|---|---|"]
    for name, x in ((a, ft["at_a"]), (b, ft["at_b"])):
        cats = " | ".join(f"{_pct(x['recall_by_category'][k])} {_ci(x['recall_by_category_ci95'][k])}" for k in CATEGORIES)
        out.append(f"| {name} | {_t(x['threshold'])} | {_pct(x['kept_share'])} {_ci(x['kept_share_ci95'])} | "
                   f"{_n(sum(x['kept'].values()))} | {_pct(x['recall'])} {_ci(x['recall_ci95'])} | {cats} | "
                   f"{_shares(x['kept_share_by_label'])} |")
    out.append(f"| {b} − {a} | | {_pt(ft['kept_share_diff'])} {_ci_pt(ft['kept_share_diff_ci95'])} | | "
               f"{_pt(ft['recall_diff'])} {_ci_pt(ft['recall_diff_ci95'])} | "
               + " | ".join(f"{_pt(ft['recall_diff_by_category'][k]['diff'])} {_ci_pt(ft['recall_diff_by_category'][k]['ci95'])}"
                            for k in CATEGORIES) + " | |")
    out += ["", "## 2. Fixed budget: each set's threshold that keeps the budget on the test week (the acceptance test)", "",
            ("Each set's smallest threshold that keeps at most the budget share of the test week's pass set. The "
             "recall intervals take the retention and the label sampling into account. Acceptance: the paired 95% "
             f"interval of recall({b}) − recall({a}) has an upper bound ≥ 0."), "",
            head, "|---|---|---|---:|---|---|---|---|"]
    for name in (a, b):
        x = fr["at_budget"][name]
        cats = " | ".join(f"{_pct(x['recall_by_category'][k])} {_ci(x['recall_by_category_ci95_at_share'][k])}"
                          for k in CATEGORIES)
        out.append(f"| {name} | {_t(x['threshold'])} {_ci_t(x['threshold_ci95'])} | {_pct(x['kept_share'])} | "
                   f"{_n(sum(x['kept'].values()))} | {_pct(x['recall'])} {_ci(x['recall_ci95_at_share'])} | {cats} | "
                   f"{_shares(x['kept_share_by_label'])} |")
    out += ["", (f"**Acceptance: recall {b} − {a} = {_pt(acc['diff'])} {_ci_pt(acc['ci95'])}; the upper bound is "
                 f"{'≥' if acc['passed'] else '<'} 0: {'passed' if acc['passed'] else 'failed'}.**"), "",
            "The other budgets of the working-point table, reported, not part of the test:", "",
            "| budget | threshold a / b | kept share a / b | recall a / b | difference [95% CI] | policy | disruption |",
            "|---|---|---|---|---|---|---|"]
    for s, x in fr["compare"]["at_share"].items():
        cats = " | ".join(f"{_pt(x['recall_diff_by_category'][k]['diff'])} {_ci_pt(x['recall_diff_by_category'][k]['ci95'])}"
                          for k in CATEGORIES)
        out.append(f"| {_pct(float(s))} | {_t(x['threshold_a'])} / {_t(x['threshold_b'])} | {_pct(x['kept_share_a'])} / "
                   f"{_pct(x['kept_share_b'])} | {_pct(x['recall_a'])} / {_pct(x['recall_b'])} | "
                   f"{_pt(x['recall_diff'])} {_ci_pt(x['recall_diff_ci95'])} | {cats} |")
    return "\n".join(out) + "\n"


def write_final_report(fr: dict, tag: str) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    fr = fr | {"git_commit": manifest.git_sha(), "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    js = _jsonable({k: v for k, v in fr.items() if k != "compare"})
    js["compare"] = _jsonable({k: v for k, v in fr["compare"].items() if k != "rows"})
    (RESULTS / f"{tag}.json").write_text(json.dumps(js, indent=1) + "\n")
    (RESULTS / f"{tag}.md").write_text(final_report_md(fr))
    rows = fr["compare"].get("rows")
    if isinstance(rows, pd.DataFrame):
        rows.to_csv(RESULTS / f"{tag}_rows.csv", index=False)


def _shares(d: dict) -> str:
    return " / ".join(_pct(d[lab]) for lab in ("relevant", "borderline", "none"))


def write_compare(c: dict, tag: str) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{tag}.json").write_text(json.dumps(_jsonable(c), indent=1) + "\n")
    (RESULTS / f"{tag}.md").write_text(compare_md(c))
    rows = c.get("rows")
    if isinstance(rows, pd.DataFrame):
        rows.to_csv(RESULTS / f"{tag}_rows.csv", index=False)


def _pt(x) -> str:
    return "-" if x is None or np.isnan(x) else f"{100 * x:+.1f} pt"


def _ci_pt(c) -> str:
    return "" if c is None or any(v is None or np.isnan(v) for v in c) else f"[{100 * c[0]:+.1f}, {100 * c[1]:+.1f}]"


def baseline_report(res: dict) -> str:
    """BASELINE_REPORT.md: the baseline question set on the tune weeks, with how the numbers were made."""
    body = result_md(res).split("\n", 1)[1]
    head = [f"# Layer 2 baseline: {res['set']}", "",
            f"The question set `{res['set']}` (jev_lab/questions/{res['set']}.py): {res.get('description', '')} "
            "Scored on layer 1's pass set (mine_vocab_x) of the tune weeks. Every row scored here is a design row of "
            "the layer-1 evaluation or a row of the frozen full-pass-set run, whose v2_scope answers are frozen; a set "
            "with v2_scope's questions needs no Jev call.", "",
            "- **Recall** is against every article labelled relevant that layer 1 passes, English titles only, "
            "weighted by the label design (1 / (design pi × label pi)); intervals are a stratified bootstrap within "
            "the label strata (1,000 draws, seed 215).",
            "- **Retention** is the share of the pass set kept, exact when the set was scored on the whole pass set "
            "(`full`), else post-stratified from the retention sample.",
            "- **What is kept** is split by label (relevant / borderline / none) at every threshold: weighted counts "
            "over both weeks from the labelled pass rows, and shares of the kept English articles. Borderline "
            "articles (summits and visits with no measure, fuel prices with no event) are not a target.",
            "- **Recall at retention budgets** reads the curve the other way: the smallest threshold that keeps at "
            "most 15% or 20% of the pass set, and the recall there.",
            "- **End-to-end recall** counts relevant articles kept by both layers against every relevant article, "
            "including those layer 1 drops.",
            "- Jev is not deterministic: asked twice, its keep decision at one threshold agreed on 97.8-99.2% of 500 "
            "articles (experiments/layer1/jev_repeat_*.json). Differences of that size between two sets are noise.",
            "- Scores cluster at a few values, so a threshold's recall and retention move in steps; `threshold_for` "
            "treats a tie group as one step.", ""]
    return "\n".join(head) + body


def final_log() -> list[dict]:
    log = config.EXP / "final_runs.jsonl"
    return [json.loads(x) for x in log.read_text().splitlines() if x.strip()] if log.exists() else []


def log_final(res: dict) -> None:
    line = {"set": res["set"], "fingerprint": res["fingerprint"], "score_source": res["score_source"],
            "run_at": res["run_at"], "git_commit": res["git_commit"], "weeks": res["weeks"],
            "at_recall": {r: {"threshold": x["threshold"], "recall": x["recall"], "kept_share": x["kept_share"]}
                          for r, x in res["at_recall"].items()},
            "at_share": {s: {"threshold": x["threshold"], "recall": x["recall"], "kept_share": x["kept_share"]}
                         for s, x in res.get("at_share", {}).items()},
            "at_0.55": {k: res["at_threshold"]["0.55"][k] for k in ("recall", "recall_ci95", "kept_share")}}
    config.EXP.mkdir(parents=True, exist_ok=True)
    with (config.EXP / "final_runs.jsonl").open("a") as f:
        f.write(json.dumps(_jsonable(line)) + "\n")
