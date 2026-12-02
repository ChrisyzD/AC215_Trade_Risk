"""A variant's results against the reference labels, and two variants compared, as JSON and Markdown in
experiments/layer3/results/ (the numbers only: no article text)."""

import json
import math

import numpy as np
import pandas as pd

from trade_risk_processor.layer3_eval import config, metrics, run

KEY_RATES = ("relevant_precision", "relevant_recall", "relevant_f1", "kept_share", "accuracy", "policy_precision",
             "policy_recall", "disruption_precision", "disruption_recall", "borderline_precision",
             "borderline_recall", "relevant_lost_to_borderline", "relevant_lost_to_none",
             "borderline_kept_as_relevant", "none_kept_as_relevant")
WEEK_ARTICLES = 7000   # a week's layer-2 kept articles, for the cost line


def variant_name(v: dict) -> str:
    parts = [v["prompt"]] + [f"{k}={v[k]}" for k in ("model", "thinking") if v.get(k)]
    parts += [k for k in ("card", "repeat") if v.get(k)]
    return ",".join(parts)


def _classes(week: str, v: dict) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray, np.ndarray]:
    L = run.labelled(week)
    J = run.judgments(week=week, **v).set_index("row_id").loc[L["row_id"]].reset_index()
    return L, J, metrics.klass(L["label"], L["category"]), metrics.klass(J["label"], J["category"],
                                                                         J["judge_status"])


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if math.isnan(x) else round(float(x), 4)
    return x


def evaluate(week: str, prompt: str, model=None, thinking=None, card=False, repeat=False) -> dict:
    v = {"prompt": prompt, "model": model, "thinking": thinking, "card": card, "repeat": repeat}
    _, s, ident = run.variant(prompt, model, thinking)
    L, J, rc, gc = _classes(week, v)
    asked = (J["judge_status"] != "failed").to_numpy()   # a row the variant was never asked about is left out
    srs = L["srs"].to_numpy() & asked
    D = metrics.draws(int(srs.sum()), week)
    ok = J["judge_status"] == "ok"
    tok = J.loc[ok, ["tokens_in", "tokens_cached", "tokens_out", "tokens_thought"]].astype(float).mean()
    from trade_risk_processor import layer3
    per_call = layer3.usd(s["model"], tok["tokens_in"], tok["tokens_cached"], tok["tokens_out"],
                          tok["tokens_thought"]) if ok.any() else None
    res = {"variant": variant_name(v), "identity": ident | {"thinking": s["thinking"]}, "week": week,
           "rows": {"srs": int(srs.sum()), "srs_not_asked": int((L["srs"].to_numpy() & ~asked).sum()),
                    "all_labelled": len(L), "judged": int(ok.sum()),
                    "not_judged": {str(k): int(n) for k, n in J.loc[~ok, "judge_status"].value_counts().items()}},
           "reference": {"labeller": sorted(set(L["model"] + " (" + L["effort"] + ")")),
                         "classes": {str(k): int(n) for k, n in pd.Series(rc[srs]).value_counts().items()}},
           "layer3_classes": {str(k): int(n) for k, n in pd.Series(gc[srs]).value_counts().items()},
           "rates": metrics.with_ci(rc[srs], gc[srs], D),
           "confusion": metrics.confusion(rc[srs], gc[srs]),
           "fields": metrics.fields(L[srs].reset_index(drop=True), J[srs].reset_index(drop=True)),
           "by_text_source": metrics.by_source(rc[srs], gc[srs], J["text_source"].to_numpy()[srs]),
           "repairs_share": float(J.loc[ok, "repairs"].map(lambda x: len(x) > 0 if isinstance(x, (list, np.ndarray))
                                                           else False).mean()) if ok.any() else None,
           "cost": {"tokens_per_call": {k: round(float(x)) for k, x in tok.items()} if ok.any() else None,
                    "usd_per_call": per_call, "usd_per_week": per_call * WEEK_ARTICLES if per_call else None,
                    "model_versions": sorted(set(J["model_version"].dropna()))}}
    audit = L[L["audit_id"].notna()]
    if len(audit) and (week == config.DEV_WEEK or run.finals()):
        H = pd.read_csv(config.HUMAN_GOLD)[["audit_id", "human_category"]]
        A = audit.merge(H, on="audit_id", how="left")
        idx = L.index[L["audit_id"].notna()].to_numpy()
        res["human_audit"] = metrics.human(A, gc[idx], rc[idx])
    return _jsonable(res)


