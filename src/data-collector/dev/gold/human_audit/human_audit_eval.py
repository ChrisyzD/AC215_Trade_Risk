"""Validate the final v2 human audit labels, write the shareable human gold CSV and the evaluation report.

The labels are single-annotator human reference labels (dev/gold/human_audit/README.md), not adjudicated ground
truth. The raw export in labels/v2/ is never modified. One annotator-confirmed rule is applied when building the
outputs (AFTER_READING_RULE); everything else is used as labeled, and questionable rows are flagged for review.

Run from src/data-collector:
    uv run python dev/gold/human_audit/human_audit_eval.py          # validate, write human_gold_v2.csv and the report
    uv run python dev/gold/human_audit/human_audit_eval.py --check  # validate; confirm both outputs are up to date
"""

import argparse
import copy
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_audit_html as H  # noqa: E402
from human_audit_sample import CELLS, FILES, GOLD, OUT, SEED, WEEKS, read_csv, sha256  # noqa: E402

FINAL = H.LABELS_DIR / "human_audit_v2_labels_20261024-103321-207544.csv"  # raw export of 2026-10-24, kept as is
FINAL_SHA256 = "74808403eb92c4e2a196c53dc29b87c1ffe52e2407758df69f9c9dd0bdc2d663"
GOLD_OUT = OUT / "human_gold_v2.csv"
REPORT = OUT / "human_audit_v2_report.md"
CATS = ["policy", "disruption", "none"]
HUMAN_CATS = CATS + ["unreadable"]
N_BOOT = 2000
AFTER_READING_RULE = ("an opened article (`opened_article = yes`) with no explicit after-reading category kept its "
                      "title-only category (confirmed by the annotator, 2026-10-24)")

GOLD_COLS = ["gold_id", "week", "audit_id", "date", "source", "title", "url",
             "human_category", "human_confidence", "human_notes",
             "opened_article", "category_after_reading", "notes_after_reading",
             "title_label_changed_after_opening", "review_flags"]
FLAGS = {  # review flag -> meaning (documented in the report and the README)
    "unreadable_title": "title-only category is `unreadable`; no title-only reference label",
    "confidence_missing": "title-only confidence left blank (allowed only for `unreadable`)",
    "title_changed_after_opening": "title-only label edited after the article was opened",
    "seen_before_labeling": "article and its AI label were discussed while the audit was planned",
}
# (AI category, human category) -> reading of the disagreeing titles; ids and counts are computed
PATTERNS = {
    ("disruption", "none"): "mostly oil, fuel and gas price moves or outlooks with no named supply event, plus "
                            "political commentary and domestic incidents",
    ("policy", "none"): "summit and visit coverage without a named measure, investment announcements, company "
                        "import plans and comments on sanctions",
    ("none", "disruption"): "human label more inclusive: war threat and gas-supply diversification",
    ("none", "policy"): "human label more inclusive: EU-Iran dialogue on nuclear cooperation (dropped by layer 1; "
                        "flagged for team review)",
    ("disruption", "policy"): "fuel prices labeled as a policy issue by the human",
}


