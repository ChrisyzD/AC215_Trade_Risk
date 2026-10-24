"""Validate the final v2 human audit labels, write the shareable human gold CSV and the evaluation report.

The labels are single-annotator human reference labels (dev/gold/human_audit/README.md), not adjudicated ground
truth. Human labels are read as they are and never corrected here; questionable rows are flagged for review.

Run from src/data-collector:
    uv run python dev/human_audit_eval.py           # validate, write dev/gold/human_gold_v2.csv and the report
    uv run python dev/human_audit_eval.py --check   # validate and confirm both outputs are up to date (writes nothing)
"""

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import human_audit_html as H  # noqa: E402
from human_audit_sample import CELLS, FILES, GOLD, OUT, SEED, WEEKS, read_csv, sha256  # noqa: E402

FINAL = H.LABELS_DIR / "human_audit_v2_labels_20261024-103321-207544.csv"  # ingested from the 2026-10-24 export
GOLD_OUT = GOLD / "human_gold_v2.csv"
REPORT = OUT / "human_audit_v2_report.md"
CATS = ["policy", "disruption", "none"]
HUMAN_CATS = CATS + ["unreadable"]
N_BOOT = 2000

GOLD_COLS = ["gold_id", "week", "audit_id", "date", "source", "title", "url",
             "human_category", "human_confidence", "human_notes",
             "opened_article", "category_after_reading", "notes_after_reading",
             "title_label_changed_after_opening", "review_flags"]
FLAGS = {  # review flag -> meaning (documented in the report and the README)
    "unreadable_title": "title-only category is `unreadable`; no title-only reference label",
    "confidence_missing": "title-only confidence left blank (allowed only for `unreadable`)",
    "opened_no_revised_category": "article opened but no after-reading category recorded",
    "title_changed_after_opening": "title-only label edited after the article was opened",
    "seen_before_labeling": "article and its AI label were discussed while the audit was planned",
}


def load() -> tuple[pd.DataFrame, list[str]]:
    """Final labels joined to the private key, after the integrity checks; returns (D, passed checks)."""
    ok = []
    manifest = json.loads(FILES["manifest"].read_text())
    for k in ("blind", "key", "cal_key"):
        assert sha256(FILES[k]) == manifest["outputs_sha256"][FILES[k].name], f"{FILES[k].name} changed"
    for name, digest in manifest["inputs_sha256"].items():
        assert sha256(GOLD / name) == digest, f"gold input {name} changed since the sample was drawn"
    ok.append("audit sample, private key, calibration key and the four gold input files match key/manifest.json "
              "sha256 (sample never regenerated)")

    assert H.latest(H.LABELS_DIR) == FINAL, f"a newer label file than {FINAL.name} exists; update FINAL on purpose"
    text = H.read_exact(FINAL)
    assert H.csv_version(text) == H.AUDIT_VERSION, f"{FINAL.name} is not a {H.AUDIT_VERSION} export"
    base = H.base_rows()
    labels = H.parse_labels(text, base)  # strict: 140 known ids, no duplicates, article text unchanged
    assert text == H.to_csv(base, labels), f"{FINAL.name} is not a canonical export"
    probs = {i: H.issues(v) for i, v in labels.items() if H.issues(v)}
    assert not probs, f"rows with label errors: {probs}"
    assert all(v["category"] for v in labels.values()), "unlabeled rows"
    ok.append(f"{FINAL.relative_to(OUT)}: latest {H.AUDIT_VERSION} file, audit_version {H.AUDIT_VERSION}, "
              "140 unique audit ids h001-h140, article text identical to the sample, canonical CSV (re-export is "
              "byte-identical), every row has a valid title-only category, no label-rule errors")

    v1_last = max(r["title_labeled_at"] for p in (OUT / "archive" / "v1" / "exports").glob("*.csv")
                  for r in H.parse_labels(H.read_exact(p), base).values() if r["title_labeled_at"])
    v2_first = min(v["title_labeled_at"] for v in labels.values())
    assert v2_first > v1_last, "v2 labels carry timestamps from the v1 pass"
    ok.append(f"all title-only labels made {v2_first[:16]}Z or later, after the last archived v1 label "
              f"({v1_last[:16]}Z): no v1 labels carried over")

    K, CK, CB = read_csv(FILES["key"]), read_csv(FILES["cal_key"]), read_csv(FILES["cal_blind"])
    assert set(K.audit_id) == set(labels) and K.gold_id.is_unique
    assert not set(K.gold_id) & set(CK.gold_id) and not set(labels) & set(CB.audit_id)
    assert not set(K.title) & set(CB.title)
    ok.append("labels join 1:1 to the key (140 gold ids); the 10 calibration articles are disjoint by gold id, "
              "audit id and title and are not used below")

    L = pd.DataFrame.from_dict(labels, orient="index").rename_axis("audit_id").reset_index()
    D = K.merge(L, on="audit_id", validate="1:1")
    D["final_weight"] = D.final_weight.astype(float)
    D["readable"] = D.category != "unreadable"
    D["ai_rel"] = D.ai_category != "none"
    D["hu_rel"] = D.category.isin(["policy", "disruption"])
    D["agree"] = D.ai_category == D.category
    D["review_flags"] = [";".join(f for f, on in (
        ("unreadable_title", r.category == "unreadable"),
        ("confidence_missing", not r.confidence),
        ("opened_no_revised_category", r.opened_article == "yes" and not r.category_after_reading),
        ("title_changed_after_opening", r.title_label_changed_after_opening == "yes"),
        ("seen_before_labeling", r.shown_before_labeling == "True"),
    ) if on) for r in D.itertuples()]
    return D.sort_values("audit_id", ignore_index=True), ok