def compare(a: dict, b: dict, week: str) -> dict:
    """b - a on the sample rows both variants were asked about, with the same bootstrap draws."""
    La, Ja, rc, ga = _classes(week, a)
    _, Jb, _, gb = _classes(week, b)
    srs = La["srs"].to_numpy() & (Ja["judge_status"] != "failed").to_numpy() & (Jb["judge_status"] != "failed").to_numpy()
    D = metrics.draws(int(srs.sum()), week)
    ids = {k: run.variant(v["prompt"], v["model"], v["thinking"])[2] | {"input": "card" if v["card"] else "text",
                                                                          "repeat": v["repeat"]} for k, v in (("a", a), ("b", b))}
    return _jsonable({"a": variant_name(a), "b": variant_name(b), "identities": ids, "week": week,
                      "rows": int(srs.sum()),
                      "b_minus_a": metrics.paired(rc[srs], ga[srs], gb[srs], D),
                      "agreement_a_b": float((ga[srs] == gb[srs]).mean()),
                      "relevant_agreement_a_b": float((np.isin(ga[srs], ("policy", "disruption")) ==
                                                       np.isin(gb[srs], ("policy", "disruption"))).mean())})


def _pct(x) -> str:
    return "–" if x is None else f"{100 * x:.1f}%"


def _ci(t) -> str:
    return "–" if t is None or t[0] is None else f"{100 * t[0]:.1f}% [{_pct(t[1])}, {_pct(t[2])}]"


def markdown(res: dict) -> str:
    lines = [f"# {res['variant']} on {res['week']}", "",
             f"Reference: {', '.join(res['reference']['labeller'])}. Every number is agreement with that labeller, "
             "not accuracy.", "",
             f"Rows: {res['rows']['srs']} of the simple random sample ({res['rows']['srs_not_asked']} not asked), "
             f"{res['rows']['judged']} judged, not judged: {res['rows']['not_judged'] or 'none'}.", "", "| Rate | Point [95% interval] |", "|---|---|"]
    lines += [f"| {k} | {_ci(res['rates'].get(k))} |" for k in KEY_RATES]
    lines += ["", "Confusion (rows: reference, columns: layer 3):", "",
              "| | " + " | ".join([*metrics.CLASSES, "unjudged"]) + " |", "|---" * 6 + "|"]
    lines += [f"| {r} | " + " | ".join(str(res["confusion"][r][c]) for c in [*metrics.CLASSES, "unjudged"]) + " |"
              for r in metrics.CLASSES]
    f = res["fields"]
    if "policy" in f:
        p = f["policy"]
        lines += ["", f"Policy fields on the {p['rows']} rows both call relevant policy:", "",
                  "| Field | Same |", "|---|---|"]
        lines += [f"| {k} | {_pct(p.get(k))} |" for k in ("implementers_same", "implementers_overlap", "affected_same",
                                                         "instrument", "direction", "stage", "evidence",
                                                         "effective_date", "more_measures", "hs2_overlap",
                                                         "hs4_same")]
        lines += [f"| HS codes given by both / by neither | {p['hs_both_given']} / {p['hs_neither_given']} |"]
    if "disruption" in f:
        d = f["disruption"]
        lines += ["", f"Disruption fields on the {d['rows']} rows both call relevant disruption: " +
                  ", ".join(f"{k} {_pct(d.get(k))}" for k in ("disruption_type", "countries_same", "chokepoint",
                                                              "disruption_status")) + "."]
    if "borderline" in f:
        lines += ["", f"Borderline type on the {f['borderline']['rows']} rows both call borderline: "
                      f"{_pct(f['borderline']['type'])}."]
    lines += ["", "By text source: " + "; ".join(f"{s} ({x['rows']} rows): precision {_pct(x['relevant_precision'])}, "
                                                  f"recall {_pct(x['relevant_recall'])}"
                                                  for s, x in res["by_text_source"].items())]
    c = res["cost"]
    if c["tokens_per_call"]:
        lines += ["", f"Cost: {c['tokens_per_call']} tokens per call; ${c['usd_per_call']:.5f} per call, about "
                      f"${c['usd_per_week']:.2f} for {WEEK_ARTICLES:,} articles a week. Model versions: "
                      f"{', '.join(c['model_versions'])}."]
    if "human_audit" in res:
        h = res["human_audit"]
        lines += ["", f"Human audit ({h['rows']} rows, title-only human labels, {h['human_relevant']} relevant): "
                      f"reference agrees {_pct(h['reference_agrees'])}, layer 3 agrees {_pct(h['layer3_agrees'])}."]
    return "\n".join(lines) + "\n"


