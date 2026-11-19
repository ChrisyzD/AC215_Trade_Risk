"""How well we read a user's words into the matching profile (docs/matching/SPEC.md, Evaluation).

Scores each sentence of tests/eval/profiles_eval.jsonl on role, home, the goods bought and sold (HS-4 right = 1,
only the HS-2 chapter = 0.5), the countries of each matched good (F1; an EU member matches EU), whether a bought good
is an input or for resale, and whether a stated order date or lead time was read.

    uv run python scripts/parse_eval.py [--reader legacy|read] [-v]

Gemini runs when configured (GOOGLE_GENAI_USE_VERTEXAI + GOOGLE_CLOUD_PROJECT, as in docker-compose); otherwise the
rule-based parser does, and the output says which.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path
from statistics import mean

os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", "dulcet-record-511903-t2")
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

from trade_risk_api.v2 import profile  # noqa: E402
from trade_risk_api.v2.data import EU  # noqa: E402
from trade_risk_api.v2.routes import store  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "tests" / "eval" / "profiles_eval.jsonl"
AS_OF = date(2026, 11, 15)


def legacy(text: str) -> dict:
    """The parser before the matching profile, mapped as /v2/explain maps it."""
    p = profile.parse(text, "", AS_OF, store())
    origins = [o["code"] for o in p["origins"]]
    goods = [{"label": x["label"], "hs": x["hs"]} for x in p["products"]]
    if p["role"] == "exporter":
        home, to = (origins[0], [c for c in [p["home"], *origins[1:]] if c != origins[0]]) if origins else (p["home"], [])
        return {"method": p["method"], "role": "exporter", "home": home, "buys": [],
                "sells": [{**g, "to": to} for g in goods], "horizon": p["order"]}
    return {"method": p["method"], "role": p["role"], "home": p["home"], "sells": [], "horizon": p["order"],
            "buys": [{**g, "from": origins, "use": "resale"} for g in goods]}


def read(text: str) -> dict:
    return profile.read(text, "", AS_OF, store())


READERS = {"legacy": legacy, "read": read}


def _same(a: str, b: str) -> bool:
    return a == b or (a in EU and b == "EU") or (b in EU and a == "EU")


def f1(exp: list[str], got: list[str]) -> float:
    if not exp and not got:
        return 1.0
    tp = sum(any(_same(e, g) for g in got) for e in exp)
    p = sum(any(_same(g, e) for e in exp) for g in got) / len(got) if got else 0
    r = tp / len(exp) if exp else 0
    return 2 * p * r / (p + r) if p + r else 0.0


def goods_score(e: dict, g: dict) -> float:
    got = [h for h in g.get("hs", [])]
    if any(h[:4] in e["hs"] or h in e["hs"] for h in got):
        return 1.0
    if any(h[:2] == x[:2] for h in got for x in e["hs"]):
        return 0.5
    return 0.0


def side(exp: list[dict], got: list[dict], where: str) -> dict:
    """Greedy one-to-one match of expected to read goods; scores of the matched pairs."""
    left, pairs = list(got), []
    for e in exp:
        best = max(left, key=lambda g: goods_score(e, g), default=None)
        if best is not None and goods_score(e, best) > 0:
            pairs.append((e, best))
            left.remove(best)
    out = {"goods_r": sum(goods_score(e, g) for e, g in pairs) / len(exp) if exp else (1.0 if not got else None),
           "goods_p": len(pairs) / len(got) if got else (1.0 if not exp else 0.0)}
    if pairs:
        out["countries"] = mean(f1(e[where], g.get(where, [])) for e, g in pairs)
        if where == "from":
            out["use"] = mean(float(e["use"] == g.get("use")) for e, g in pairs)
    return out


def score(exp: dict, got: dict) -> dict:
    s = {"role": float(exp["role"] == got["role"]), "home": float(any(got["home"] == h for h in exp["home"]))}
    for k, v in side(exp["buys"], got["buys"], "from").items():
        s[f"buy_{k}"] = v
    for k, v in side(exp["sells"], got["sells"], "to").items():
        s[f"sell_{k}"] = v
    if exp.get("horizon"):
        s["horizon"] = float(bool(got.get("horizon")))
    return {k: v for k, v in s.items() if v is not None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reader", nargs="+", default=list(READERS))
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    rows = [json.loads(x) for x in DATA.read_text().splitlines() if x.strip()]
    for name in a.reader:
        scores, methods = [], set()
        for r in rows:
            got = READERS[name](r["text"])
            methods.add(got["method"])
            s = score(r, got)
            scores.append(s)
            if a.v:
                print(f"{mean(s.values()):.2f}  {r['text'][:70]}")
                print(f"      role={got['role']} home={got['home']} buys={[(g['label'], g['hs'][:2], g.get('from'), g.get('use')) for g in got['buys']]}"
                      f" sells={[(g['label'], g['hs'][:2], g.get('to')) for g in got['sells']]} horizon={got.get('horizon')}")
                bad = {k: round(v, 2) for k, v in s.items() if v < 1}
                if bad:
                    print(f"      wrong: {bad}")
        keys = sorted({k for s in scores for k in s})
        per = {k: mean(s[k] for s in scores if k in s) for k in keys}
        print(f"\n{name} ({'/'.join(sorted(methods))}): overall {mean(mean(s.values()) for s in scores):.3f}")
        print("  " + "  ".join(f"{k} {v:.2f}" for k, v in per.items()) + "\n")


if __name__ == "__main__":
    main()
