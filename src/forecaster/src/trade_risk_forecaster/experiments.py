"""A/B tests for path (a): rolling-origin evaluation, a fixed promotion rule, and a log of every run.

Protocol (written before the first run; changes go to LOG.md):

1. **Rolling origin.** For each test year Y in ``TEST_YEARS``, fit on rows whose outcome window closed before
   Y-01-01 and forecast every row issued in Y. Out-of-fold forecasts from all years are pooled and scored. A row is
   scored only if its 8-week horizon closes by 2024-12-31; 2025 is sealed (PLAN 7) and nothing here reads it.
2. **Promotion.** A challenger replaces the champion only if, on the pooled out-of-fold rows, the paired log-loss
   difference (challenger - champion) has a 95% upper bound below 0, by bootstrap over candidates (episodes), and
   its mean Brier is no worse. A point estimate alone never promotes. The first champion is the best baseline.
3. **Every run is logged** to ``<data>/experiments/<track>/runs.jsonl``, winners and losers alike, so the number of
   looks is on record.

Baselines are refitted in every fold on the same training rows, so the comparison is like for like.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .baselines import HORIZON_DAYS, Baselines, brier, log_loss
from .hazard import HazardModel

TEST_YEARS = (2020, 2021, 2022, 2023, 2024)
SEALED_START = pd.Timestamp("2025-01-01")
BASELINES = ("stage", "stage_duration", "announced")


@dataclass(frozen=True)
class Variant:
    name: str
    groups: tuple[str, ...]
    c: float = 0.5
    class_weight: str | None = None
    note: str = ""
    extra: dict = field(default_factory=dict)


def rolling_oof(panel: pd.DataFrame, variant: Variant, horizon_days: int = HORIZON_DAYS,
                test_years=TEST_YEARS) -> pd.DataFrame:
    """Out-of-fold forecasts: hazard model and baselines, each fitted only on rows settled before the test year."""
    h = pd.Timedelta(days=horizon_days)
    weeks = horizon_days // 7
    out = []
    for y in test_years:
        start, end = pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y + 1}-01-01")
        weekly_train = panel[panel["t"] + pd.Timedelta(days=7) <= start]
        base_train = panel[panel["t"] + h <= start]
        test = panel[(panel["t"] >= start) & (panel["t"] < end) & (panel["t"] + h <= SEALED_START)]
        if test.empty or weekly_train.empty:
            continue
        model = HazardModel(c=variant.c, groups=variant.groups, class_weight=variant.class_weight).fit(weekly_train)
        b = Baselines(base_train).predict(test)
        out.append(test.assign(fold=y, p_hazard=model.p_effective_within(test, weeks),
                               **{f"p_{k}": b[k].to_numpy() for k in BASELINES}))
    return pd.concat(out) if out else pd.DataFrame()


def _row_losses(p: np.ndarray, y: np.ndarray, eps: float = 1e-3) -> tuple[np.ndarray, np.ndarray]:
    q = np.clip(p, eps, 1 - eps)
    return -(y * np.log(q) + (1 - y) * np.log(1 - q)), (p - y) ** 2


def paired(p_new: np.ndarray, p_old: np.ndarray, y: np.ndarray, groups: np.ndarray,
           n: int = 2000, seed: int = 0) -> dict:
    """Mean paired differences (new - old) in log loss and Brier, 95% intervals by bootstrap over candidates."""
    ll_new, br_new = _row_losses(p_new, y)
    ll_old, br_old = _row_losses(p_old, y)
    d_ll, d_br = ll_new - ll_old, br_new - br_old
    codes, uniq = pd.factorize(groups)
    k = len(uniq)
    sum_ll = np.bincount(codes, d_ll, minlength=k)
    sum_br = np.bincount(codes, d_br, minlength=k)
    cnt = np.bincount(codes, minlength=k).astype(float)
    rng = np.random.default_rng(seed)
    w = rng.multinomial(k, np.full(k, 1 / k), size=n).astype(float)  # how often each candidate is drawn
    ll_s = (w @ sum_ll) / (w @ cnt)
    br_s = (w @ sum_br) / (w @ cnt)
    return {"d_logloss": float(d_ll.mean()), "d_logloss_ci": np.percentile(ll_s, [2.5, 97.5]).round(6).tolist(),
            "d_brier": float(d_br.mean()), "d_brier_ci": np.percentile(br_s, [2.5, 97.5]).round(6).tolist()}


def promotes(cmp: dict) -> bool:
    return cmp["d_logloss_ci"][1] < 0 and cmp["d_brier"] <= 0


def summarize(oof: pd.DataFrame, col: str) -> dict:
    y = oof["y"].to_numpy()
    p = oof[col].to_numpy()
    out = {"logloss": round(log_loss(pd.Series(p), pd.Series(y)), 5), "brier": round(brier(pd.Series(p), pd.Series(y)), 5)}
    hard = oof["announced_date"].isna().to_numpy()  # rows with no announced date: where a forecast earns its keep
    if hard.any():
        out["logloss_no_announced"] = round(log_loss(pd.Series(p[hard]), pd.Series(y[hard])), 5)
    top = p >= np.quantile(p, 0.9) if len(p) else p
    out["recall_top10pct"] = round(float(top[y == 1].mean()), 3) if y.sum() else None
    return out


def evaluate(panel: pd.DataFrame, variant: Variant, champion: tuple[str, pd.DataFrame | None]) -> tuple[dict, pd.DataFrame]:
    """Score a variant out of fold, against the baselines and the current champion's forecasts."""
    oof = rolling_oof(panel, variant)
    y, g = oof["y"].to_numpy(), oof["candidate_id"].to_numpy()
    rec = {"variant": asdict(variant), "rows": len(oof), "events": int(oof["y"].sum()),
           "candidates": int(oof["candidate_id"].nunique()), "folds": sorted(oof["fold"].unique().tolist()),
           "hazard": summarize(oof, "p_hazard"), "baselines": {b: summarize(oof, f"p_{b}") for b in BASELINES}}
    best_base = min(BASELINES, key=lambda b: rec["baselines"][b]["logloss"])
    rec["vs_best_baseline"] = {"baseline": best_base, **paired(oof["p_hazard"].to_numpy(),
                                                              oof[f"p_{best_base}"].to_numpy(), y, g)}
    champ_name, champ_oof = champion
    old = champ_oof["p_hazard"].to_numpy() if champ_oof is not None else oof[f"p_{best_base}"].to_numpy()
    rec["vs_champion"] = {"champion": champ_name if champ_oof is not None else best_base,
                          **paired(oof["p_hazard"].to_numpy(), old, y, g)}
    rec["promoted"] = promotes(rec["vs_champion"])
    return rec, oof