def gold_csv(D: pd.DataFrame) -> str:
    """Shareable labels: no AI label, filter decision, cell or weight."""
    G = D.rename(columns={"category": "human_category", "confidence": "human_confidence", "notes": "human_notes"})
    G = G.sort_values(["week", "gold_id"])[GOLD_COLS]
    assert not set(G.columns) & {"ai_category", "ai_confidence", "layer1_keep", "audit_cell", "final_weight",
                                 "orig_weight", "orig_stratum", "m_ours_rule", "m_cqiao", "m_haolin"}
    return G.to_csv(index=False, lineterminator="\n")


# ------------------------------------------------------------------------------------------------- metrics


def kappa(a: pd.Series, b: pd.Series) -> float:
    po = (a == b).mean()
    pe = sum((a == c).mean() * (b == c).mean() for c in CATS)
    return (po - pe) / (1 - pe)


def wmean(x: np.ndarray, w: np.ndarray) -> float:
    return float((x * w).sum() / w.sum()) if w.sum() else float("nan")


def weighted(D: pd.DataFrame) -> dict[str, tuple[float, float, float]]:
    """Weighted ratio estimates over readable rows with a cell-stratified bootstrap 95% interval."""
    def stats(S: pd.DataFrame) -> dict[str, float]:
        R = S[S.readable]
        w = R.final_weight.to_numpy()
        ai_rel, ai_none = R.ai_rel.to_numpy(), ~R.ai_rel.to_numpy()
        return {
            "exact": wmean(R.agree.to_numpy(), w),
            "relevance": wmean((R.ai_rel == R.hu_rel).to_numpy(), w),
            "human_relevant_share": wmean(R.hu_rel.to_numpy(), w),
            "ai_relevant_confirmed": wmean(R.hu_rel.to_numpy()[ai_rel], w[ai_rel]),
            "ai_none_human_relevant": wmean(R.hu_rel.to_numpy()[ai_none], w[ai_none]),
        }
    point = stats(D)
    rng = np.random.default_rng(SEED)
    groups = [g for _, g in D.groupby("audit_cell")]
    boot = [stats(pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups])) for _ in range(N_BOOT)]
    return {k: (v, *np.nanpercentile([b[k] for b in boot], [2.5, 97.5])) for k, v in point.items()}


def cp_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """One-sided Clopper-Pearson upper bound for k = 0 (closed form)."""
    assert k == 0
    return 1 - (alpha) ** (1 / n)


# ------------------------------------------------------------------------------------------------- report