def load() -> tuple[pd.DataFrame, list[str], list[str]]:
    """Final labels joined to the private key, after the integrity checks; returns (D, passed checks, filled ids)."""
    ok = []
    manifest = json.loads(FILES["manifest"].read_text())
    for k in ("blind", "key", "cal_key"):
        assert sha256(FILES[k]) == manifest["outputs_sha256"][FILES[k].name], f"{FILES[k].name} changed"
    for name, digest in manifest["inputs_sha256"].items():
        assert sha256(GOLD / name) == digest, f"gold input {name} changed since the sample was drawn"
    ok.append("audit sample, private key (incl. weights), calibration key and the four gold input files match "
              "key/manifest.json sha256 (sample never regenerated)")

    assert H.latest(H.LABELS_DIR) == FINAL, f"a newer label file than {FINAL.name} exists; update FINAL on purpose"
    assert sha256(FINAL) == FINAL_SHA256, f"{FINAL.name} changed since it was exported"
    text = H.read_exact(FINAL)
    assert H.csv_version(text) == H.AUDIT_VERSION, f"{FINAL.name} is not a {H.AUDIT_VERSION} export"
    base = H.base_rows()
    labels = H.parse_labels(text, base)  # strict: 140 known ids, no duplicates, article text unchanged
    assert text == H.to_csv(base, labels), f"{FINAL.name} is not a canonical export"
    probs = {i: H.issues(v) for i, v in labels.items() if H.issues(v)}
    assert not probs, f"rows with label errors: {probs}"
    assert all(v["category"] for v in labels.values()), "unlabeled rows"
    ok.append(f"raw export {FINAL.relative_to(OUT)} unchanged (sha256 pinned): audit_version {H.AUDIT_VERSION}, "
              "140 unique audit ids, article text identical to the sample, canonical CSV, every row has a valid "
              "title-only category, no label-rule errors")

    v1_last = max(r["title_labeled_at"] for p in (OUT / "archive" / "v1" / "exports").glob("*.csv")
                  for r in H.parse_labels(H.read_exact(p), base).values() if r["title_labeled_at"])
    v2_first = min(v["title_labeled_at"] for v in labels.values())
    assert v2_first > v1_last, "v2 labels carry timestamps from the v1 pass"
    ok.append(f"all labels made after the last archived v1 label ({v1_last[:16]}Z): no v1 labels carried over")

    raw = copy.deepcopy(labels)
    filled = sorted(i for i, v in labels.items() if v["opened_article"] == "yes" and not v["category_after_reading"])
    for i in filled:
        labels[i]["category_after_reading"] = labels[i]["category"]
    changed = {(i, f) for i in labels for f in H.LABEL_FIELDS if labels[i][f] != raw[i][f]}
    assert changed == {(i, "category_after_reading") for i in filled}
    ok.append(f"after-reading rule filled `category_after_reading` for {len(filled)} opened articles; no other "
              "field changed (title-only category, confidence and notes identical to the raw export)")

    K, CK, CB = read_csv(FILES["key"]), read_csv(FILES["cal_key"]), read_csv(FILES["cal_blind"])
    assert set(K.audit_id) == set(labels) and K.gold_id.is_unique
    assert not set(K.gold_id) & set(CK.gold_id) and not set(labels) & set(CB.audit_id)
    assert not set(K.title) & set(CB.title)
    ok.append("labels join 1:1 to the key; the 10 calibration articles are disjoint by gold id, audit id and title "
              "and are not used")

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
        ("title_changed_after_opening", r.title_label_changed_after_opening == "yes"),
        ("seen_before_labeling", r.shown_before_labeling == "True"),
    ) if on) for r in D.itertuples()]
    return D.sort_values("audit_id", ignore_index=True), ok, filled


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


def ids(S: pd.DataFrame) -> str:
    return ", ".join(S.audit_id)