def log_run(rec: dict, log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    rec = {**rec, "logged_at": datetime.now(UTC).isoformat(timespec="seconds")}
    with (log_dir / "runs.jsonl").open("a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def tournament(panel: pd.DataFrame, variants: list[Variant], log_dir: Path) -> list[dict]:
    """Run variants in order; each challenges the current champion under the promotion rule."""
    champion: tuple[str, pd.DataFrame | None] = ("best baseline", None)
    records = []
    for v in variants:
        rec, oof = evaluate(panel, v, champion)
        rec["champion_before"] = champion[0]
        if rec["promoted"]:
            champion = (v.name, oof)
        rec["champion_after"] = champion[0]
        log_run(rec, log_dir)
        records.append(rec)
    return records


def table(records: list[dict]) -> pd.DataFrame:
    rows = []
    for r in records:
        vc, vb = r["vs_champion"], r["vs_best_baseline"]
        rows.append({"variant": r["variant"]["name"], "events": r["events"], "logloss": r["hazard"]["logloss"],
                     "brier": r["hazard"]["brier"], "ll_no_ann": r["hazard"].get("logloss_no_announced"),
                     "recall_top10": r["hazard"]["recall_top10pct"],
                     "d_ll vs base": f'{vb["d_logloss"]:+.4f} [{vb["d_logloss_ci"][0]:+.4f}, {vb["d_logloss_ci"][1]:+.4f}]',
                     "vs": vc["champion"],
                     "d_ll vs champ": f'{vc["d_logloss"]:+.4f} [{vc["d_logloss_ci"][0]:+.4f}, {vc["d_logloss_ci"][1]:+.4f}]',
                     "promoted": r["promoted"]})
    return pd.DataFrame(rows)


# --- Staged search: each round challenges the current champion; stop when a whole round promotes nothing ---------

C_GRID = (0.02, 0.1, 0.5, 2.0, 10.0)


def round_features(track: str) -> list[Variant]:
    """Round 1: feature sets, simplest first (the order is fixed before any result is seen)."""
    v = [Variant("stage", ("stage",)),
         Variant("stage+time", ("stage", "time")),
         Variant("stage+time_by_stage", ("stage", "time", "time_by_stage")),
         Variant("v0 (stage+time+docs+announced)", ("stage", "time", "docs", "announced"))]
    if track in ("adcvd", "all"):
        v += [Variant("stage+time+commerce", ("stage", "time", "extra")),
              Variant("stage+time+commerce+deadline", ("stage", "time", "extra", "deadline"))]
    # added 2026-11-12 after the first search (LOG.md): a per-stage piecewise duration baseline
    v += [Variant("stage+dur_bins", ("stage", "dur_bins"))]
    if track in ("adcvd", "all"):
        v += [Variant("stage+dur_bins+commerce+deadline", ("stage", "dur_bins", "extra", "deadline"))]
    if track == "all":
        v += [Variant("all+instrument", ("stage", "time", "extra", "deadline", "instrument")),
              Variant("all+pool", ("stage", "time", "extra", "deadline", "instrument", "pool"))]
    return v


def round_c(champ: Variant) -> list[Variant]:
    return [Variant(f"{champ.name} | C={c}", champ.groups, c) for c in C_GRID if c != champ.c]


def round_addons(champ: Variant, track: str) -> list[Variant]:
    """Single additions and removals around the champion, plus class weighting (expected to hurt calibration)."""
    pool = ["time", "time_by_stage", "dur_bins", "docs", "announced"] + (["extra", "deadline"] if track != "301" else []) + (
        ["instrument", "pool"] if track == "all" else [])
    out = [Variant(f"{champ.name} +{g}", (*champ.groups, g), champ.c) for g in pool if g not in champ.groups]
    out += [Variant(f"{champ.name} -{g}", tuple(x for x in champ.groups if x != g), champ.c)
            for g in champ.groups if len(champ.groups) > 1]
    out.append(Variant(f"{champ.name} balanced", champ.groups, champ.c, class_weight="balanced"))
    return out


def search(panel: pd.DataFrame, track: str, log_dir: Path, max_rounds: int = 8) -> dict:
    """Rounds: features, then alternating C and add/remove around the champion.

    If nothing beats the baselines in round 1, the later rounds start from the variant with the lowest log loss
    (a seed, not a champion: promotion still means beating the best baseline under the rule). The search stops
    after two consecutive rounds (one C, one add/remove) promote nothing.
    """
    champ_v: Variant | None = None
    seed: Variant | None = None
    champion: tuple[str, pd.DataFrame | None] = ("best baseline", None)
    history = []
    dry = 0
    for i in range(max_rounds):
        base = champ_v or seed
        if i == 0:
            name, variants = "features", round_features(track)
        elif i % 2 == 1:
            name, variants = "C", round_c(base)
        else:
            name, variants = "add/remove", round_addons(base, track)
        promoted_any = False
        best = (np.inf, None)
        for v in variants:
            rec, oof = evaluate(panel, v, champion)
            rec.update(round=i + 1, round_name=name, champion_before=champion[0])
            if rec["promoted"]:
                champion, champ_v, promoted_any = (v.name, oof), v, True
            best = min(best, (rec["hazard"]["logloss"], v), key=lambda b: b[0])
            rec["champion_after"] = champion[0]
            log_run(rec, log_dir)
            history.append(rec)
        if champ_v is None and (seed is None or best[0] < _ll(history, seed)):
            seed = best[1]
        dry = 0 if promoted_any else dry + 1
        if i >= 1 and dry >= 2:
            break
    return {"champion": champ_v, "seed": seed, "history": history}


def _ll(history: list[dict], v: Variant) -> float:
    return min(r["hazard"]["logloss"] for r in history if r["variant"]["name"] == v.name)
