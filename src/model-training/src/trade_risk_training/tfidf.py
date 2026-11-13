"""The baseline student: TF-IDF on the rendered text and two logistic regressions (CPU, minutes).

Jev's answers are probabilities, so both regressions learn soft labels: each article appears once per class with
Jev's probability of that class as its sample weight (the category: policy, disruption, none; the trade effect: yes,
no). Minimising that weighted log loss is minimising the cross-entropy to Jev's distribution.
"""

from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from trade_risk_training import config
from trade_risk_training.snapshot import score

PARAMS = {"ngram_max": 2, "min_df": 3, "max_features": 300_000, "C": 4.0, "max_iter": 300}
MIN_WEIGHT = 1e-4


def _expand(P: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rows, classes and weights of the soft-label expansion of P (n x k), dropping weights below MIN_WEIGHT."""
    n, k = P.shape
    rows, y, w = np.repeat(np.arange(n), k), np.tile(np.arange(k), n), P.reshape(-1)
    keep = w > MIN_WEIGHT
    return rows[keep], y[keep], w[keep]


class TfidfStudent:
    kind = "tfidf"

    def __init__(self, **params):
        self.params = {**PARAMS, **params}

    def fit(self, texts: list[str], P: np.ndarray, te: np.ndarray) -> "TfidfStudent":
        p = self.params
        self.vec = TfidfVectorizer(ngram_range=(1, int(p["ngram_max"])), min_df=int(p["min_df"]),
                                   max_features=int(p["max_features"]), sublinear_tf=True, strip_accents="unicode")
        X = self.vec.fit_transform(texts)
        rows, y, w = _expand(P)
        self.cat = LogisticRegression(C=float(p["C"]), max_iter=int(p["max_iter"]))
        self.cat.fit(X[rows], y, sample_weight=w)
        rows, y, w = _expand(np.column_stack([1.0 - te, te]))
        self.te = LogisticRegression(C=float(p["C"]), max_iter=int(p["max_iter"]))
        self.te.fit(X[rows], y, sample_weight=w)
        return self

    def save(self, bundle: Path) -> None:
        joblib.dump(self, Path(bundle) / "model.joblib", compress=3)

    @staticmethod
    def load(bundle: Path) -> "TfidfStudent":
        return joblib.load(Path(bundle) / "model.joblib")

    def predict(self, texts: list[str]) -> dict:
        X = self.vec.transform(texts)
        pc = np.zeros((X.shape[0], len(config.CATEGORIES)))
        pc[:, self.cat.classes_] = self.cat.predict_proba(X)
        te = self.te.predict_proba(X)[:, list(self.te.classes_).index(1)]
        out = {f"p_{c}": pc[:, i] for i, c in enumerate(config.CATEGORIES)}
        return out | {"trade_effect": te, "score": score(out["p_none"], te)}
