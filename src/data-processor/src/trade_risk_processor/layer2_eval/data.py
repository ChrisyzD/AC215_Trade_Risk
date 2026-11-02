"""The frozen inputs of a layer-2 evaluation: layer 1's pass set per week, the retention sample drawn from it, and the
relevance labels joined to both.

The pass set is what the processor's layer 1 keeps of a week (mine_vocab_x on the frozen frame), split into the two
regions of the layer-1 designs: coarse-hit and coarse-miss (in the files, "coarse" and "dropped"). Recall comes from
the labelled rows that pass layer 1, with their label weights; retention from the retention sample, post-stratified to
the exact size of each region.
"""

import math

import numpy as np
import pandas as pd

from trade_risk_processor.layer1_eval import config as l1
from trade_risk_processor.layer1_eval import evaluate as l1_eval
from trade_risk_processor.layer1_eval import frame, manifest, methods, rules
from trade_risk_processor.layer2_eval import config

REGIONS = ("coarse", "dropped")
LABEL_COLUMNS = ["label_id", "week", "row_id", "lstratum", "final_weight", "n_h", "design_rows_h", "llm_label",
                 "llm_category", "llm_borderline_type"]


def build_passset(week: str) -> tuple[pd.DataFrame, dict]:
    """Rows of the week's frame that layer 1 passes, with their region. Refuses a layer-1 method whose fingerprint is
    not the accepted one, so the pass set is the processor's."""
    mod = methods.load(config.L1_METHOD)
    fp = methods.fingerprint(mod)
    if fp != config.L1_FINGERPRINT:
        raise SystemExit(f"{config.L1_METHOD} has fingerprint {fp}, not the accepted {config.L1_FINGERPRINT}: "
                         "evaluate the changed rule on layer 1 first, then update layer2_eval.config")
    manifest.require(l1.frame_path(week))
    f = frame.load(week, list(dict.fromkeys([*mod.COLUMNS, *rules.COMPONENT_COLUMNS])))
    keep = pd.Series(mod.layer1(f), index=f.index).astype(bool)
    region = np.where(rules.coarse(f), "coarse", "dropped")
    P = pd.DataFrame({"row_id": f.index[keep.to_numpy()], "region": region[keep.to_numpy()]}).reset_index(drop=True)
    if l1.design_path(week).exists():                    # the design's coarse stratum is the same rule on the same frame
        D = pd.read_parquet(l1.design_path(week))
        hit = set(D.loc[D["stratum"] == "coarse", "row_id"])
        if set(P.loc[P["region"] == "coarse", "row_id"]) != hit & set(P["row_id"]):
            raise SystemExit(f"{week}: the coarse region of the pass set differs from the design's coarse stratum")
    counts = P["region"].value_counts()
    info = {"kind": "l1_passset", "week": week, "rows": len(P), "N_frame": len(f),
            "N_coarse": int(counts.get("coarse", 0)), "N_dropped": int(counts.get("dropped", 0)),
            "method": config.L1_METHOD, "fingerprint": fp}
    return P, info


def load_passset(week: str) -> pd.DataFrame:
    manifest.require(config.passset_path(week))
    return pd.read_parquet(config.passset_path(week))


def draw_sample(week: str, P: pd.DataFrame, n_hit: int, n_miss: int, seed: int) -> tuple[pd.DataFrame, dict]:
    """The retention sample: a simple random sample of n_hit coarse-hit pass rows, and for coarse-miss every design
    row of the dropped stratum that passes layer 1 on a week with a Jev design (an SRS of coarse-miss ∩ pass, already
    answered by v2_scope), else an SRS of n_miss. Columns: row_id, region, n_h, N_h, weight, source."""
    rng = np.random.default_rng(seed)
    parts = []
    for region, n in (("coarse", n_hit), ("dropped", n_miss)):
        rows = P.loc[P["region"] == region, "row_id"].to_numpy()
        source = "srs"
        if region == "dropped" and l1.design_path(week).exists():
            D = pd.read_parquet(l1.design_path(week))
            take = np.intersect1d(D.loc[D["stratum"] == "dropped", "row_id"].to_numpy(), rows)
            source = "design"
        else:
            take = np.sort(rng.choice(rows, size=min(n, len(rows)), replace=False)) if len(rows) else rows
        parts.append(pd.DataFrame({"row_id": take, "region": region, "n_h": len(take), "N_h": len(rows),
                                   "weight": len(rows) / len(take) if len(take) else np.nan, "source": source}))
    S = pd.concat(parts, ignore_index=True)
    N = len(P)
    p = 0.25
    se = math.sqrt(sum((g["N_h"].iloc[0] / N) ** 2 * p * (1 - p) / g["n_h"].iloc[0] * (1 - g["n_h"].iloc[0] / g["N_h"].iloc[0])
                       for _, g in S.groupby("region") if g["n_h"].iloc[0]))
    info = {"kind": "l2_retention_sample", "week": week, "rows": len(S), "seed": seed, "N": N,
            "per_region": {r: {"n": int(g["n_h"].iloc[0]), "N": int(g["N_h"].iloc[0]), "source": g["source"].iloc[0]}
                           for r, g in S.groupby("region")},
            "se_share_at_p0.25": round(se, 5), "se_articles_at_p0.25": round(se * N)}
    return S, info


def load_sample(week: str) -> pd.DataFrame:
    manifest.require(config.sample_path(week))
    return pd.read_parquet(config.sample_path(week))


def load_labels(weeks) -> pd.DataFrame:
    """The frozen relevance labels of the weeks with what layer 2 needs: label stratum and weight (as `stratum`,
    `weight`), the labels, `english` from the frame and `l1` (passes layer 1). Sorted by (week, row_id), so the
    bootstrap draws are the same from one run to the next."""
    L = l1_eval.load_labels(weeks)
    if L is None:
        raise SystemExit(f"no frozen relevance labels for {', '.join(weeks)}; label them with layer1-eval first")
    L = L[L["week"].astype(str).isin(weeks)].reindex(columns=LABEL_COLUMNS)
    if L["llm_label"].isna().any():
        raise SystemExit(f"{int(L['llm_label'].isna().sum())} sampled titles have no label")
    L["week"] = L["week"].astype(str)
    parts = []
    for w, g in L.groupby("week", sort=True):
        ids = g["row_id"].to_numpy()
        g = g.copy()
        g["english"] = frame.load_rows(w, ["english"], ids)["english"].to_numpy().astype(bool)
        g["l1"] = np.isin(ids, load_passset(w)["row_id"].to_numpy())
        parts.append(g)
    out = pd.concat(parts, ignore_index=True).rename(columns={"lstratum": "stratum", "final_weight": "weight"})
    return out.sort_values(["week", "row_id"], kind="stable").reset_index(drop=True)


def rows_in_scope(week: str, scope: str, L: pd.DataFrame | None = None) -> np.ndarray:
    """row_ids a set must be scored on for one scope: the labelled rows that pass layer 1, the retention sample, or
    the whole pass set."""
    if scope == "labels":
        if L is None:
            L = load_labels([week])
        return np.sort(L.loc[(L["week"] == week) & L["l1"], "row_id"].to_numpy())
    if scope == "sample":
        return np.sort(load_sample(week)["row_id"].to_numpy())
    if scope == "full":
        return np.sort(load_passset(week)["row_id"].to_numpy())
    raise SystemExit(f"unknown scope {scope!r}; one of {config.SCOPES}")
