"""Stage B: the team's layer 1, 2 and 3 code, unchanged, on stage A's rows.

Run with the data-processor environment from milestone3 (layer 3 lives there), from src/forecaster:
    uv run --project <milestone3>/src/data-processor python scripts/e2e/b_layers.py

Layer 1: one copy per dedupe key per week, then mine_vocab_x. Layer 2: Jev (v2_mean) and the 0.605 threshold.
Layer 3: page fetch + Gemini, capped at MAX_GEMINI calls (every case article layer 2 keeps first, then distractors).
"""
import json
import os
import sys
from pathlib import Path

import pandas as pd

os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
from trade_risk_processor import config, fulltext, gemini, layer1, layer2, layer3  # noqa: E402
from trade_risk_processor.jev_lab import client  # noqa: E402

MAX_GEMINI = int(os.environ.get("E2E_MAX_GEMINI", "30"))
D = Path("data/e2e")


def stage1(raw: pd.DataFrame) -> pd.DataFrame:
    k = layer1.keys(raw["title"].fillna(""))
    f = raw.loc[k.index].copy()
    f["title"], f["dkey"] = k["title"], k["dkey"]
    f["week"] = f["crawl_time"].dt.tz_convert(None).dt.to_period("W-SUN").astype(str)
    f = f.sort_values("crawl_time", kind="stable").drop_duplicates(["week", "dkey"]).reset_index(drop=True)
    f["l1_keep"] = layer1.keep(f[list(layer1.COLUMNS)]).to_numpy()
    return f


def stage2(f: pd.DataFrame) -> pd.DataFrame:
    sts = layer2.states(f)
    cache = D / "jev_cache.jsonl"
    ident = layer2.cache_identity()
    r = client.ask(sts, layer2.SET.QUESTIONS, cache, config.JEV_CONCURRENCY, None, ident)
    recs = {}
    for line in cache.read_text().splitlines():
        rec = json.loads(line)
        if client.compatible(rec, ident):
            recs[rec["key"]] = rec
    S = layer2.table(f, recs, config.THRESHOLD, allow_unscored=False)
    print(f"  Jev: {r['new_calls']} new calls, {r['errors']} errors, {r['tokens']} tokens")
    return f.join(S[["score", "kept", "p_policy", "p_disruption", "p_none", "trade_effect"]].set_axis(f.index))


def stage3(f: pd.DataFrame) -> pd.DataFrame:
    urls = list(dict.fromkeys(f["DocumentIdentifier"]))
    log = D / "fetch.jsonl"
    logged = fulltext.read([log]) if log.exists() else {}
    todo = [u for u in urls if u not in logged]
    new = fulltext.fetch_all(todo) if todo else []
    fulltext.append(log, new)
    for a in new:
        logged.setdefault(a["url"], []).append(a)
    sel = {g: fulltext.report(logged.get(u, [])) for g, u in zip(f["GKGRECORDID"], f["DocumentIdentifier"])}
    sts = layer3.states(f[list(layer3.COLUMNS)], sel)
    keys = [layer3.key(s) for s in sts]
    ident = layer3.cache_identity()
    cache = D / "gemini_cache.jsonl"
    have = gemini.read([cache], set(keys), ident)[0] if cache.exists() else {}
    todo = [s for s, k in zip(sts, keys) if k not in have]
    if todo:
        r = gemini.ask(todo, cache, ident, config.LLM_CONCURRENCY)
        print(f"  Gemini ({ident['model']}): {r['new_calls']} new calls, {r['errors']} errors, usage {r['usage']}")
        if r["fatal"]:
            sys.exit(f"Gemini refused: {r['fatal']}")
        have = gemini.read([cache], set(keys), ident)[0]
    J = layer3.table(f[list(layer3.COLUMNS)], sel, keys, have)
    return J


def main() -> None:
    raw = pd.read_parquet(D / "a_gkg.parquet")
    print(f"stage A: {len(raw)} GKG rows ({int(raw['is_case'].sum())} mention pressure washers)")
    f = stage1(raw)
    print(f"layer 1: {len(f)} first copies per week; kept {int(f['l1_keep'].sum())}")
    f2 = stage2(f[f["l1_keep"]].reset_index(drop=True))
    print(f"layer 2: kept {int(f2['kept'].sum())} of {len(f2)} (score >= {config.THRESHOLD})")
    k = f2[f2["kept"]]
    pick = pd.concat([k[k["is_case"]], k[~k["is_case"]].sample(frac=1, random_state=0)]).head(MAX_GEMINI)
    print(f"layer 3: sending {len(pick)} articles ({int(pick['is_case'].sum())} case, "
          f"{int((~pick['is_case']).sum())} distractors); the other {len(k) - len(pick)} kept articles are not sent")
    J = stage3(pick.reset_index(drop=True))
    out = pick.reset_index(drop=True)[["GKGRECORDID", "is_case", "score"]].merge(J, on="GKGRECORDID")
    f.to_parquet(D / "b_layer1.parquet", index=False)
    f2.to_parquet(D / "b_layer2.parquet", index=False)
    out.to_parquet(D / "b_layer3.parquet", index=False)
    print(out["label"].value_counts(dropna=False).to_dict(), out["text_source"].value_counts().to_dict())


if __name__ == "__main__":
    main()
