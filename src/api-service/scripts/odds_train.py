"""Fit the storyline odds (trade_risk_api.v2.odds) and score them against the stage base rate.

Rows: one per policy storyline per day, from its first report to the day before the window ends, while its confirmed
stage is below in force. Label: it confirms a higher stage the next day. Out-of-time scoring: the last days of the
training window, and any --test file (another period). Scores the daily hazard and P(within 7 days), each against
the baseline that knows only the stage (Brier skill > 0 means better than the base rate).

    uv run --with scikit-learn python scripts/odds_train.py --train stories_2024.jsonl [--test stories_2026.jsonl]
        [--test-share 0.3] [--out seed/odds.json]

What is served is not the probability but its band against the stage's usual rate (odds.BANDS). `track` records, for
each band, what storylines rated in it went on to do, each rated by a model fitted without that storyline.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from trade_risk_api.baselines import rules_v2 as storylines  # the grouping the odds were fitted on
from trade_risk_api.v2 import odds

H = 7


def load(p: str) -> list[dict]:
    op = gzip.open if p.endswith(".gz") else open
    with op(p, "rt") as fh:
        rows = [json.loads(x) for x in fh if x.strip()]
    rows = [r for r in rows if "meta" not in r]
    for r in rows:   # the tuner's events carry the parts; the API's export the union
        r.setdefault("countries", sorted(set(r.get("implementers") or []) | set(r.get("affected") or [])))
    return rows


def snapshots(rows: list[dict]) -> list[dict]:
    """(storyline, day) rows with the features, the next-day label and, where the window allows, the 7-day label."""
    L = storylines.build(rows)
    end = max(odds._t(r) for r in rows) + timedelta(minutes=15)   # the last batch covers its 15 minutes
    out = []
    for li, evs in enumerate(L.lines):
        reps = sorted((m for i in evs for m in L.events[i].members), key=odds._t)
        if not any(r.get("category") == "policy" and r.get("stage") in odds.LADDER for r in reps):
            continue
        day = odds._t(reps[0]).date()
        while True:
            t = datetime.combine(day, time(23, 59), tzinfo=UTC)
            if t + timedelta(days=1) > end:
                break
            s = odds.state(reps, t)
            if s.stage is not None and s.stage < 3 and s.x:
                y1 = odds.advanced(reps, t, t + timedelta(days=1), s.stage)
                yh = odds.advanced(reps, t, t + timedelta(days=H), s.stage) if t + timedelta(days=H) <= end else None
                out.append({"line": li, "day": day.isoformat(), "stage": s.stage, "x": s.x, "y1": y1, "yh": yh})
            day += timedelta(days=1)
    return out


def brier(p: list[float], y: list[bool]) -> float:
    return sum((a - b) ** 2 for a, b in zip(p, y)) / len(y) if y else float("nan")


def score(model: odds.Model, rows: list[dict], name: str) -> dict:
    h = [model.hazard(odds.State(r["stage"], r["x"])) for r in rows]
    b = [model.base.get(str(r["stage"]), 0.0) for r in rows]
    y = [r["y1"] for r in rows]
    w = [(1 - (1 - a) ** H, 1 - (1 - c) ** H, r["yh"]) for a, c, r in zip(h, b, rows) if r["yh"] is not None]
    out = {"set": name, "rows": len(rows), "storylines": len({r["line"] for r in rows}), "advance_rate": sum(y) / max(len(y), 1),
           "brier_day": brier(h, y), "brier_day_base": brier(b, y),
           f"rows_{H}d": len(w), f"rate_{H}d": sum(z for *_, z in w) / max(len(w), 1),
           f"brier_{H}d": brier([a for a, _, _ in w], [z for *_, z in w]),
           f"brier_{H}d_base": brier([c for _, c, _ in w], [z for *_, z in w])}
    for k in ("day", f"{H}d"):
        base = out[f"brier_{k}_base"]
        out[f"skill_{k}"] = 1 - out[f"brier_{k}"] / base if base and not math.isnan(base) else None
    bins = [[] for _ in range(5)]
    for a, _, z in w:
        bins[min(int(a * 5), 4)].append((a, z))
    out["calibration_7d"] = [{"p": round(sum(a for a, _ in bn) / len(bn), 2), "rate": round(sum(z for _, z in bn) / len(bn), 2),
                              "n": len(bn)} for bn in bins if bn]
    return out


def fit(train: list[dict], C: float) -> odds.Model:
    from sklearn.linear_model import LogisticRegression

    keys = sorted({k for s in train for k in s["x"]})
    X = [[s["x"].get(k, 0.0) for k in keys] for s in train]
    lr = LogisticRegression(C=C, max_iter=3000).fit(X, [s["y1"] for s in train])
    base, typical = {}, {}
    for st in range(3):
        at = [s for s in train if s["stage"] == st]
        base[str(st)] = (sum(s["y1"] for s in at) + 1) / (len(at) + 2)   # Laplace: a stage seldom seen is not 0 or 1
        typical[str(st)] = {k: sum(s["x"].get(k, 0.0) for s in at) / len(at) for k in keys} if at else {}
    return odds.Model(coef=dict(zip(keys, map(float, lr.coef_[0]))), intercept=float(lr.intercept_[0]), base=base,
                      meta={}, typical=typical)


def track(snaps: list[dict], C: float, folds: int = 5) -> dict:
    """What the bands went on to do. Every storyline is rated by a model fitted without it (folds by storyline), on
    each day its week is inside the window; a band's record is how many of those ratings saw the storyline move
    within the week. "all" is every rating: the usual."""
    out = {b: {"n": 0, "moved": 0} for _, b in odds.BANDS} | {"all": {"n": 0, "moved": 0}}
    for f in range(folds):
        m = fit([s for s in snaps if s["line"] % folds != f], C)
        for s in snaps:
            if s["line"] % folds == f and s["yh"] is not None:
                _, _, b = m.rating(odds.State(s["stage"], s["x"]))
                for k in (b, "all"):
                    out[k]["n"] += 1
                    out[k]["moved"] += bool(s["yh"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="+", required=True)
    ap.add_argument("--test", nargs="*", default=[])
    ap.add_argument("--test-share", type=float, default=0.3)
    ap.add_argument("--C", type=float, default=0.5)
    ap.add_argument("--out")
    a = ap.parse_args()

    snaps = snapshots([r for p in a.train for r in load(p)])
    days = sorted({s["day"] for s in snaps})
    if len(days) < 2:
        raise SystemExit("too few days to split: need at least two days of snapshots")
    cut = days[int(len(days) * (1 - a.test_share))]
    train = [s for s in snaps if s["day"] < cut]
    hold = [s for s in snaps if s["day"] >= cut]
    early = fit(train, a.C)                       # scored out of time: fitted on the first days, scored on the last
    report = [score(early, train, "train"), score(early, hold, f"held-out days from {cut}")]
    for p in a.test:
        report.append(score(early, snapshots(load(p)), Path(p).name))
    for r in report:
        print(json.dumps(r))
    tr = track(snaps, a.C)
    for b, v in tr.items():
        print(f"band {b:10s} rated {v['n']:5d}  moved within {H} days {v['moved']:4d}  ({v['moved'] / max(v['n'], 1):.3f})")
    model = fit(snaps, a.C)                       # served: fitted on every day; its bands' record is `track`
    model.track = tr
    print("coefficients:", json.dumps({k: round(v, 2) for k, v in sorted(model.coef.items(), key=lambda kv: -abs(kv[1]))}))
    if a.out:
        model.meta = {"trained_at": datetime.now(UTC).isoformat(), "train": [Path(p).name for p in a.train],
                      "train_days": [days[0], days[-1]], "scored_from": cut, "C": a.C, "rows": len(snaps),
                      "storylines": storylines.METHOD, "report": report,
                      "note": "daily hazard of confirming a higher stage, logistic regression; shown as a band "
                              "against the stage's usual rate, with the band's record from storyline-wise folds"}
        Path(a.out).write_text(json.dumps({"coef": model.coef, "intercept": model.intercept, "base": model.base,
                                           "typical": model.typical, "track": model.track, "meta": model.meta}, indent=1))
        print("wrote", a.out)


if __name__ == "__main__":
    main()