def _stem(res: dict) -> str:
    return f"{res['variant'].replace(',', '_').replace('=', '-')}-{res['week']}"


def _guard(path, key: str, value) -> None:
    """A results file is named by its variant string, and a variant without model= or thinking= means the profile's
    model of the day: "v1" was gemini-3.5-flash-lite on 2026-11-11 and gemini-3.8-flash later. A file that records
    another identity, or none (written before identities were recorded), is not overwritten."""
    if path.exists():
        old = json.loads(path.read_text()).get(key)
        if old != json.loads(json.dumps(value)):
            raise SystemExit(f"{path.name} holds the results of {old or 'an unrecorded identity'}, not of {value}. "
                             "Name the variant with its model and thinking, e.g. v1,model=gemini-3.8-flash,thinking=LOW")


def write(res: dict) -> str:
    out = config.results_dir()
    out.mkdir(parents=True, exist_ok=True)
    _guard(out / f"{_stem(res)}.json", "identity", res["identity"])
    (out / f"{_stem(res)}.json").write_text(json.dumps(res, indent=1) + "\n")
    md = markdown(res)
    (out / f"{_stem(res)}.md").write_text(md)
    return md


def write_compare(res: dict) -> str:
    out = config.results_dir()
    out.mkdir(parents=True, exist_ok=True)
    stem = f"compare-{res['a'].replace(',', '_').replace('=', '-')}-vs-{res['b'].replace(',', '_').replace('=', '-')}" \
           f"-{res['week']}"
    _guard(out / f"{stem}.json", "identities", res["identities"])
    (out / f"{stem}.json").write_text(json.dumps(res, indent=1) + "\n")
    lines = [f"# {res['b']} minus {res['a']} on {res['week']} ({res['rows']} rows, paired)", "",
             f"Same class on {_pct(res['agreement_a_b'])} of rows; same relevant decision on "
             f"{_pct(res['relevant_agreement_a_b'])}.", "", "| Rate | b - a [95% interval] |", "|---|---|"]
    for k in KEY_RATES:
        t = res["b_minus_a"].get(k)
        if t and t[0] is not None:
            lines.append(f"| {k} | {100 * t[0]:+.1f} pt [{100 * t[1]:+.1f}, {100 * t[2]:+.1f}] |")
    md = "\n".join(lines) + "\n"
    (out / f"{stem}.md").write_text(md)
    return md


