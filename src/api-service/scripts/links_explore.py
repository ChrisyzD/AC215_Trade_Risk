"""Measure changes to the storyline linker one at a time, on the development sets of tests/eval/links/: tune and dev
by default (the first round's rules were chosen on them), and with --sets also test (read since 2026-12-02) and dev2.
test2 is not read here: it is scored once, with scripts/links_eval.py, when a variant is chosen.

    uv run python scripts/links_explore.py                 # the variants below, one line each
    uv run python scripts/links_explore.py --sweep NAME    # a variant over thresholds
    uv run python scripts/links_explore.py --errors NAME   # the report links a variant gets wrong

A variant is the linker's weights (official.W), switches (official.OPT), THRESHOLD and MARGIN with some of them
changed. For each: precision, recall and F1 over (report, measure) links, the finest reading and the one with the most
cases; the same over (storyline, measure) pairs, the reading scripts/links_eval.py reports; and how often the
storyline's news-only verdict is right. All as of the storyline's last report plus 90 days, capped at the record's
build, each set against the record its labellers saw.
"""

from __future__ import annotations

import argparse
import importlib.util
from datetime import datetime, timedelta
from pathlib import Path

from trade_risk_api.v2 import official

spec = importlib.util.spec_from_file_location("links_eval", Path(__file__).with_name("links_eval.py"))
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)

DEV = ("tune", "dev")
BASE = {"W": dict(official.W), "OPT": dict(official.OPT), "THRESHOLD": official.THRESHOLD, "MARGIN": official.MARGIN}
# the linker as it was scored on 2026-12-02, before the rule that a link rests on evidence in the report
OLD = {"W": {"near": 1.0, "rate": 0.0, "general": 0.0, "other_share": 1.0, "rate_rarity": 0.0, "hs_specific": 0.0,
             "goods_max": 3.0, "summary_share": 0.5},
       "OPT": {"kind": False, "siblings": False, "law": None, "bill": False, "evidence": False, "unique": False,
               "narrow": False, "unit": False, "weak": False, "exempt": False, "plain": False},
       "THRESHOLD": 4.5, "MARGIN": 1.0}
STEP6 = {"weak": False, "exempt": False, "plain": False}      # off: the linker as the first round left it


def plus(base: dict, W: dict | None = None, OPT: dict | None = None, **kw) -> dict:
    return {**base, **kw, "W": {**base.get("W", {}), **(W or {})}, "OPT": {**base.get("OPT", {}), **(OPT or {})}}


# one change at a time, each on top of the one before; then alternatives to the last
A = plus(OLD, W={"near": 0.0})
B = plus(A, OPT={"evidence": True})
C = plus(B, OPT={"kind": True})
D = plus(C, OPT={"siblings": True})
F = plus(D, OPT={"law": "loose"})
G = plus(F, OPT={"bill": True})
H = plus(G, W={"rate": 1.5})
I = plus(H, W={"general": 1.0})
J = plus(I, OPT={"unique": True})
K = plus(J, W={"rate": 2.5, "rate_rarity": 1.0})
L = plus(K, W={"hs_specific": 1.0})
M = plus(L, W={"goods_max": 4.0})
N = plus(M, OPT={"narrow": True})
P = plus(N, OPT={"unit": True})
Q = plus(P, W={"other_share": 0.5, "rate": 2.0})
VARIANTS: dict[str, dict] = {
    "old": OLD,
    "A no timing": A,
    "B + evidence in the report": B,
    "C + AD or CVD by its word": C,
    "D + siblings by own name": D,
    "F + law by name (loose)": F,
    "F' law by name (strict)": plus(D, OPT={"law": "strict"}),
    "G + bills only by name": G,
    "H + rate 1.5": H,
    "I + general report and measure": I,
    "J + a lone rate or date must be unique": J,
    "K + rate by rarity, 2.5": K,
    "L + heading by specificity": L,
    "M + goods up to 4": M,
    "N + rules and cases need more": N,
    "P + a unique word counts in full": P,
    "P, no siblings": plus(P, OPT={"siblings": False}),
    "P, margin 0.5": plus(P, MARGIN=0.5),
    "P, margin 2": plus(P, MARGIN=2.0),
    "P, summary words full": plus(P, W={"summary_share": 1.0}),
    "P, no summary words": plus(P, W={"summary_share": 0.0}),
    "P, other titles count half": plus(P, W={"other_share": 0.5}),
    "P, rate 2.0": plus(P, W={"rate": 2.0}),
    "P, goods up to 3": plus(P, W={"goods_max": 3.0}),
    "P, no rate": plus(P, W={"rate": 0.0}),
    "P, with timing": plus(P, W={"near": 1.0}),
    "Q = P, other titles half, rate 2": Q,
    "Q, law by name (strict)": plus(Q, OPT={"law": "strict"}),
    "Q, no bill rule": plus(Q, OPT={"bill": False}),
    "Q, no evidence rule": plus(Q, OPT={"evidence": False}),
    "Q, no AD/CVD rule": plus(Q, OPT={"kind": False}),
    "Q, no unique rule": plus(Q, OPT={"unique": False}),
    "Q, no narrow rule": plus(Q, OPT={"narrow": False}),
    "Q, no siblings": plus(Q, OPT={"siblings": False}),
    "Q, no general bonus": plus(Q, W={"general": 0.0}),
    "Q, no heading specificity": plus(Q, W={"hs_specific": 0.0}),
    # step 6 of PLAN_V2.md, on top of Q (the first round's linker)
    "R unnamed: a heading or a word only": plus(Q, OPT={"weak": "strict"}),
    "R' or its day, or a rate of its own": plus(Q, OPT={"weak": "any"}),
    "R', or a goods' word of its own": plus(Q, OPT={"weak": "word"}),
    "R'' only reports on an agreement": plus(Q, OPT={"weak": True}),
    "S = R'' + goods listed as left out": plus(Q, OPT={"weak": True, "exempt": True}),
    "T = S + words that single out nothing": plus(Q, OPT={"weak": True, "exempt": True, "plain": True}),
    "T, without the unnamed rule": plus(Q, OPT={"exempt": True, "plain": True}),
    "current": {},
}


