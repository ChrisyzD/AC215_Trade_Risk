"""Offline fixtures: no GCP, no W&B, no network. A tiny synthetic snapshot laid out like data-processor's."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from trade_risk_training import config

POLICY = ["US raises tariffs on steel imports from China", "EU proposes export ban on scrap metal",
          "Japan announces anti-dumping duties on Korean steel", "India curbs rice exports again"]
DISRUPTION = ["Port strike halts container shipping in Rotterdam", "Houthi attack disrupts Red Sea tanker traffic",
              "Factory fire shuts chip plant in Taiwan", "Drought cuts Panama Canal transits"]
NONE = ["Local football club wins the cup", "Weather today is sunny again", "Celebrity wedding photos released",
        "City council debates new park"]


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("WANDB_MODE", "disabled")
    monkeypatch.setenv("STUDENT_WANDB_DIR", str(tmp_path / "wandb"))
    monkeypatch.setattr(config, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("STUDENT_WANDB_FROM_SECRET", raising=False)


def _article(rng, kind: str, i: int) -> dict:
    title = rng.choice({"policy": POLICY, "disruption": DISRUPTION, "none": NONE}[kind]) + f" {i}"
    return {"title": title, "source": "news.example.com", "url": f"https://news.example.com/x/{i}",
            "url_words": " ".join(title.lower().split()[:4]), "locations": ["China"] if kind == "policy" else [],
            "organizations": []}


def _teacher(kind: str, rng) -> dict:
    p = {"policy": [0.85, 0.05, 0.10], "disruption": [0.05, 0.85, 0.10], "none": [0.02, 0.03, 0.95]}[kind]
    p = np.clip(np.array(p) + rng.normal(0, 0.02, 3), 0.001, None)
    p = p / p.sum()
    te = 0.9 if kind != "none" else 0.1
    return {"p_policy": p[0], "p_disruption": p[1], "p_none": p[2], "trade_effect": te,
            "score": ((1 - p[2]) + te) / 2, "category": kind, "tokens": 100}


def write_snapshot(d, n_train: int = 240, n_val: int = 120, seed: int = 0) -> dict:
    """A snapshot like `layer2-eval student-snapshot` writes: two training weeks, one validation week with labels
    and a retention sample. A quarter of the articles are relevant."""
    rng = np.random.default_rng(seed)
    kinds = ["policy", "disruption", "none", "none"]
    arts, teach, labels = [], [], []
    plan = [("20260105", "train", n_train // 2), ("20260112", "train", n_train // 2), ("20260119", "val", n_val)]
    for week, split, n in plan:
        for i in range(n):
            kind = kinds[i % 4]
            arts.append({"week": week, "row_id": i, "split": split, "region": "coarse" if i % 3 else "dropped",
                         "english": True, **_article(rng, kind, i)})
            teach.append({"week": week, "row_id": i, **_teacher(kind, rng)})
            if split == "val":
                labels.append({"week": week, "row_id": i, "label_id": f"L{i}", "stratum": "coarse|all",
                               "weight": 2.0, "llm_label": "relevant" if kind != "none" else "none",
                               "llm_category": kind, "llm_borderline_type": "none", "english": True, "l1": True})
    A, T, L = pd.DataFrame(arts), pd.DataFrame(teach), pd.DataFrame(labels)
    V = A[A["split"] == "val"]
    R = V[["week", "row_id", "region"]].copy()
    R["n_h"] = R.groupby("region")["row_id"].transform("size")
    R["N_h"] = R["n_h"]
    d.mkdir(parents=True, exist_ok=True)
    outputs = {}
    for name, df in (("articles", A), ("teacher", T), ("labels", L), ("retention", R)):
        p = d / f"{name}.parquet"
        df.to_parquet(p, index=False)
        outputs[p.name] = {"rows": len(df), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    man = {"snapshot_id": "stest000001", "splits": {w: s for w, s, _ in plan},
           "pass_set": {w: n for w, _, n in plan}, "outputs": outputs}
    (d / "manifest.json").write_text(json.dumps(man))
    return man


@pytest.fixture
def snap_dir(tmp_path):
    d = tmp_path / "snapshot"
    write_snapshot(d)
    return d