def _kappa(a: np.ndarray, b: np.ndarray) -> float:
    po = float((a == b).mean())
    cats = sorted(set(a) | set(b))
    pe = sum(float((a == c).mean()) * float((b == c).mean()) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def check(rnd: str, variants: list[dict]) -> dict:
    """A check round against the reference: agreement of the two labellers on its random rows; on the rows where a
    variant disagrees with the reference, which side the check labeller takes; and each variant's rates against
    either labeller on the random rows (same rows, same draws)."""
    from trade_risk_processor.layer1_eval import manifest
    R = pd.read_parquet(config.check_rows_path(rnd))
    week = str(R["week"].iloc[0])
    manifest.require(config.labels_path(rnd))
    C = pd.read_parquet(config.labels_path(rnd)).set_index("row_id").loc[R["row_id"]]
    L = run.labelled(week).set_index("row_id").loc[R["row_id"]]
    ref = metrics.klass(L["label"], L["category"])
    chk = metrics.klass(C["label"], C["category"])
    rel = lambda c: np.isin(c, ("policy", "disruption"))   # noqa: E731
    A = R["in_random"].to_numpy()
    out = {"round": rnd, "week": week, "check_labeller": sorted(set(C["model"] + " (" + C["effort"] + ")")),
           "reference_labeller": sorted(set(L["model"] + " (" + L["effort"] + ")")),
           "rows": {"random": int(A.sum()), "disagreement": int(R["in_disagreement"].sum()), "all": len(R)},
           "random": {"class_agree": float((ref[A] == chk[A]).mean()), "class_kappa": _kappa(ref[A], chk[A]),
                      "relevant_agree": float((rel(ref[A]) == rel(chk[A])).mean()),
                      "relevant_kappa": _kappa(rel(ref[A]), rel(chk[A])),
                      "reference_relevant_share": float(rel(ref[A]).mean()),
                      "check_relevant_share": float(rel(chk[A]).mean()),
                      "confusion_reference_x_check": metrics.confusion(ref[A], chk[A])},
           "variants": {}}
    for v in variants:
        J = run.judgments(week=week, **v).set_index("row_id").loc[R["row_id"]]
        g = metrics.klass(J["label"], J["category"], J["judge_status"])
        asked = (J["judge_status"] != "failed").to_numpy()   # rows the variant was never asked about are left out
        Av = A & asked
        D = metrics.draws(int(Av.sum()), week)
        dis = asked & (rel(g) != rel(ref))
        sides = {"rows": int(dis.sum()), "check_sides_with_variant": int((dis & (rel(chk) == rel(g))).sum()),
                 "check_sides_with_reference": int((dis & (rel(chk) == rel(ref))).sum()),
                 "random_rows_asked": int(Av.sum())}
        keys = ("relevant_precision", "relevant_recall", "relevant_f1", "accuracy")
        vs_ref, vs_chk = metrics.with_ci(ref[Av], g[Av], D), metrics.with_ci(chk[Av], g[Av], D)
        out["variants"][variant_name(v)] = {"disagreements_with_reference": sides,
                                            "on_random_vs_reference": {k: vs_ref[k] for k in keys},
                                            "on_random_vs_check": {k: vs_chk[k] for k in keys}}
    return _jsonable(out)


def write_check(res: dict) -> str:
    out = config.results_dir()
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{res['round']}.json").write_text(json.dumps(res, indent=1) + "\n")
    r = res["random"]
    lines = [f"# Check round {res['round']} on {res['week']}", "",
             f"Check labeller {', '.join(res['check_labeller'])}; reference {', '.join(res['reference_labeller'])}. "
             f"Rows: {res['rows']['random']} random sample rows, {res['rows']['disagreement']} where a variant "
             f"disagreed with the reference ({res['rows']['all']} in all).", "",
             f"On the random rows: same class {_pct(r['class_agree'])} (kappa {r['class_kappa']:.2f}); same relevant "
             f"decision {_pct(r['relevant_agree'])} (kappa {r['relevant_kappa']:.2f}); relevant share "
             f"{_pct(r['reference_relevant_share'])} (reference) and {_pct(r['check_relevant_share'])} (check).", "",
             "| Variant | Random rows asked | Disagrees with reference | Check sides with variant | with reference | "
             "Precision vs reference | vs check | Recall vs reference | vs check |", "|---" * 9 + "|"]
    for name, v in res["variants"].items():
        s, a, b = v["disagreements_with_reference"], v["on_random_vs_reference"], v["on_random_vs_check"]
        lines.append(f"| {name} | {s['random_rows_asked']} | {s['rows']} | {s['check_sides_with_variant']} | {s['check_sides_with_reference']} | "
                     f"{_ci(a['relevant_precision'])} | {_ci(b['relevant_precision'])} | {_ci(a['relevant_recall'])} | "
                     f"{_ci(b['relevant_recall'])} |")
    md = "\n".join(lines) + "\n"
    (out / f"{res['round']}.md").write_text(md)
    return md
