"""Mining weeks (config.MINE_WEEKS): raw material for designing layer-1 methods (rules, keywords, training).

They are labelled with the Jev-free design (screen.py: a larger coarse-miss sample, only the screen yes's labelled, and a
smaller coarse-hit sample) and are never used to estimate
recall or to select a method; the tune weeks do that. A method written from them lists them in DERIVED_FROM.

  table(week)     every labelled row with all of its frame fields and its weights: final_weight = 1 / (pi x label_pi),
                  so a rule's extra pass count and how many of those are relevant can be estimated from the sample
  summary(weeks)  MINING_WEEKS.md: label counts by region, and every relevant title found in coarse-miss
"""

import pandas as pd

from trade_risk_processor.layer1_eval import config, frame

STRATA = (("coarse|all", "coarse-hit"), ("dropped|screen-yes", "coarse-miss, screen yes"),
          ("dropped|screen-no", "coarse-miss, screen no"))
LABELS = ("relevant", "borderline", "none")


def table(week: str) -> pd.DataFrame:
    """The week's labels joined with every frame field of the labelled rows."""
    T = pd.read_parquet(config.label_file(week, "labels.parquet"))
    F = frame.load_rows(week, frame.columns(week), T["row_id"])
    return T.merge(F, left_on="row_id", right_index=True, how="left", validate="1:1")


def _cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def summary(weeks: list[str]) -> str:
    """Markdown summary of the labelled mining weeks."""
    out = ["# Mining weeks", "",
           "Raw material for designing layer-1 methods: writing rules, mining keywords, training models. These weeks are",
           "never used to estimate recall or to select a method (the tune weeks do that), and a method written from them",
           "lists them in `DERIVED_FROM`. Labelled with the Jev-free design: a random sample of coarse-miss articles",
           "screened blind, every yes fully labelled (the no's are not labelled, so the relevant articles among them are",
           "not counted), plus a random sample of coarse-hit articles. The labelled tables, with every frame field and",
           "the weights, stay local:",
           "`labels/week_<d>/mining_table.parquet` (see [README.md](README.md)). Rebuilt by `layer1-eval mine-summary`.",
           "", "## Label counts", "",
           "Region articles: in the week's frame. Phase 1: the region's random sample (coarse-miss: the screened rows).",
           "Stratum rows: phase-1 rows in the stratum. Relevant, weighted: estimated relevant articles in the stratum",
           "across the whole week (sum of final_weight).", "",
           ("| Week | Stratum | Region articles | Phase 1 | Stratum rows | Labelled | Relevant | Borderline | None "
            "| Relevant, weighted |"),
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    lists = []
    for w in weeks:
        T = pd.read_parquet(config.label_file(w, "labels.parquet"))
        P1 = pd.read_parquet(config.screen_file(w, "phase1.parquet"))
        Sc = pd.read_parquet(config.screen_file(w, "screen.parquet"))
        articles = {r: round(len(g) / g["pi1"].iloc[0]) for r, g in P1.groupby("region")}
        phase1 = P1["region"].value_counts()
        rows = {"coarse|all": phase1["coarse"], **{f"dropped|screen-{a}": int((Sc["screen"] == a).sum())
                                                   for a in ("yes", "no")}}
        for s, name in STRATA:
            g = T[T["lstratum"] == s]
            if g.empty:
                out.append(f"| {w} | {name} | {articles[s.split('|')[0]]:,} | {phase1[s.split('|')[0]]:,} | "
                           f"{rows[s]:,} | 0 | not labelled | | | |")
                continue
            n = g["llm_label"].value_counts()
            region = s.split("|")[0]
            out.append(f"| {w} | {name} | {articles[region]:,} | {phase1[region]:,} | {rows[s]:,} | {len(g):,} | "
                       + " | ".join(f"{int(n.get(lab, 0)):,}" for lab in LABELS)
                       + f" | {g.loc[g['llm_label'] == 'relevant', 'final_weight'].sum():,.0f} |")
        rel = T[(T["region"] == "dropped") & (T["llm_label"] == "relevant")]
        if len(rel):
            F = frame.load_rows(w, ["title", "SourceCommonName"], rel["row_id"])
            rel = rel.assign(title=F["title"].to_numpy(), source=F["SourceCommonName"].to_numpy())
        lists.append((w, rel.sort_values(["lstratum", "llm_category", "title"]) if len(rel) else rel))
    total = sum(len(r) for _, r in lists)
    out += ["", f"## Relevant titles in coarse-miss ({total})", "",
            "Every coarse-miss title labelled relevant, with the label's category and one-sentence reason.", "",
            "| Week | Screen | Category | Title | Source | Reason |", "|---|---|---|---|---|---|"]
    for w, rel in lists:
        for r in rel.itertuples():
            out.append(f"| {w} | {r.lstratum.split('-')[-1]} | {r.llm_category} | {_cell(r.title)} | {_cell(r.source)} | "
                       f"{_cell(r.llm_note)} |")
    return "\n".join(out) + "\n"
