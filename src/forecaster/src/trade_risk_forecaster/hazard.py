"""Path (a): a discrete-time hazard model with competing outcomes (PLAN 3.6).

Each row of a weekly panel (``baselines.build_panel``) asks: given that the candidate had neither taken effect
nor been terminated by Monday ``t``, what happens in the week ``(t, t + 7 days]``? Three outcomes, so withdrawal
is a competing outcome, not censoring:

    0 nothing    1 took effect    2 terminated

A multinomial logistic regression learns the weekly hazards ``h1(x)`` (effective) and ``h2(x)`` (terminated)
from features known at ``t``. The probability of taking effect by a date ``d`` is the cumulative incidence:
step week by week from ``t`` to ``d``, ageing the time features, and sum ``S_k * h1_k``, where
``S_k = prod_{j<k} (1 - h1_j - h2_j)`` is the chance nothing happened before week ``k``. A fixed 8-week horizon
is just ``d = t + 56 days``, which is what makes it comparable with the baselines.

Features come in named groups, so experiments can switch them on and off (``experiments.py``):

- ``stage``: stage at t, one-hot over the stages seen in training
- ``time``: log weeks in stage, log weeks since the first document
- ``time_by_stage``: log weeks in stage, one copy per stage (a duration curve per stage)
- ``dur_bins``: weeks in stage cut into bins, one set per stage (a piecewise-constant baseline hazard per stage,
  the standard discrete-time form; it can draw the step a statutory deadline makes, which a log term cannot)
- ``docs``: log documents known
- ``announced``: where the earliest announced effective date known at t falls relative to the week asked about
- ``instrument``: instrument one-hot (when the panel mixes instruments)
- ``pool``: every other feature again, one copy per instrument. With L2, the shared copy learns what instruments
  have in common and the per-instrument copies shrink towards zero unless the data insist: partial pooling.
- ``extra``: panel columns named ``f_*`` (flags known at t) and ``fw_*`` (weeks since something, aged forward)
- ``deadline``: for each ``fw_*`` column, which window of weeks it falls in (0-3, 4-6, 7-9, 10-15, 16+). Statutory
  timelines (e.g. the ITC's final vote about 45 days after Commerce's final) make the hazard rise and fall again,
  a shape a log term cannot draw

Leakage: ``effective_date`` and ``terminated_at`` in the panel are outcomes. They build the labels and never
enter the features.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

WEEK = pd.Timedelta(days=7)
NOTHING, EFFECTIVE, TERMINATED = 0, 1, 2
DEFAULT_GROUPS = ("stage", "time", "docs", "announced")
OUTCOME_COLUMNS = ("effective_date", "terminated_at", "y")
DEADLINE_WINDOWS = ((0, 4), (4, 7), (7, 10), (10, 16), (16, 10_000))
DURATION_BINS = ((0, 3), (3, 6), (6, 9), (9, 13), (13, 20), (20, 30), (30, 45), (45, 10_000))


def weekly_outcome(panel: pd.DataFrame) -> pd.Series:
    """What happened in ``(t, t + 7 days]`` for each row: NOTHING, EFFECTIVE or TERMINATED."""
    t, nxt = panel["t"], panel["t"] + WEEK
    eff = panel["effective_date"].notna() & (panel["effective_date"] > t) & (panel["effective_date"] <= nxt)
    ter = panel["terminated_at"].notna() & (panel["terminated_at"] > t) & (panel["terminated_at"] <= nxt)
    out = pd.Series(NOTHING, index=panel.index)
    out[ter] = TERMINATED
    out[eff] = EFFECTIVE  # both in one week: the measure took effect before it was ended
    return out


def features(panel: pd.DataFrame, weeks_ahead: int = 0, groups=DEFAULT_GROUPS,
             stages: list[str] | None = None, instruments: list[str] | None = None) -> pd.DataFrame:
    """Feature rows as they would be ``weeks_ahead`` weeks after each row's ``t``, the stage held fixed.

    ``weeks_ahead = 0`` is the row itself. Larger values age the time features, which is how the cumulative
    incidence looks forward without knowing the future.
    """
    stages = stages if stages is not None else sorted(panel["stage"].unique())
    inst = panel["instrument"] if "instrument" in panel else pd.Series("all", index=panel.index)
    instruments = instruments if instruments is not None else sorted(inst.unique())
    x = pd.DataFrame(index=panel.index)
    lw = np.log1p(panel["weeks_in_stage"] + weeks_ahead)
    if "stage" in groups:
        for s in stages:
            x[f"stage_{s}"] = (panel["stage"] == s).astype(float)
    if "time" in groups:
        x["log_weeks_in_stage"] = lw
        x["log_weeks_since_first_doc"] = np.log1p(panel["weeks_since_first_doc"] + weeks_ahead)
    if "time_by_stage" in groups:
        for s in stages:
            x[f"log_weeks_in_{s}"] = lw * (panel["stage"] == s)
    if "dur_bins" in groups:
        w = panel["weeks_in_stage"] + weeks_ahead
        for s in stages:
            on = panel["stage"] == s
            for lo, hi in DURATION_BINS:
                x[f"dur_{s}_w{lo}_{hi}"] = (on & (w >= lo) & (w < hi)).astype(float)
    if "docs" in groups:
        x["log_docs_known"] = np.log1p(panel["n_docs_known"])
    if "announced" in groups:
        ann = panel["announced_date"]
        has = ann.notna()
        days = (ann - (panel["t"] + weeks_ahead * WEEK)).dt.days
        x["ann_this_week"] = (has & (days > 0) & (days <= 7)).astype(float)
        x["ann_within_4w"] = (has & (days > 7) & (days <= 28)).astype(float)
        x["ann_within_8w"] = (has & (days > 28) & (days <= 56)).astype(float)
        x["ann_later"] = (has & (days > 56)).astype(float)
        x["ann_passed"] = (has & (days <= 0)).astype(float)
    if "extra" in groups:
        for c in panel.columns:
            if c.startswith("f_"):
                x[c] = panel[c].astype(float)
            elif c.startswith("fw_"):
                x["log_" + c] = np.where(panel[c].notna(), np.log1p(panel[c] + weeks_ahead), 0.0)
                x["has_" + c] = panel[c].notna().astype(float)
    if "deadline" in groups:
        for c in panel.columns:
            if c.startswith("fw_"):
                w = panel[c] + weeks_ahead
                for lo, hi in DEADLINE_WINDOWS:
                    x[f"{c}_w{lo}_{hi}"] = ((w >= lo) & (w < hi)).astype(float)
    if "pool" in groups and len(instruments) > 1:
        base = x.to_numpy()
        copies = [pd.DataFrame(base * (inst == i).to_numpy()[:, None], index=x.index,
                               columns=[f"{c}@{i}" for c in x.columns]) for i in instruments]
        x = pd.concat([x, *copies], axis=1)
    if "instrument" in groups and len(instruments) > 1:
        for i in instruments:
            x[f"instrument_{i}"] = (inst == i).astype(float)
    if x.shape[1] == 0:
        x["bias_only"] = 0.0
    return x


class HazardModel:
    """Multinomial logistic regression on weekly rows. ``c`` is the inverse L2 strength (small data: keep it low)."""

    def __init__(self, c: float = 0.5, groups=DEFAULT_GROUPS, class_weight=None):
        self.c = c
        self.groups = tuple(groups)
        self.scaler = StandardScaler()
        self.clf = LogisticRegression(C=c, max_iter=5000, class_weight=class_weight)

    def _x(self, panel: pd.DataFrame, weeks_ahead: int = 0) -> np.ndarray:
        x = features(panel, weeks_ahead, self.groups, self.stages, self.instruments)
        return self.scaler.transform(x[self.columns])

    def fit(self, weekly: pd.DataFrame) -> HazardModel:
        self.stages = sorted(weekly["stage"].unique())
        inst = weekly["instrument"] if "instrument" in weekly else pd.Series("all", index=weekly.index)
        self.instruments = sorted(inst.unique())
        y = weekly_outcome(weekly)
        x = features(weekly, 0, self.groups, self.stages, self.instruments)
        assert not set(OUTCOME_COLUMNS) & set(x.columns), "outcome columns must never be features"
        self.columns = list(x.columns)
        self.clf.fit(self.scaler.fit_transform(x), y)
        self.n_rows = len(weekly)
        self.outcome_counts = {int(k): int(v) for k, v in y.value_counts().sort_index().items()}
        return self

    def hazards(self, panel: pd.DataFrame, weeks_ahead: int = 0) -> tuple[np.ndarray, np.ndarray]:
        """Weekly hazards (effective, terminated); an outcome never seen in training gets hazard 0."""
        proba = self.clf.predict_proba(self._x(panel, weeks_ahead))
        cols = {int(c): i for i, c in enumerate(self.clf.classes_)}
        zero = np.zeros(len(panel))
        h1 = proba[:, cols[EFFECTIVE]] if EFFECTIVE in cols else zero
        h2 = proba[:, cols[TERMINATED]] if TERMINATED in cols else zero
        return h1, h2

    def p_effective_within(self, panel: pd.DataFrame, weeks: int) -> np.ndarray:
        """Cumulative incidence of taking effect within ``weeks`` weeks of each row's ``t``."""
        surv = np.ones(len(panel))
        cif = np.zeros(len(panel))
        for k in range(weeks):
            h1, h2 = self.hazards(panel, k)
            cif += surv * h1
            surv *= np.clip(1.0 - h1 - h2, 0.0, 1.0)
        return cif

    def p_effective_by(self, panel: pd.DataFrame, by: pd.Timestamp) -> np.ndarray:
        """P(effective by date ``by``) for each row, e.g. the user's PO date. Rows already past ``by`` get 0.

        Whole weeks are chained as in ``p_effective_within``; a final part week of ``d`` days adds ``d / 7`` of that
        week's increment (the hazard taken as spread evenly over the week), instead of rounding up to a whole week.
        """
        days = np.maximum((by - panel["t"]).dt.days.to_numpy(), 0)
        full, part = days // 7, (days % 7) / 7.0
        out = np.zeros(len(panel))
        for f in sorted(set(full.tolist())):
            m = full == f
            rows = panel[m]
            base = self.p_effective_within(rows, int(f)) if f else np.zeros(int(m.sum()))
            if (part[m] > 0).any():
                nxt = self.p_effective_within(rows, int(f) + 1)
                base = base + part[m] * (nxt - base)
            out[m] = base
        return out

    def coefficients(self) -> dict[str, dict[str, float]]:
        names = {NOTHING: "nothing", EFFECTIVE: "effective", TERMINATED: "terminated"}
        coef = self.clf.coef_
        classes = list(self.clf.classes_)
        if coef.shape[0] == 1:  # two classes: sklearn keeps one row, for classes_[1]
            classes = classes[1:]
        return {names[int(c)]: dict(zip(self.columns, np.round(row, 4).tolist(), strict=True))
                for c, row in zip(classes, coef, strict=True)}