def report(D: pd.DataFrame, checks: list[str], filled: list[str]) -> str:
    n = len(D)
    R = D[D.readable]
    frame = sum(pd.read_csv(GOLD / f"week_{wk}.csv").weight.sum() for wk in WEEKS)
    share = D.groupby("audit_cell").final_weight.sum() / D.final_weight.sum()
    first = D.groupby("audit_cell").first()
    conf = {"any": "any", "high": "high", "medlow": "medium/low"}
    cells = pd.DataFrame([{"cell": c, "layer 1": "kept" if keep else "dropped", "AI category": cat,
                           "AI confidence": conf[cf], "cell size": first.cell_size[c], "audited": q,
                           "share of weight": pct(share[c])} for c, (keep, cat, cf, q) in CELLS.items()])
    out = ["# Human audit v2 report\n",
           (f"Generated by `human_audit_eval.py` from the raw export `{FINAL.relative_to(OUT)}`; do not edit by hand. "
            "Shareable labels: `human_gold_v2.csv` (same folder).\n"),
           "## 1. Dataset and sampling\n",
           ("- **Frame**: the 3,000 AI-labeled gold articles of weeks 2026-09-21 and 2026-09-28 (v2-scope labels, "
            "`scope_week_*.jsonl`), themselves a weighted sample of the two weeks."),
           ("- **Sample**: 140 articles in 9 cells (layer-1 decision x AI category x AI confidence), simple random "
            f"sample within each cell (seed {SEED}), shuffled into anonymous ids h001-h140. `final_weight` = gold "
            "weight x cell size / audited, the inverse inclusion probability. 10 calibration articles are separate."),
           ("- **Annotation**: one annotator, blind to AI labels, filter decisions and weights, following "
            "`GUIDELINES_v2_scope.md`. The title-only label is the reference; opening the article was optional and "
            "recorded a separate after-reading category. A first pass (v1) is archived and unused."),
           (f"- **After-reading rule**: {AFTER_READING_RULE}. Applied to {len(filled)} articles ({', '.join(filled)}); "
            "the raw export keeps them blank."),
           "", table(cells), "",
           "Validation (all pass):\n", *[f"- {c}" for c in checks], ""]

    # ---- completion and distribution
    dist = pd.crosstab(D.category, D.confidence.replace("", "(blank)")).reindex(HUMAN_CATS).fillna(0).astype(int)
    dist = dist[[c for c in ["high", "medium", "low", "(blank)"] if c in dist.columns]]
    dist["total"] = dist.sum(axis=1)
    dist.loc["total"] = dist.sum()
    O = D[D.opened_article == "yes"]
    ch = O[O.category != O.category_after_reading]
    out += ["## 2. Completion and category distribution\n",
            (f"All {n} articles have a title-only label. {len(O)} were opened; after reading, {len(O) - len(ch)} kept "
             f"the title-only category ({len(filled)} of them by the after-reading rule) and {len(ch)} changed it, "
             f"all from `unreadable`: " + ", ".join(f"{r.audit_id} to {r.category_after_reading}"
                                                     for r in ch.itertuples()) + "."),
            "", table(dist.reset_index().rename(columns={"category": "title-only category \\ confidence"})), ""]
    assert (ch.category == "unreadable").all()

    # ---- agreement
    cm = pd.crosstab(D.ai_category, D.category).reindex(index=CATS, columns=HUMAN_CATS).fillna(0).astype(int)
    cm["total"] = cm.sum(axis=1)
    W = weighted(D)
    names = {"exact": "Exact category agreement", "relevance": "Relevant-vs-none agreement",
             "human_relevant_share": "Human-relevant share",
             "ai_relevant_confirmed": "AI-relevant that the human calls relevant",
             "ai_none_human_relevant": "AI-`none` that the human calls relevant"}
    unw = {"exact": R.agree.mean(), "relevance": (R.ai_rel == R.hu_rel).mean(), "human_relevant_share": R.hu_rel.mean(),
           "ai_relevant_confirmed": R[R.ai_rel].hu_rel.mean(), "ai_none_human_relevant": R[~R.ai_rel].hu_rel.mean()}
    wt = pd.DataFrame([{"metric": names[k], "unweighted (sample)": pct(unw[k]), "weighted (two weeks)": pct(v),
                        "95% interval": f"{pct(lo)} - {pct(hi)}"} for k, (v, lo, hi) in W.items()])
    by_cell = pd.DataFrame([{"cell": c, "readable": int(g.readable.sum()), "agree": int(g[g.readable].agree.sum()),
                             "human relevant": int(g.hu_rel.sum())} for c, g in D.groupby("audit_cell")])
    hi_conf = R.ai_confidence == "high"
    assert R[R.audit_cell.isin(["D3", "K6"])].agree.all()
    S = R[D.shown_before_labeling[R.index] != "True"]
    out += ["## 3. AI-human agreement (title-only labels)\n",
            (f"Over the {len(R)} readable articles ({n - len(R)} `unreadable` excluded). Unweighted numbers describe "
             "the sample, which over-represents AI-relevant, low-confidence and layer-1-dropped articles on purpose. "
             "Weighted numbers use `final_weight` and refer to the two gold weeks; intervals are 95% percentile "
             f"intervals from {N_BOOT} bootstrap resamples within cells and are too narrow where a cell has no "
             "disagreement."),
            "", table(cm.reset_index().rename(columns={"ai_category": "AI \\ human"})), "", table(wt), "",
            (f"- Cohen's kappa (unweighted) {kappa(R.ai_category, R.category):.2f}. Agreement is "
             f"{pct(R[hi_conf].agree.mean())} on high-confidence AI labels and {pct(R[~hi_conf].agree.mean())} on "
             f"medium/low ones; {pct(S.agree.mean())} without the articles seen before labeling."),
            (f"- **Weighted agreement is dominated by D3** (layer-1 dropped, AI `none`, high confidence): it carries "
             f"{pct(share['D3'])} of the weight with {int(R.audit_cell.eq('D3').sum())} readable audited articles, "
             f"all in agreement; with K6 ({pct(share['K6'])}, also in full agreement) the two cells carry "
             f"{pct(share['D3'] + share['K6'])}. The high weighted numbers mostly reflect agreement on these "
             "AI-`none`, high-confidence articles and say little about the cells where disagreements occur. Per cell:"),
            "", table(by_cell), ""]

    # ---- disagreement patterns
    Dis = R[~R.agree]
    out += ["## 4. Main disagreement patterns\n",
            ("These are observed differences between the AI label and one annotator's title-only label, not "
             "confirmed AI labeling errors: some may be human errors or genuine ambiguity under the guidelines, and "
             "they are pending team review. The descriptions summarize the titles in each group.\n")]
    for (a, h), g in sorted(Dis.groupby(["ai_category", "category"]), key=lambda x: -len(x[1])):
        out.append(f"- **AI `{a}` -> human `{h}`** ({len(g)}; cells "
                   + ", ".join(f"{c} {k}" for c, k in g.audit_cell.value_counts().items())
                   + f"): {PATTERNS[(a, h)]}. {ids(g)}.")
    out += [(f"- `unreadable` ({n - len(R)}): AI labels on these are "
             + ", ".join(f"{k} {v}" for k, v in D[~D.readable].ai_category.value_counts().items()) + "."), ""]

    # ---- limitations and review issues
    drop, keep = D[D.layer1_keep == "False"], D[D.layer1_keep == "True"]
    d3 = D[D.audit_cell == "D3"]
    d3w, keep_rel_w = d3.final_weight.sum(), keep[keep.hu_rel].final_weight.sum()
    hi = cp_upper(int(d3.hu_rel.sum()), len(d3))
    flag = {f: D[D.review_flags.str.contains(f)] for f in FLAGS}
    out += ["## 5. Limitations and remaining review issues\n",
            ("- **Single annotator, no adjudication**: human reference labels pending team review, not ground truth; "
             "a disagreement is not automatically an AI error. Labels are judged from titles alone (GDELT has no "
             "description)."),
            (f"- **No layer-1 recall estimate**: of {len(drop)} audited dropped articles the human calls "
             f"{int(drop.hu_rel.sum())} relevant ({ids(drop[drop.hu_rel])}). D3 stands for ~{d3w:,.0f} articles with "
             f"{len(d3)} audited and none relevant, which still allows up to {pct(hi)} relevant (one-sided 95%), "
             f"i.e. ~{hi * d3w:,.0f} articles against ~{keep_rel_w:,.0f} human-relevant kept ones: recall could be "
             f"anywhere from about {keep_rel_w / (keep_rel_w + hi * d3w):.2f} to 1.0."),
            (f"- **Weighted totals are noisy**: audit weights sum to ~{D.final_weight.sum():,.0f} articles against "
             f"~{frame:,.0f} in the two weeks, because cells such as D3 mix gold strata of very different weight; "
             "use ratios, not totals."),
            ("- **Possible anchoring**: three articles and their AI labels were discussed while the audit was "
             "planned, and the archived v1 pass labeled 42 of the same articles."),
            "",
            "Open review items (flags in `review_flags`):\n",
            (f"- `unreadable` ({ids(flag['unreadable_title'])}) covers non-English titles and also English strings "
             "that are not headlines (tags, page ids, a picture-story caption); the team should agree on one rule."),
            f"- Confidence missing: {ids(flag['confidence_missing'])}.",
            f"- Title-only label edited after opening the article: {ids(flag['title_changed_after_opening'])}.",
            f"- Seen before labeling: {ids(flag['seen_before_labeling'])}.",
            (f"- {ids(drop[drop.hu_rel])} is the only dropped article the human calls relevant; whether it is trade "
             "policy under the guidelines decides whether layer 1 missed anything in the audit."), ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate and compare outputs; write nothing")
    args = ap.parse_args()
    D, checks, filled = load()
    g = gold_csv(D)
    back = pd.read_csv(io.StringIO(g), dtype=str, keep_default_na=False)
    assert len(back) == 140 and back.gold_id.is_unique and list(back.columns) == GOLD_COLS
    src = D.rename(columns={"category": "human_category", "confidence": "human_confidence", "notes": "human_notes"})
    assert back.set_index("audit_id").sort_index().equals(src.set_index("audit_id")[GOLD_COLS[:2] + GOLD_COLS[3:]])
    checks.append(f"{GOLD_OUT.name}: 140 rows, unique gold_id, round-trips through pandas unchanged, no AI label, "
                  "filter decision, cell or weight column")
    rep = report(D, checks, filled)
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
