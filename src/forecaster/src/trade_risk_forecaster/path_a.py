"""Train path (a) v0 on development rows and score it against the baselines on validation (PLAN 3.6, 7).

Periods (PLAN 7): development before 2023-07-01, validation 2023-07-01 to 2024-12-31, 2025 sealed. A row is used
only if its outcome window closes inside its period, so no label depends on a later period:
- hazard training rows: ``t + 7 days <= DEV_END`` (one week ahead);
- baseline training rows and every scored row: ``t + horizon <= period end``.
Validation forecasts issued after 2024-11-05 would settle in 2025, so they are not scored (they wait for the
single opening of 2025).

Writes ``metrics.json`` and ``predictions.parquet`` to the run folder, and logs to Weights & Biases when asked.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .baselines import HORIZON_DAYS, Baselines, brier, build_panel, log_loss
from .hazard import HazardModel

DEV_END = pd.Timestamp("2023-07-01")
VAL_END = pd.Timestamp("2025-01-01")  # exclusive: the sealed period starts here
SEALED_START = pd.Timestamp("2025-01-01")
WARN_AT = 0.5  # a forecast at or above this counts as a warning for event recall
# Fewer settled events than this and a period's comparison is reported as inconclusive (PLAN 7, underpowered),
# whatever the point estimates say: a bootstrap over a handful of events cannot carry a conclusion
MIN_EVENTS = 10


class SealedPeriodError(RuntimeError):
    """Raised when a run would look at the sealed 2025 period."""


def registry_snapshot(registry_dir: Path) -> dict:
    """sha256 of the two tables the run reads, so a tracked run names its data."""
    out = {}
    for name in ("candidates.parquet", "stage_events.parquet"):
        out[name] = hashlib.sha256((registry_dir / name).read_bytes()).hexdigest()
    return out


def code_version() -> str:
    if v := os.environ.get("CODE_VERSION"):
        return v
    try:
        return subprocess.check_output(["git", "rev-parse", "--short=7", "HEAD"], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def scored(panel: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, horizon_days: int) -> pd.DataFrame:
    """Rows issued in [start, end) whose horizon closes by ``end``."""
    m = (panel["t"] >= start) & (panel["t"] + pd.Timedelta(days=horizon_days) <= end)
    return panel[m]


def bootstrap_diff(a: np.ndarray, b: np.ndarray, y: np.ndarray, groups: np.ndarray,
                   n: int = 2000, seed: int = 0) -> dict:
    """Paired Brier difference mean(a) - mean(b), 95% interval by resampling candidates (episodes), not rows."""
    rng = np.random.default_rng(seed)
    uniq = np.unique(groups)
    idx = {g: np.flatnonzero(groups == g) for g in uniq}
    d = (a - y) ** 2 - (b - y) ** 2
    stats = []
    for _ in range(n):
        pick = np.concatenate([idx[g] for g in rng.choice(uniq, size=len(uniq), replace=True)])
        stats.append(d[pick].mean())
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return {"diff": round(float(d.mean()), 5), "ci95": [round(float(lo), 5), round(float(hi), 5)]}


def calibration(p: np.ndarray, y: np.ndarray, bins=(0, 0.05, 0.2, 0.5, 0.8, 1.0001)) -> list[dict]:
    out = []
    for lo, hi in zip(bins[:-1], bins[1:], strict=False):
        m = (p >= lo) & (p < hi)
        if m.any():
            out.append({"bin": f"[{lo:g}, {min(hi, 1):g})", "n": int(m.sum()),
                        "mean_p": round(float(p[m].mean()), 3), "rate": round(float(y[m].mean()), 3)})
    return out


def score(preds: dict[str, np.ndarray], y: np.ndarray, groups: np.ndarray, base_rate: float) -> dict:
    n_events = int(y.sum())
    out: dict = {"rows": len(y), "candidates": int(len(np.unique(groups))), "events": n_events,
                 "event_rate": round(float(y.mean()), 4) if len(y) else None}
    if not len(y):
        return out
    ref = {"never": np.zeros(len(y)), "constant": np.full(len(y), base_rate)}
    for name, p in {**ref, **preds}.items():
        warn = p >= WARN_AT
        out[name] = {
            "brier": round(brier(pd.Series(p), pd.Series(y)), 5),
            "log_loss": round(log_loss(pd.Series(p), pd.Series(y)), 5),
            "event_recall": round(float(warn[y == 1].mean()), 3) if n_events else None,
            "false_alarms": int((warn & (y == 0)).sum()),
        }
    out["verdict"] = ("inconclusive" if n_events < MIN_EVENTS
                      else "compare paired intervals (PLAN 7 acceptance rule)")
    out["paired_brier_vs_hazard"] = {
        name: bootstrap_diff(preds["hazard"], p, y, groups) for name, p in preds.items() if name != "hazard"
    }
    out["calibration_hazard"] = calibration(preds["hazard"], y)
    return out


def run(registry_dir: Path, out_dir: Path, c: float = 0.5, horizon_days: int = HORIZON_DAYS,
        wandb_mode: str | None = None) -> dict:
    """Fit on development, score in-sample on development and out-of-sample on validation."""
    if VAL_END > SEALED_START:
        raise SealedPeriodError(f"validation must end by {SEALED_START.date()}")
    cands = pd.read_parquet(registry_dir / "candidates.parquet")
    events = pd.read_parquet(registry_dir / "stage_events.parquet")
    known = pd.to_datetime(events["available_at"], utc=True).dt.tz_localize(None)
    if (known >= SEALED_START).any():
        raise SealedPeriodError("the registry holds documents from the sealed period; rebuild it before 2025")
    actions = cands.loc[cands["kind"] == "action", "candidate_id"].tolist()
    panel = build_panel(events, actions, end=VAL_END, horizon_days=horizon_days)

    weekly_train = panel[panel["t"] + pd.Timedelta(days=7) <= DEV_END]
    dev = scored(panel, panel["t"].min(), DEV_END, horizon_days)
    val = scored(panel, DEV_END, VAL_END, horizon_days)

    model = HazardModel(c=c).fit(weekly_train)
    base = Baselines(dev)
    weeks = horizon_days // 7

    def predict(rows: pd.DataFrame) -> dict[str, np.ndarray]:
        b = base.predict(rows)
        return {"hazard": model.p_effective_within(rows, weeks),
                **{k: b[k].to_numpy() for k in ("stage", "stage_duration", "announced")}}

    p_dev, p_val = predict(dev), predict(val)
    metrics = {
        "model": "path_a_v0", "features": "official only", "c": c, "horizon_days": horizon_days,
        "periods": {"development": [str(panel["t"].min().date()), str(DEV_END.date())],
                    "validation": [str(DEV_END.date()), str(VAL_END.date())], "sealed_from": str(SEALED_START.date())},
        "hazard_training": {"weekly_rows": model.n_rows, "outcomes": model.outcome_counts},
        "development_in_sample": score(p_dev, dev["y"].to_numpy(), dev["candidate_id"].to_numpy(), base.overall),
        "validation": score(p_val, val["y"].to_numpy(), val["candidate_id"].to_numpy(), base.overall),
        "coefficients": model.coefficients(),
        "settlement": "provisional (scheduled dates, not HTS-verified)",
        "registry_sha256": registry_snapshot(registry_dir),
        "code_version": code_version(),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    rows = pd.concat([dev.assign(period="development", **{f"p_{k}": v for k, v in p_dev.items()}),
                      val.assign(period="validation", **{f"p_{k}": v for k, v in p_val.items()})])
    rows.drop(columns=["effective_date", "terminated_at"]).to_parquet(out_dir / "predictions.parquet", index=False)
    if wandb_mode:
        log_wandb(metrics, out_dir, wandb_mode)
    return metrics


def log_wandb(metrics: dict, out_dir: Path, mode: str) -> None:
    """One W&B run per training run. ``mode`` is "online" (needs WANDB_API_KEY in the environment) or "offline"."""
    import wandb

    flat = {}
    for period in ("development_in_sample", "validation"):
        for name, m in metrics[period].items():
            if isinstance(m, dict) and "brier" in m:
                for k, v in m.items():
                    if v is not None:
                        flat[f"{period}/{name}/{k}"] = v
    run = wandb.init(project=os.environ.get("WANDB_PROJECT", "trade-risk"), job_type="train-path-a",
                     mode=mode, dir=str(out_dir),
                     config={k: metrics[k] for k in ("model", "features", "c", "horizon_days", "periods",
                                                     "registry_sha256", "code_version", "settlement")})
    run.log(flat)
    art = wandb.Artifact("path-a-v0", type="model-run", metadata={"code_version": metrics["code_version"]})
    art.add_file(str(out_dir / "metrics.json"))
    run.log_artifact(art)
    run.finish()
