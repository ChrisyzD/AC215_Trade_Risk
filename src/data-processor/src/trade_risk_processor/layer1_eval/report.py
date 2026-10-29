"""Write results: one method (json + md + missed csv), the leaderboard under the selection rules, and the baseline
report for the existing rules. Reports call the two design regions coarse-hit and coarse-miss (the files and the code
keep "coarse" and "dropped")."""

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from trade_risk_processor.layer1_eval import config, frame, label, manifest, methods, rules
from trade_risk_processor.layer1_eval.evaluate import (JEV55, JEV_KEEP, LABEL_REFS, MAIN, NON_EN, RECALL_MIN,
                                                       RUNTIME_MAX_S, WIDE, Evaluator, reselect)

RESULTS = config.EXP / "results"
# baseline methods as ORs of rules.components(), in report order
BASELINES = {"ours_rule": ("ours_rule",), "cqiao": ("cqiao",), "disruption_kw": ("disruption_kw",),
             "ours_or_cqiao": ("ours_rule", "cqiao"), "ours_or_kw": ("ours_rule", "disruption_kw"),
             "cqiao_or_kw": ("cqiao", "disruption_kw"), "coarse": ("ours_rule", "cqiao", "disruption_kw"),
             "haolin": ("haolin",)}
DIMENSIONS = (("llm_label", "label"), ("llm_category", "category"), ("llm_borderline_type", "borderline type"),
              ("tag_sector", "sector (Jev tag)"), ("countries", "countries mentioned"), ("english", "English title"))
REGION = {"coarse": "coarse-hit", "dropped": "coarse-miss"}
LOW_JEV = ("<0.1", "0.1-0.3")
SUB_ORDER = [b for _, _, b in label.BINS] + ["all", "screen-yes", "screen-no"]


def stratum_key(s: str) -> tuple:
    """Sort key: coarse-hit before coarse-miss, Jev bins low to high, so tables read in order."""
    region, _, b = s.partition("|")
    return region, SUB_ORDER.index(b) if b in SUB_ORDER else len(SUB_ORDER)