def table(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def report(D: pd.DataFrame, checks: list[str]) -> str:
    n = len(D)
    R = D[D.readable]
    frame = sum(pd.read_csv(GOLD / f"week_{wk}.csv").weight.sum() for wk in WEEKS)
    out = ["# Human audit v2: validation and evaluation report\n",
           ("Generated by `dev/human_audit_eval.py` from "
            f"`{FINAL.relative_to(OUT)}` (sha256 `{sha256(FINAL)[:16]}`). Single annotator, title-only labels as the "
            "primary reference; AI labels are the v2-scope gold labels (`scope_week_*.jsonl`). "
            "Do not edit by hand: rerun the script.\n"),
           "## 1. Validation\n", *[f"- {c}" for c in checks], ""]

    # ---- completion and distributions
    out += ["## 2. Completion and label distributions (unweighted, n = 140)\n",
            (f"All {n} audit articles have a title-only label; {int((D.opened_article == 'yes').sum())} were opened "
             f"and {int((D.category_after_reading != '').sum())} have an after-reading category. "
             "No after-reading confidence was collected.\n")]
    dist = pd.crosstab(D.category, D.confidence.replace("", "(blank)")).reindex(HUMAN_CATS).fillna(0).astype(int)
    dist = dist[[c for c in ["high", "medium", "low", "(blank)"] if c in dist.columns]]
    dist["total"] = dist.sum(axis=1)
    dist.loc["total"] = dist.sum()
    out += [table(dist.reset_index().rename(columns={"category": "title-only category \\ confidence"})), ""]

    # ---- title-only vs after reading
    O = D[D.category_after_reading != ""]
    ch = O[O.category != O.category_after_reading]
    out += ["## 3. Title-only vs after-reading\n",
            (f"{len(O)} articles have both labels; {len(O) - len(ch)} kept the title-only category and {len(ch)} "
             "changed it. The title-only label stays the reference; after-reading labels are kept separately.\n")]
    tv = pd.crosstab(O.category, O.category_after_reading).reindex(index=HUMAN_CATS, columns=HUMAN_CATS).fillna(0)
    out += [table(tv.astype(int).reset_index().rename(columns={"category": "title-only \\ after reading"})), "",
            table(ch[["audit_id", "category", "category_after_reading", "review_flags"]]
                  .rename(columns={"category": "title-only", "category_after_reading": "after reading"})), ""]

    # ---- review list
    F = D[D.review_flags != ""]
    out += ["## 4. Records for manual review\n",
            "Flags are informational; no label was changed. " +
            "; ".join(f"`{f}`: {m} ({int(D.review_flags.str.contains(f).sum())})" for f, m in FLAGS.items()) + ".\n",
            table(F.assign(notes=F.notes.str.replace(r"\s+", " ", regex=True).str.slice(0, 60),
                           title=F.title.str.slice(0, 60))
                  [["audit_id", "category", "confidence", "category_after_reading", "review_flags", "notes", "title"]]
                  .rename(columns={"category": "title-only", "category_after_reading": "after reading"})), ""]

    # ---- AI vs human, unweighted
    cm = pd.crosstab(D.ai_category, D.category).reindex(index=CATS, columns=HUMAN_CATS).fillna(0).astype(int)
    cm["total"] = cm.sum(axis=1)
    agree, rel = int(R.agree.sum()), int((R.ai_rel == R.hu_rel).sum())
    ai_unread = ", ".join(f"{k} {v}" for k, v in D[~D.readable].ai_category.value_counts().items())
    out += ["## 5. AI vs human (title-only)\n",
            "### 5a. Unweighted, on the audit sample\n",
            ("These numbers describe the 140 audited articles only. The sample over-represents AI-relevant, "
             "low-confidence and layer-1-dropped articles on purpose, so they are not population rates.\n"),
            table(cm.reset_index().rename(columns={"ai_category": "AI \\ human"})), "",
            (f"- Readable rows (human category not `unreadable`): {len(R)}; `unreadable` rows: {n - len(R)} "
             f"(AI labels on those: {ai_unread})."),
            (f"- Exact category agreement: {agree}/{len(R)} = {pct(agree / len(R))}; "
             f"Cohen's kappa = {kappa(R.ai_category, R.category):.2f}."),
            f"- Relevant-vs-none agreement: {rel}/{len(R)} = {pct(rel / len(R))}.", ""]
    for c in CATS:
        a, h = R[R.ai_category == c], R[R.category == c]
        out.append(f"- `{c}`: human agrees with {int(a.agree.sum())}/{len(a)} AI `{c}` labels; AI agrees with "
                   f"{int(h.agree.sum())}/{len(h)} human `{c}` labels.")
    by_cell = (D.groupby("audit_cell").apply(lambda g: pd.Series({
        "layer 1": "kept" if g.layer1_keep.iloc[0] == "True" else "dropped",
        "AI label": g.ai_category.iloc[0] if g.ai_category.nunique() == 1 else "relevant",
        "AI confidence": "high" if (g.ai_confidence == "high").all() else "med/low" if (
            g.ai_confidence != "high").all() else "any",
        "n": len(g), "readable": int(g.readable.sum()), "agree": int(g[g.readable].agree.sum()),
        "human relevant": int(g.hu_rel.sum())}), include_groups=False).reindex(list(CELLS)).reset_index())
    out += ["", "By audit cell (cells are homogeneous in layer-1 decision, AI category and AI confidence):\n",
            table(by_cell.rename(columns={"audit_cell": "cell"})), ""]
    for lab, m in (("high", R.ai_confidence == "high"), ("medium/low", R.ai_confidence != "high")):
        out.append(f"- AI confidence {lab}: exact agreement {int(R[m].agree.sum())}/{int(m.sum())} = "
                   f"{pct(R[m].agree.mean())}.")
    A = R.assign(final=np.where(R.category_after_reading.isin(CATS), R.category_after_reading, R.category))
    A = A[A.final.isin(CATS)]
    out += [(f"- Sensitivity check, after-reading category where available (else title-only): exact agreement "
             f"{int((A.final == A.ai_category).sum())}/{len(A)} = {pct((A.final == A.ai_category).mean())}."), ""]

    # ---- weighted
    W = weighted(D)
    names = {"exact": "Exact category agreement", "relevance": "Relevant-vs-none agreement",
             "human_relevant_share": "Share of articles the human calls relevant",
             "ai_relevant_confirmed": "Of AI-relevant articles, share the human calls relevant",
             "ai_none_human_relevant": "Of AI-`none` articles, share the human calls relevant"}
    wt = pd.DataFrame([{"metric": names[k], "weighted": pct(v), "95% interval": f"{pct(lo)} - {pct(hi)}"}
                       for k, (v, lo, hi) in W.items()])
    unw = {"exact": R.agree.mean(), "relevance": (R.ai_rel == R.hu_rel).mean(), "human_relevant_share": R.hu_rel.mean(),
           "ai_relevant_confirmed": R[R.ai_rel].hu_rel.mean(), "ai_none_human_relevant": R[~R.ai_rel].hu_rel.mean()}
    wt.insert(1, "unweighted (sample)", [pct(unw[k]) for k in W])
    share = D.groupby("audit_cell").final_weight.sum() / D.final_weight.sum()
    out += ["### 5b. Weighted estimates for the two gold weeks\n",
            ("Each row is weighted by `final_weight` (gold-sample weight x audit cell size / audit cell n, the inverse "
             "of its overall inclusion probability), so the estimates refer to all articles of weeks 2026-09-21 and "
             "2026-09-28 in the gold frame. Ratio estimates over readable rows; 95% percentile intervals from "
             f"{N_BOOT} bootstrap resamples within audit cells (seed {SEED}). The intervals miss between-stratum "
             "variance inside each audit cell and are too narrow when a cell has no disagreements.\n"),
            table(wt), "",
            (f"Cell D3 (layer-1 dropped, AI `none`, high confidence) carries {pct(share['D3'])} of the total weight "
             f"with {int((D.audit_cell == 'D3').sum())} articles, and K6 another {pct(share['K6'])}; the weighted "
             "numbers are therefore close to the D3 and K6 results and rest on few articles."), ""]

    # ---- layer 1
    drop, keep = D[D.layer1_keep == "False"], D[D.layer1_keep == "True"]
    d3 = D[D.audit_cell == "D3"]
    d3w = d3.final_weight.sum()
    keep_rel_w = keep[keep.hu_rel].final_weight.sum()
    hi = cp_upper(int(d3.hu_rel.sum()), len(d3))
    pi = d3.cell_n.astype(int).iloc[0] / d3.cell_size.astype(int).iloc[0]
    out += ["## 6. Layer 1 (metadata filter): what this audit can and cannot say\n",
            (f"- Dropped articles audited: {len(drop)} (cells D1-D3). Human relevant: {int(drop.hu_rel.sum())} "
             f"({', '.join(drop[drop.hu_rel].audit_id + ' ' + drop[drop.hu_rel].category)}); "
             f"`unreadable`: {int((~drop.readable).sum())}."),
            f"- Kept articles audited: {len(keep)}. Human relevant: {int(keep.hu_rel.sum())}.",
            (f"- D3 stands for about {d3w:,.0f} weighted articles; {int(d3.hu_rel.sum())} of its {len(d3)} audited "
             f"articles are human-relevant (audit inclusion probability {pi:.3f}; each article stands for "
             f"{d3.final_weight.min():,.0f}-{d3.final_weight.max():,.0f} articles). A one-sided 95% upper bound on its "
             f"relevant share is {pct(hi)}, i.e. up to ~{hi * d3w:,.0f} relevant articles, against ~{keep_rel_w:,.0f} "
             "weighted human-relevant articles among the kept ones. From D3 alone, layer-1 recall against human labels "
             f"could be anywhere from about {keep_rel_w / (keep_rel_w + hi * d3w):.2f} to 1.0."),
            ("- This audit does **not** establish population-level layer-1 recall. Recall depends on the number of "
             "relevant articles among dropped ones, which are rare and sit in cells where each audited article stands "
             "for thousands of articles; a few dozen audited articles cannot pin that count down. Use the "
             "dropped-cell results as a check for systematic misses, not as a recall estimate."), ""]

    out += ["## 7. Limitations\n",
            ("- One annotator, no adjudication: these are human reference labels pending team review, not ground "
             "truth. Disagreements with the AI are not automatically AI errors."),
            (f"- Title-only labels: GDELT has no description; {n - len(R)} titles were `unreadable` (mostly "
             f"non-English) and are excluded from agreement. After-reading labels exist for {len(O)} articles only, "
             "without a confidence."),
            ("- Three articles (flag `seen_before_labeling`) and their AI labels were discussed while the audit was "
             "planned; an earlier partial pass (v1, 42 articles, archived) used the same articles, so some v2 labels "
             "may be anchored on earlier judgments."),
            ("- The sample covers two gold weeks (2026-09-21, 2026-09-28) and inherits the gold-sample weights. "
             f"The audit weights sum to ~{D.final_weight.sum():,.0f} articles against ~{frame:,.0f} in the two weeks, "
             "because cells such as D3 mix gold strata of very different weight: weighted totals are noisy, ratios "
             "are more reliable."),
            ("- Unweighted numbers over-weight hard, relevant and dropped articles by design; only the weighted "
             "numbers speak to the two weeks, and with wide uncertainty."), ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate and compare outputs; write nothing")
    args = ap.parse_args()
    D, checks = load()
    g = gold_csv(D)
    back = pd.read_csv(io.StringIO(g), dtype=str, keep_default_na=False)
    assert len(back) == 140 and back.gold_id.is_unique and list(back.columns) == GOLD_COLS
    src = D.rename(columns={"category": "human_category", "confidence": "human_confidence", "notes": "human_notes"})
    assert back.set_index("audit_id").sort_index().equals(src.set_index("audit_id")[GOLD_COLS[:2] + GOLD_COLS[3:]])
    checks.append(f"{GOLD_OUT.name}: 140 rows, unique gold_id, round-trips through pandas with labels unchanged, no AI "
                  "label, filter decision, cell or weight column")
    rep = report(D, checks)
    if args.check:
        stale = [p.name for p, s in ((GOLD_OUT, g), (REPORT, rep)) if not p.exists() or H.read_exact(p) != s]
        print("\n".join("  pass  " + c for c in checks))
        sys.exit(f"out of date: {stale}; rerun without --check" if stale else 0)
    for p, s in ((GOLD_OUT, g), (REPORT, rep)):
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(s)
        print(f"wrote {p}")
    print("\n".join("  pass  " + c for c in checks))


if __name__ == "__main__":
    assert set(WEEKS) == {"20260921", "20260928"}
    main()