def apply(v: dict) -> None:
    official.W.clear()
    official.W.update({**BASE["W"], **v.get("W", {})})
    official.OPT.clear()
    official.OPT.update({**BASE["OPT"], **v.get("OPT", {})})
    official.THRESHOLD = v.get("THRESHOLD", BASE["THRESHOLD"])
    official.MARGIN = v.get("MARGIN", BASE["MARGIN"])
    official.words_of.cache_clear()              # the words read depend on the switches
    for data in E._RECORDS.values():
        data.pop("_links", None)                 # and so do the measures' words and the links kept on the record


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def measure(v: dict, rows: list[dict], labels: dict, errors: bool = False) -> dict:
    """One variant's counts over the given storylines."""
    apply(v)
    rep = [0, 0, 0]
    line = [0, 0, 0]
    right = n = 0
    wrong = []
    for s in rows:
        a = labels[s["storyline"]]
        data = E.record(set_=s["set"])
        as_of = min(max(E._t(r) for r in s["reports"]) + timedelta(days=90), datetime.fromisoformat(data["as_of"]))
        got_line: set[str] = set()
        want_line = {m for m in E.gold(a) if E.visible(data, m, as_of)}
        for r in s["reports"]:
            want = {m for m in a["reports"].get(r["id"]) or [] if E.visible(data, m, as_of)}
            hits = official.link_report(r, data, as_of)
            got = {h.view.id for h in hits}
            got_line |= got
            rep[0] += len(got & want)
            rep[1] += len(got - want)
            rep[2] += len(want - got)
            if errors:
                why = {h.view.id: f"{h.score:.1f} {'; '.join(h.reasons)}" for h in hits}
                wrong += [(s["storyline"], r, "extra", m, why[m]) for m in sorted(got - want)]
                wrong += [(s["storyline"], r, "missed", m, "") for m in sorted(want - got)]
        line[0] += len(got_line & want_line)
        line[1] += len(got_line - want_line)
        line[2] += len(want_line - got_line)
        right += bool(got_line) == bool(want_line)
        n += 1
    apply({})
    return {"report": prf(*rep), "report_counts": rep, "storyline": prf(*line), "storyline_counts": line,
            "verdict": right / n if n else 0.0, "n": n, "errors": wrong}


def show(name: str, m: dict) -> str:
    rp, rr, rf = m["report"]
    sp, sr, sf = m["storyline"]
    tp, fp, fn = m["report_counts"]
    return (f"{name:34} reports P {rp:.2f} R {rr:.2f} F1 {rf:.2f} ({tp:3}+ {fp:3}x {fn:3}-) | "
            f"storylines P {sp:.2f} R {sr:.2f} F1 {sf:.2f} | verdict {m['verdict']:.0%}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sets", default=",".join(DEV))
    ap.add_argument("--sweep", metavar="NAME")
    ap.add_argument("--errors", metavar="NAME")
    ap.add_argument("--only", metavar="NAME", action="append")
    a = ap.parse_args()
    sets = a.sets.split(",")
    if "test2" in sets:
        raise SystemExit("test2 is not for exploring: score it once with links_eval.py")
    labels = {x["storyline"]: x for x in E.read(E.EVAL / "labels.jsonl")}
    rows = [s for s in E.read(E.EVAL / "storylines.jsonl") if s["set"] in sets and s["storyline"] in labels]
    if a.sweep:
        for i in range(13):
            th = 3.0 + 0.5 * i
            print(show(f"{a.sweep} @ {th}", measure({**VARIANTS[a.sweep], "THRESHOLD": th}, rows, labels)))
        return
    if a.errors:
        m = measure(VARIANTS[a.errors], rows, labels, errors=True)
        print(show(a.errors, m))
        sets_of = {s["storyline"]: s["set"] for s in rows}
        for sid, r, kind, mid, why in m["errors"]:
            title = (E.record(set_=sets_of[sid])["by_id"].get(mid) or {}).get("title", "?")
            print(f"{kind:6} {sid} | {r['title'][:70]} | {mid[:48]} {title[:50]} | {why[:110]}")
        return
    print(f"{len(rows)} storylines of {'+'.join(sets)}")
    for name, v in VARIANTS.items():
        if not a.only or name in a.only:
            print(show(name, measure(v, rows, labels)))


if __name__ == "__main__":
    main()