def stratum_name(s: str) -> str:
    """'dropped|<0.1' -> 'coarse-miss, Jev <0.1'; 'dropped|screen-no' -> 'coarse-miss, screen no'."""
    region, _, b = s.partition("|")
    name = REGION.get(region, region)
    if b in ("", "all"):
        return name
    return f"{name}, screen {b[len('screen-'):]}" if b.startswith("screen-") else f"{name}, Jev {b}"


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items() if not isinstance(v, pd.DataFrame)}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if np.isnan(x) else round(float(x), 6)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _pct(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{100 * x:.1f}%"


def _ci(c) -> str:
    return "" if c is None or any(v is None or np.isnan(v) for v in c) else f"[{100 * c[0]:.1f}, {100 * c[1]:.1f}]"


def _yes(b) -> str:
    return "yes" if b else "**no**"


def _mark(w: str, derived) -> str:
    return " (in-sample)" if w in derived else " (out-of-sample)"


def method_result(name: str, mod, ev: Evaluator, outs: dict, final: bool) -> tuple[dict, pd.DataFrame]:
    """Everything the evaluation rules ask for, for one method."""
    res = {"method": name, "description": mod.DESCRIPTION, "fingerprint": methods.fingerprint(mod),
           "derived_from": list(mod.DERIVED_FROM), "weeks": ev.weeks, "frame_rows": ev.N, "final": final,
           "git_commit": manifest.git_sha(), "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "by_reference": {}}
    if ev.is_score(outs):
        res["curve"] = {MAIN: ev.curve(outs, MAIN)}
    kept = ev.keep(mod, outs)
    res["selection"] = ev.selection(mod, kept)
    if kept is None:
        return res, pd.DataFrame()
    for ref in (r for r in LABEL_REFS if r in ev.refs):
        res["by_reference"][ref], _ = ev.score(kept, ref)
    res["kept_after_jev"] = ev.kept_after_jev(kept)
    res["diagnostics"], T = ev.diagnostics(kept)
    return res, ev.missed_table(T) if len(T) else T


def method_md(res: dict) -> str:
    weeks, derived, sel = res["weeks"], set(res["derived_from"]), res["selection"]
    L = [f"# {res['method']}{' (final)' if res['final'] else ''}", "", res["description"], "",
         f"Weeks {', '.join(weeks)}; DERIVED_FROM {res['derived_from'] or 'none'}; fingerprint {res['fingerprint']}.",
         "", "## Selection checklist", "", "| check | " + " | ".join(weeks) + " | met |",
         "|---|" + "---|" * len(weeks) + ":-:|",
         f"| layer1 runtime <= {RUNTIME_MAX_S // 60} min per week | "
         + " | ".join(f"{sel['runtime_s'].get(w, '-')} s" for w in weeks) + f" | {_yes(sel['runtime_ok'])} |"]
    if not sel["keep_rule"]:
        L += ["", f"Not selectable: {sel['why_not']}."]
    else:
        L += [f"| 1. main recall >= {RECALL_MIN:.2f} (point) | "
              + " | ".join(f"{_pct(sel['weeks'][w]['recall'])}{_mark(w, derived)}" for w in weeks)
              + f" | {_yes(all(v['ok'] for v in sel['weeks'].values()))} |",
              "| 1. holds on an out-of-sample week | " + " | ".join("" for _ in weeks)
              + f" | {_yes(sel['condition_1'])} |",
              f"| 2. recall minus coarse, 95% lower bound >= 0 | {100 * sel['diff_vs_coarse']:+.1f} pt "
              f"{_ci(sel['diff_vs_coarse_ci95'])} (weeks pooled) |" + " |" * (len(weeks) - 1)
              + f" {_yes(sel['condition_2'])} |",
              "| **eligible** |" + " |" * len(weeks) + f" **{'yes' if sel['eligible'] else 'no'}** |"]
    if "curve" in res:
        L += ["", "## Score curve (main reference)", "", "| recall | threshold | pass | share | pass 95% CI |",
              "|---:|---:|---:|---:|---|"]
        L += [f"| {k} | {v['threshold']:.6g} | {v['pass']:,} | {_pct(v['pass_share'])} | "
              f"{v['pass_ci95'][0]:,.0f}-{v['pass_ci95'][1]:,.0f} |" for k, v in res["curve"][MAIN]["at_recall"].items()]
    if not res["by_reference"]:
        return "\n".join(L) + "\n"
    refs = res["by_reference"]
    m, ne = refs[MAIN], refs[NON_EN]
    L += ["", "## Main metric: recall vs every relevant article, English titles", "",
          "| week | recall [95% CI] | conservative lower bound | relevant in sample | est. relevant articles | "
          "est. dropped |", "|---|---:|---:|---:|---:|---:|"]
    L += [f"| {w}{_mark(w, derived)} | {_pct(m['by_week'][w]['recall'])} {_ci(m['by_week'][w]['recall_ci95'])} | "
          f"{_pct(m['recall_cp_lower_by_week'].get(w))} | {m['by_week'][w]['positives_sample']} | "
          f"{m['by_week'][w]['positives_weighted']:,.0f} | {m['by_week'][w]['missed_weighted']:,.0f} |" for w in weeks]
    L += [f"| weeks pooled | {_pct(m['recall'])} {_ci(m['recall_ci95'])} | {_pct(m['recall_cp_lower'])} | "
          f"{m['positives_sample']} | {m['positives_weighted']:,.0f} | |", "",
          "Conservative lower bound: every label stratum at the 97.5% Clopper-Pearson upper limit of the relevant "
          "articles the method drops there, all at once (table below). Where no sampled relevant article was dropped "
          "the limit reflects sample size alone.", "",
          "Non-English titles, same reference, no target: " + "; ".join(
              f"{w}: {_pct(ne['by_week'][w]['recall'])} ({ne['by_week'][w]['positives_sample']} in sample)"
              for w in weeks) + ".", "", "### Per label stratum", ""] + strata_table(m)
    L += ["", "## Secondary metrics (reported only)", ""]
    if WIDE in refs:
        wide, kaj = refs[WIDE], res["kept_after_jev"]
        L += [f"| week | recall vs relevant+borderline & Jev >= {JEV_KEEP} (English) | pass | pass share | "
              f"kept after Jev >= {JEV_KEEP} (est.) |", "|---|---:|---:|---:|---:|"]
        L += [f"| {w} | {_pct(wide['by_week'][w]['recall'])} {_ci(wide['by_week'][w]['recall_ci95'])} | "
              f"{m['pass'][w]:,} | {_pct(m['pass_share'][w])} | {kaj[w]['kept']:,} |" for w in weeks]
    else:
        L += ["| week | pass | pass share |", "|---|---:|---:|"]
        L += [f"| {w} | {m['pass'][w]:,} | {_pct(m['pass_share'][w])} |" for w in weeks]
        L += ["", "These weeks have no Jev answers (Jev-free design), so the metrics that need Jev are not computed."]
    L += diag_lines(res["diagnostics"])
    if JEV55 in refs:
        j = refs[JEV55]
        L += ["", f"## Appendix: recall vs relevant & Jev >= {JEV_KEEP}, English titles (the earlier main metric)", "",
              "| week | recall [95% CI] | relevant in sample | est. relevant articles |", "|---|---:|---:|---:|"]
        L += [f"| {w} | {_pct(j['by_week'][w]['recall'])} {_ci(j['by_week'][w]['recall_ci95'])} | "
              f"{j['by_week'][w]['positives_sample']} | {j['by_week'][w]['positives_weighted']:,.0f} |" for w in weeks]
    return "\n".join(L) + "\n"


def diag_lines(d: dict) -> list[str]:
    L = ["", "## Dropped relevant or borderline articles (any Jev score, any language)", ""]
    if not d.get("dropped_sample"):
        return L + ["None in the label sample."]
    L += [f"{d['dropped_sample']} sampled, ~{d['dropped_weighted']:,.0f} articles over the weeks. Shares are of that "
          "weighted total; an article can mention several countries, so country shares add up to more than 100%.", ""]
    for col, head in DIMENSIONS:
        if col not in d["by"]:
            continue
        L += [f"| {head} | weighted | share | sampled |", "|---|---:|---:|---:|"]
        L += [f"| {r['value']} | {r['weighted']:,.0f} | {_pct(r['share'])} | {r['sampled']} |" for r in d["by"][col][:12]]
        L.append("")
    return L


def strata_table(r: dict) -> list[str]:
    L = ["| week | label stratum | sampled | articles | relevant in sample | relevant rate [CP 95%] | "
         "est. relevant articles [CP 95%] | rejected by method: sampled / articles | relevant dropped (sample) | "
         "est. relevant articles dropped [CP 95%] |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in sorted(r["strata"], key=lambda s: (s["week"], stratum_key(s["stratum"]))):
        lo, hi = s["missed_articles_cp95"]
        alo, ahi = s["relevant_articles_cp95"]
        L.append(f"| {s['week']} | {stratum_name(s['stratum'])} | {s['n']:,} | {s['articles']:,} | {s['positives']} | "
                 f"{_ci(s['relevant_rate_cp95'])} | {s['relevant_articles']:,.0f} [{alo:,.0f}-{ahi:,.0f}] | "
                 f"{s['sample_rejected']:,} / {s['articles_rejected']:,} | {s['missed']} | "
                 f"{s['missed_articles']:,.0f} [{lo:,.0f}-{hi:,.0f}] |")
    return L


def write_method(name: str, mod, ev: Evaluator, outs: dict, final: bool) -> dict:
    RESULTS.mkdir(parents=True, exist_ok=True)
    tag = f"{name}.final" if final else name
    res, missed = method_result(name, mod, ev, outs, final)
    if "curve" in res:
        res["curve"][MAIN].pop("curve").to_csv(RESULTS / f"{tag}_curve.csv", index=False)
    if len(missed):
        missed.to_csv(RESULTS / f"{tag}_missed.csv", index=False)
    (RESULTS / f"{tag}.json").write_text(json.dumps(_jsonable(res), indent=1, ensure_ascii=False) + "\n")
    (RESULTS / f"{tag}.md").write_text(method_md(res))
    return res


def leaderboard_rows(only=None) -> list[dict]:
    """Every tune-week result, its selection re-checked against the current RECALL_MIN; a result the threshold moved
    is rewritten (json and md) so the files agree with the leaderboard."""
    rows = []
    for p in sorted(RESULTS.glob("*.json")):
        r = json.loads(p.read_text())
        if r.get("final") or "selection" not in r or (only and r["method"] not in only):
            continue
        sel = reselect(r["selection"])
        if sel != r["selection"]:
            r["selection"] = sel
            p.write_text(json.dumps(_jsonable(r), indent=1, ensure_ascii=False) + "\n")
            p.with_suffix(".md").write_text(method_md(r))
        rows.append(r)
    return sorted(rows, key=lambda r: (not r["selection"]["eligible"],
                                       r["selection"].get("pass_share_all_weeks", 1.0)))


def leaderboard_table(rows: list[dict]) -> list[str]:
    weeks = sorted({w for r in rows for w in r["weeks"]}) or list(config.TUNE_WEEKS)
    L = ["| method | DERIVED_FROM | " + " | ".join(f"main recall {w}" for w in weeks) + " | cond. 1 | recall minus "
         "coarse [95% CI] | cond. 2 | runtime ok | pass share | kept after Jev / week | eligible |",
         "|---|---|" + "---:|" * len(weeks) + ":-:|---:|:-:|:-:|---:|---:|:-:|"]
    for r in rows:
        s, derived = r["selection"], set(r["derived_from"])
        if not s["keep_rule"]:
            L.append(f"| {r['method']} | {', '.join(r['derived_from']) or '-'} |" + " - |" * len(weeks)
                     + f" - | - | - | {_yes(s['runtime_ok'])} | - | - | **no** ({s['why_not']}) |")
            continue
        kaj = r.get("kept_after_jev") or {}
        L.append(f"| {r['method']} | {', '.join(r['derived_from']) or '-'} | "
                 + " | ".join(f"{_pct(s['weeks'][w]['recall'])}{'*' if w in derived else ''}" if w in s["weeks"]
                              else "-" for w in weeks)
                 + f" | {_yes(s['condition_1'])} | {100 * s['diff_vs_coarse']:+.1f} pt {_ci(s['diff_vs_coarse_ci95'])} | "
                 f"{_yes(s['condition_2'])} | {_yes(s['runtime_ok'])} | {_pct(s['pass_share_all_weeks'])} | "
                 + (" / ".join(f"{kaj[w]['kept']:,}" for w in weeks if w in kaj) or "-")
                 + f" | {'**yes**' if s['eligible'] else 'no'} |")
    return L


def write_leaderboard() -> str:
    rows = leaderboard_rows()
    win = next((r["method"] for r in rows if r["selection"]["eligible"]), None)
    L = ["# Layer 1 leaderboard", "",
         "Generated by `layer1-eval eval` / `leaderboard` from `results/*.json`; do not edit by hand. Rules: "
         "README.md, Evaluation rules. Main recall = recall against every relevant article, English titles; * = "
         f"in-sample (the week is in the method's DERIVED_FROM). Eligible = condition 1 (both tune weeks >= {RECALL_MIN:.2f}, "
         "holding on at least one out-of-sample week; every stored result is re-checked against the current value) "
         "and condition 2 (recall minus coarse, paired, 95% lower bound >= 0) and the runtime limit. Among eligible "
         "methods the lowest pass share wins.", "",
         f"**Winner:** {win or 'none yet (no method is eligible)'}", ""] + leaderboard_table(rows)
    (config.EXP / "LEADERBOARD.md").write_text("\n".join(L) + "\n")
    return win


def final_log() -> list[dict]:
    log = config.EXP / "final_runs.jsonl"
    return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []


def log_final(res: dict) -> None:
    m = res["by_reference"].get(MAIN, {})
    line = {"method": res["method"], "fingerprint": res["fingerprint"], "run_at": res["run_at"],
            "git_commit": res["git_commit"], "week": res["weeks"], "reference": MAIN, "pass": m.get("pass"),
            "recall": m.get("recall"), "recall_ci95": m.get("recall_ci95"),
            "recall_cp_lower": m.get("recall_cp_lower"), "diff_vs_coarse": res["selection"].get("diff_vs_coarse"),
            "diff_vs_coarse_ci95": res["selection"].get("diff_vs_coarse_ci95")}
    with (config.EXP / "final_runs.jsonl").open("a") as f:
        f.write(json.dumps(_jsonable(line)) + "\n")


def _breakdown(T: pd.DataFrame, col: str, top: int = 12) -> list[str]:
    g = T.groupby(col, dropna=False)["weight"].agg(["sum", "size"]).sort_values("sum", ascending=False).head(top)
    tot = T["weight"].sum()
    return [f"| {k} | {v['sum']:,.0f} | {_pct(v['sum'] / tot)} | {int(v['size'])} |" for k, v in g.iterrows()]


def baseline_report(ev: Evaluator) -> str:
    comps = {w: rules.components(frame.load(w, rules.COMPONENT_COLUMNS)) for w in ev.weeks}
    outs = {n: {w: comps[w][list(cs)].any(axis=1) for w in ev.weeks} for n, cs in BASELINES.items()}
    coarse = ev.coarse()
    for w in ev.weeks:                                      # the derived ORs are the method modules
        assert outs["coarse"][w].equals(coarse[w]), "coarse module and BASELINES differ"
    res = {}
    for n in BASELINES:                                     # every baseline computes the same components
        ev.runtime[n] = ev.runtime["coarse"]
        res[n] = write_method(n, methods.load(n), ev, outs[n], final=False)
    write_leaderboard()
    W, weeks = " / ".join(ev.weeks), ev.weeks
    L = ["# Layer 1 baseline report", "",
         f"Tune weeks {', '.join(weeks)} only (the test week is sealed). Generated by `layer1-eval baseline-report`;"
         " do not edit by hand. Rules and metrics: README.md, Evaluation rules. Coarse-hit = the articles the current "
         "coarse rule keeps, coarse-miss = the ones it drops.", ""]
    L += _label_intro(ev)
    L += ["## The baselines under the selection rules", "",
          "Main recall = recall against every relevant article, English titles; * = in-sample week (in the method's "
          "DERIVED_FROM).", ""] + leaderboard_table(leaderboard_rows(only=set(BASELINES)))
    L += ["", "Main metric with its conservative lower bound (every label stratum at its 97.5% Clopper-Pearson upper "
          "limit at once):", "", "| method | " + " | ".join(f"{w} recall [95% CI] | {w} lower bound" for w in weeks)
          + " |", "|---|" + "---:|---:|" * len(weeks)]
    for n in BASELINES:
        m = res[n]["by_reference"][MAIN]
        L.append(f"| {n} | " + " | ".join(f"{_pct(m['by_week'][w]['recall'])} {_ci(m['by_week'][w]['recall_ci95'])} | "
                                          f"{_pct(m['recall_cp_lower_by_week'][w])}" for w in weeks) + " |")
    L += ["", "Non-English titles, main reference, no target:", "", "| method | " + " | ".join(weeks) + " |",
          "|---|" + "---:|" * len(weeks)]
    for n in BASELINES:
        ne = res[n]["by_reference"][NON_EN]
        L.append(f"| {n} | " + " | ".join(f"{_pct(ne['by_week'][w]['recall'])} ({ne['by_week'][w]['positives_sample']})"
                                          for w in weeks) + " |")
    L += ["", "## Relevant articles per label stratum", "",
          "Per stratum: the relevant rate among its sampled English titles with a two-sided 95% Clopper-Pearson "
          "interval, the relevant articles it stands for, and, for the coarse rule, the relevant articles it drops "
          "(all of a coarse-miss stratum's). The coarse rule's conservative lower bound puts every stratum at the "
          "upper end of the last column at once: " + "; ".join(
              f"{w} {_pct(res['coarse']['by_reference'][MAIN]['recall_cp_lower_by_week'][w])}" for w in weeks)
          + f"; weeks pooled {_pct(res['coarse']['by_reference'][MAIN]['recall_cp_lower'])}.", ""]
    L += strata_table(res["coarse"]["by_reference"][MAIN])
    L += _low_jev_relevant(ev, coarse)
    L += ["", "## Secondary metrics (reported only)", "",
          f"| method | recall vs relevant+borderline & Jev >= {JEV_KEEP} (English) [95% CI] | pass / week ({W}) | "
          f"kept after Jev >= {JEV_KEEP} / week ({W}) |", "|---|---:|---:|---:|"]
    for n in BASELINES:
        r = res[n]
        wd = r["by_reference"][WIDE]
        L.append(f"| {n} | {_pct(wd['recall'])} {_ci(wd['recall_ci95'])} | "
                 + " / ".join(f"{wd['pass'][w]:,}" for w in weeks) + " | "
                 + " / ".join(f"{r['kept_after_jev'][w]['kept']:,}" for w in weeks) + " |")
    L += [line.replace("## Dropped", "## What the coarse rule drops: dropped", 1)
          for line in diag_lines(res["coarse"]["diagnostics"])]
    T = pd.read_csv(RESULTS / "coarse_missed.csv") if (RESULTS / "coarse_missed.csv").exists() else pd.DataFrame()
    if len(T):
        L += ["Relevant examples (highest weight first; full list with borderline ones: `results/coarse_missed.csv`):",
              ""] + [f"- [{r.llm_category}, Jev {r.score:.2f}] {r.title} ({r.SourceCommonName}) - {r.llm_note}"
                     for r in T[T["llm_label"] == "relevant"].sort_values(["weight", "score"], ascending=False)
                     .head(30).itertuples()]
    L += ["", f"# Appendix A: recall vs relevant & Jev >= {JEV_KEEP} (the earlier main metric)", "",
          "English titles; the reference the selection rules used before absolute recall became the main metric.", "",
          "| method | " + " | ".join(f"{w} [95% CI]" for w in weeks) + " | weeks pooled |",
          "|---|" + "---:|" * (len(weeks) + 1)]
    for n in BASELINES:
        j = res[n]["by_reference"][JEV55]
        L.append(f"| {n} | " + " | ".join(f"{_pct(j['by_week'][w]['recall'])} {_ci(j['by_week'][w]['recall_ci95'])}"
                                          for w in weeks) + f" | {_pct(j['recall'])} {_ci(j['recall_ci95'])} |")
    L += ["", "# Appendix B: Jev as the reference", "",
          "The earlier reference, before relevance labels existed. Jev now only sets the label strata.", ""]
    L += _jev_sections(ev, outs, comps, W)
    return "\n".join(L) + "\n"


def _low_jev_relevant(ev: Evaluator, coarse: dict) -> list[str]:
    """Every sampled title labelled relevant in a Jev < 0.3 stratum, coarse-hit or coarse-miss."""
    Lb = ev.L
    R = Lb[(Lb["llm_label"] == "relevant") & Lb["bin"].isin(LOW_JEV)].sort_values(["week", "stratum", "weight"])
    L = ["", "## Relevant articles in the Jev < 0.3 strata", "",
         f"Every sampled title labelled relevant in a stratum with Jev score below 0.3 ({len(R)} of "
         f"{int(Lb['bin'].isin(LOW_JEV).sum()):,} sampled there). Weight = articles each one stands for.", ""]
    if R.empty:
        return L + ["None."]
    info = pd.concat([frame.load_rows(w, ["title", "SourceCommonName"], g["row_id"]).assign(week=w)
                      .reset_index() for w, g in R.groupby("week")])
    R = R.merge(info, on=["week", "row_id"], how="left")
    R["coarse_keeps"] = ev._on(R, coarse)
    L += ["| week | stratum | weight | Jev | category | coarse keeps | English | title (source) | labeller's reason |",
          "|---|---|---:|---:|---|:-:|:-:|---|---|"]
    L += [f"| {r.week} | {stratum_name(r.stratum)} | {r.weight:,.1f} | {r.score:.2f} | {r.llm_category} | "
          f"{'yes' if r.coarse_keeps else 'no'} | {'yes' if r.english else 'no'} | "
          f"{str(r.title).replace('|', '/')} ({r.SourceCommonName}) | {str(r.llm_note).replace('|', '/')} |"
          for r in R.itertuples()]
    return L


def _label_intro(ev: Evaluator) -> list[str]:
    Lb = ev.L
    models = ", ".join(sorted(Lb["llm_model"].dropna().unique()))
    L = ["**Reference.** A stratified sample of the frozen design rows was labelled relevant / borderline / none from "
         f"the title alone, following `GUIDELINES_v2_scope.md`, by {models} in blind batches of ~50: each batch ran in "
         "a clean subagent context that saw only the guideline, the labelling instructions and shuffled random ids with "
         "titles (no source, URL, Jev score, rule, stratum or project background), and judged every title itself with a "
         "one-sentence reason. Fuel or gas price news with no named supply event, and summits, visits or investments "
         "with no named measure, are always borderline. Jev only sets the strata (coarse-hit or coarse-miss x Jev "
         "score bin). The sample grew over three labelling rounds, all before the design of any new method began, each "
         "drawing only from rows the round before had not taken, so every stratum is still one simple random sample. "
         "Recall is the weighted share of reference articles a rule passes, weight = 1 / (design pi x label pi); pass "
         "counts are exact over the frame.", "",
         "**Human check.** A human read every title in the coarse-miss region that the labeller called relevant in "
         "the first labelling round and found the labels essentially right (2026-10-26).", ""]
    for name, what in (("label_consistency.json", "first round"), ("label_consistency_v3.json", "second round"),
                       ("label_consistency_v4.json", "third round")):
        p = config.EXP / name
        if p.exists():
            c = json.loads(p.read_text())
            L += [f"**Labeller consistency ({what}).** {c['n']} titles were labelled a second time in separate batches "
                  f"under new ids: label agrees {_pct(c['label_agree'])} (Cohen's kappa {c['label_kappa']:.2f}), "
                  f"relevant vs rest {_pct(c['relevant_vs_rest_agree'])}, relevant or borderline vs none "
                  f"{_pct(c['relevant_or_borderline_vs_none_agree'])}, category {_pct(c['category_agree'])}.", ""]
    L += ["## Label sample", "",
          "| week | stratum | design rows | sampled | weight | relevant | borderline | none | est. relevant articles |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for (w, s), g in sorted(Lb.groupby(["week", "stratum"]), key=lambda kv: (kv[0][0], stratum_key(kv[0][1]))):
        c = g["llm_label"].value_counts()
        L.append(f"| {w} | {stratum_name(s)} | {int(g['design_rows_h'].iloc[0]):,} | {len(g):,} | "
                 f"{g['weight'].iloc[0]:,.1f} | {c.get('relevant', 0)} | {c.get('borderline', 0)} | {c.get('none', 0)} | "
                 f"{(g['weight'] * (g['llm_label'] == 'relevant')).sum():,.0f} |")
    tot = {w: (g["weight"] * (g["llm_label"] == "relevant")).sum() for w, g in Lb.groupby("week")}
    return L + ["", "Estimated relevant articles per week: " + ", ".join(f"{w} ~{v:,.0f}" for w, v in tot.items())
                + f". Non-English titles in the sample: {int((~Lb['english'].astype(bool)).sum())}. Headlines marked "
                f"unusable: {int((~Lb['llm_headline_usable'].fillna(True).astype(bool)).sum())}.", ""]


def _jev_sections(ev: Evaluator, outs: dict, comps: dict, W: str) -> list[str]:
    jrefs = [r for r in ev.refs if r.startswith("jev>=")]
    if not jrefs:
        return ["(not computed)"]
    L = ["A Jev positive is an article whose frozen v2_scope score (max of 1 - P(none) and P(trade_effect)) is at least "
         "t_ref. Recall uses the design weights (coarse-hit rows all scored, coarse-miss rows a simple random sample).",
         "", "| week | articles | coarse-hit (all scored) | coarse-miss | sampled | pi |",
         "|---|---:|---:|---:|---:|---:|"]
    for w in ev.weeks:
        D = ev.D[ev.D["week"] == w]
        nd, Nd = int((D["stratum"] == "dropped").sum()), ev.N[w] - int((D["stratum"] == "coarse").sum())
        L.append(f"| {w} | {ev.N[w]:,} | {int((D['stratum'] == 'coarse').sum()):,} | {Nd:,} | {nd:,} | {nd / Nd:.4f} |")
    stab = sorted(config.EXP.glob("jev_repeat_*.json"))
    if stab:
        L += ["", "Jev stability (same article asked twice):", ""]
        for p in stab:
            s = json.loads(p.read_text())
            L.append(f"- {s['week']}: {s['n']} articles; positive call agrees {_pct(s['agree'][str(config.T_REF)])} at "
                     f"{config.T_REF}, {_pct(s['agree'][str(config.T_REF_ALSO)])} at {config.T_REF_ALSO}; median "
                     f"|score difference| {s['abs_diff_median']:.3f}, 95th percentile {s['abs_diff_p95']:.3f}")
    for ref in jrefs:
        L += ["", f"Rules against {ref}:", "", f"| method | pass / week ({W}) | recall vs Jev [95% CI] | gold recall "
              "weighted (unweighted) |", "|---|---:|---:|---:|"]
        for n in BASELINES:
            r, _ = ev.score(outs[n], ref)
            gold = " / ".join(f"{_pct(r['gold'][w]['recall_weighted'])} ({_pct(r['gold'][w]['recall_unweighted'])})"
                              for w in ev.weeks if w in r["gold"]) or "-"
            L.append(f"| {n} | " + " / ".join(f"{r['pass'][w]:,}" for w in ev.weeks)
                     + f" | {_pct(r['recall'])} {_ci(r['recall_ci95'])} | {gold} |")
    P = ev.refs[jrefs[0]].P.copy()
    for c in ("ours_rule", "cqiao", "disruption_kw"):
        P[c] = ev._on(P, {w: comps[w][c] for w in ev.weeks})
    P["pattern"] = [" + ".join(c for c in ("ours_rule", "cqiao", "disruption_kw") if r[c]) or "none (coarse misses)"
                    for _, r in P.iterrows()]
    L += ["", f"Which rules catch the Jev positives ({jrefs[0]}, both weeks):", "",
          "| rules that pass it | weighted | share | sampled |", "|---|---:|---:|---:|"] + _breakdown(P, "pattern", 10)
    L += ["", "Gold recall: recall against all AI-labelled gold-relevant articles of the gold weeks (1,500 sampled per "
          "week, gold weights); noisy, one N_rest gold article stands for ~1,370."]
    return L
