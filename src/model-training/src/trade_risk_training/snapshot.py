"""The snapshot the student learns from (data-processor: `layer2-eval student-snapshot`), read from GCS or a folder.

Every file is checked against the snapshot's manifest (sha256) before it is used, so a run is tied to exactly the data
its manifest names.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_training import config, storage

TABLES = ("articles", "teacher", "labels", "retention")


@dataclass
class Snapshot:
    manifest: dict
    articles: pd.DataFrame
    teacher: pd.DataFrame
    labels: pd.DataFrame | None
    retention: pd.DataFrame | None

    @property
    def id(self) -> str:
        return self.manifest["snapshot_id"]

    def split(self, name: str) -> pd.DataFrame:
        """Articles of one split joined to the teacher where it has an answer (teacher columns NaN elsewhere)."""
        A = self.articles[self.articles["split"] == name]
        return A.merge(self.teacher, on=["week", "row_id"], how="left", validate="one_to_one")

    def weeks(self, split: str) -> list[str]:
        return sorted(w for w, s in self.manifest["splits"].items() if s == split)


def load(uri: str | None = None, cache_dir: str | None = None) -> Snapshot:
    """The snapshot at uri (default: config.SNAPSHOT in the bucket). GCS files are cached locally by their sha256."""
    uri = uri or config.snapshot_uri()
    man = storage.read_json(storage.join(uri, "manifest.json"))
    cache = Path(cache_dir or config.CACHE_DIR) / "snapshots" / man["snapshot_id"]
    tables = {}
    for name in TABLES:
        out = man["outputs"].get(f"{name}.parquet")
        if out is None:
            tables[name] = None
            continue
        if storage.is_gcs(uri):
            local = cache / f"{name}.parquet"
            if not (local.exists() and storage.sha256(local) == out["sha256"]):
                storage.fetch(storage.join(uri, f"{name}.parquet"), local)
        else:
            local = Path(uri) / f"{name}.parquet"
        if storage.sha256(local) != out["sha256"]:
            raise SystemExit(f"{name}.parquet does not match the snapshot manifest's sha256")
        df = pd.read_parquet(local)
        if len(df) != out["rows"]:
            raise SystemExit(f"{name}.parquet has {len(df)} rows, the manifest says {out['rows']}")
        tables[name] = df
    for df in tables.values():
        if df is not None and "week" in df:
            df["week"] = df["week"].astype(str)
    A = tables["articles"]
    for c in ("locations", "organizations"):
        A[c] = [list(x) if x is not None else [] for x in A[c]]
    return Snapshot(man, A, tables["teacher"], tables["labels"], tables["retention"])


def targets(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Soft targets: the category distribution (rows sum to 1) and P(trade effect)."""
    P = df[[f"p_{c}" for c in config.CATEGORIES]].to_numpy(float)
    P = P / P.sum(axis=1, keepdims=True)
    return P, df["trade_effect"].to_numpy(float)


def score(p_none: np.ndarray, trade_effect: np.ndarray) -> np.ndarray:
    """v2_mean's score from the two parts: mean of 1 - P(none) and P(trade effect)."""
    return ((1.0 - np.asarray(p_none, float)) + np.asarray(trade_effect, float)) / 2.0
