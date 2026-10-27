"""Link the two AI-labelled gold weeks to frame rows, and check the copied rules against the gold's own flags.

Gold rows were drawn from the same dedupe (dev/week2_sample.py), so dedupe_key(title) finds their frame row. The
gold's m_ours_rule / m_cqiao were ORed over all copies of a title, while the frame keeps the first copy's fields, so a
few disagreements are expected; many would mean the rules were copied wrong.
"""

import pandas as pd

from trade_risk_processor.jev_lab import gold as lab_gold
from trade_risk_processor.jev_lab.cli import GOLD_DIR
from trade_risk_processor.layer1_eval import config, frame, rules


def load_gold(week: str) -> pd.DataFrame:
    """Gold week (jev_lab.gold.load: weight, stratum, category, rel, ...) with the frame row_id of each article."""
    G = lab_gold.load(GOLD_DIR, week)
    M = pd.read_parquet(config.gold_map_path(week))
    return G.merge(M[["id", "row_id"]], on="id", how="left", validate="1:1")


def build_map(week: str) -> tuple[pd.DataFrame, dict]:
    G = lab_gold.load(GOLD_DIR, week)
    f = frame.load(week, [*rules.COMPONENT_COLUMNS, "dkey"])
    by_key = pd.Series(f.index, index=f["dkey"])
    G["dkey"] = G["title"].map(lambda t: rules.dedupe_key(rules.clean_title(t)))
    G["row_id"] = G["dkey"].map(by_key).astype("Int64")
    hit = G[G["row_id"].notna()]
    url_same = (f.loc[hit["row_id"].astype(int), "DocumentIdentifier"].to_numpy() == hit["url"].to_numpy()).mean()
    C = rules.components(f.loc[hit["row_id"].astype(int)])
    check = {
        "gold_rows": len(G), "mapped": len(hit), "url_identical_share": round(float(url_same), 4),
        "ours_rule_agree": round(float((C["ours_rule"].to_numpy() == hit["m_ours_rule"].astype(bool).to_numpy()).mean()), 4),
        "cqiao_agree": round(float((C["cqiao"].to_numpy() == hit["m_cqiao"].astype(bool).to_numpy()).mean()), 4),
    }
    info = {"kind": "gold_map", "week": week, "rows": len(hit), **check}
    return G[["id", "row_id"]].dropna().astype({"row_id": int}), info
