"""The policy-only event-extraction input for one day (policy-input-v1), from the selected layer-3 run:

    python -m trade_risk_processor.policy_input 20261012

Layer 1-3 outputs are only read. Writes <DATA_DIR>/events/policy_input/<day>/runs/<run_id>/ (input.parquet,
excluded.parquet, manifest.json) and selects it in CURRENT.json (runs.publish: outputs checked against their rows and
SHA-256); keeps the selected run when the layer-3 run and the rules are the same. event_data.l3input reads it.

policy-input-v1
- common: judge_status == ok, text_source == full_text, text_ok == True
- A core:      label relevant,   category policy       (default input)
- B adjacent:  label borderline, category policy       (included, flagged; borderline_type kept)
- C rescue audit (pilot only): label relevant, category disruption; a fixed sample of RESCUE_N (pandas sample, seed
  SEED, over the pool sorted by GKGRECORDID) to measure how many policy mentions the extraction finds in them; the rest
  are excluded as disruption_not_sampled
- excluded, with one reason code each (first that applies): judge_<status>, label_none, gkg_card_only, text_not_ok,
  borderline_disruption, borderline_<category>, disruption_not_sampled, other
Layer 3's policy fields are article-level context (l3_* columns), never mention labels. The text is the URL's selected
fetch attempt from layer 3's fetch log (up to STORE_MAX_CHARS), checked against the text layer 3 judged: the SHA-256
of its first TEXT_CAP characters must equal texts.parquet's text_sha256.
"""

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

from trade_risk_processor import config, fulltext, layer1, runs

VERSION = "policy-input-v1"
SEED = 215
RESCUE_N = 15
SOURCE_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()   # the rules this module applies
L3_CONTEXT = ["summary", "measure_name", "instrument", "direction", "stage", "evidence", "products", "hs_codes",
              "effective_date", "implementers", "affected", "more_measures", "sectors", "borderline_type", "note"]


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def reason(r) -> str:
    if r.judge_status != "ok":
        return f"judge_{r.judge_status}"
    if r.label == "none":
        return "label_none"
    if r.text_source != "full_text":
        return "gkg_card_only"
    if pd.isna(r.text_ok) or not bool(r.text_ok):   # numpy/pandas booleans: `is not True` is always true for them
        return "text_not_ok"
    if r.label == "borderline":
        return "borderline_disruption" if r.category == "disruption" else f"borderline_{r.category}"
    if r.label == "relevant" and r.category == "disruption":
        return "disruption_not_sampled"
    return "other"


def main(day: str, out_dir: Path | None = None) -> dict:
    cur = runs.current(config.OUT3_DIR / day)
    if cur is None:
        raise SystemExit(f"layer 3 has no selected run for {day}")
    d3, m3 = cur
    runs.check(d3, m3)
    J = pd.read_parquet(d3 / "judgments.parquet")
    T = pd.read_parquet(d3 / "texts.parquet")
    l1 = config.DATA_DIR / m3["layer1"]["path"]
    A1 = pd.read_parquet(l1 / "articles.parquet", columns=["GKGRECORDID", "title", "SourceCommonName",
                                                            "DocumentIdentifier"])
    l2 = config.DATA_DIR / m3["layer2"]["path"]
    S = pd.read_parquet(l2 / "scores.parquet")
    s_cols = [c for c in ("GKGRECORDID", "score", "p_policy", "p_disruption", "p_none", "category") if c in S]
    S = S[s_cols].rename(columns={c: f"l2_{c}" for c in s_cols if c != "GKGRECORDID"})
    D = (J.merge(T[["GKGRECORDID", "url", "final_url", "text_sha256"]].rename(columns={"text_sha256": "sent_sha256"}),
                 on="GKGRECORDID", how="left")
          .merge(A1, on="GKGRECORDID", how="left").merge(S, on="GKGRECORDID", how="left"))
    if len(D) != len(J):
        raise SystemExit("join changed the row count")

    ok = D["judge_status"].eq("ok") & D["text_source"].eq("full_text") & D["text_ok"].eq(True)
    tier = pd.Series(pd.NA, index=D.index, dtype="string")
    tier[ok & D["label"].eq("relevant") & D["category"].eq("policy")] = "A_core"
    tier[ok & D["label"].eq("borderline") & D["category"].eq("policy")] = "B_adjacent"
    pool = D[ok & D["label"].eq("relevant") & D["category"].eq("disruption")].sort_values("GKGRECORDID")
    rescue = pool.sample(n=min(RESCUE_N, len(pool)), random_state=SEED).index
    tier[rescue] = "C_rescue_audit"
    D["tier"] = tier

    # Full text: the selected fetch attempt of each included article's URL, checked against what layer 3 judged
    logged = fulltext.read(sorted((config.OUT3_DIR / "text" / layer1.week_start(day)).glob("*.jsonl")))
    inc = D[D["tier"].notna()].copy()
    texts, chars, tsha, match = [], [], [], []
    for r in inc.itertuples():
        a = fulltext.select(logged.get(r.url, []))
        t = (a or {}).get("text") or ""
        texts.append(t)
        chars.append(len(t))
        tsha.append(sha(t) if t else None)
        match.append(bool(t) and sha(t[:config.TEXT_CAP]) == r.sent_sha256)
    inc["text"], inc["text_chars_full"], inc["text_sha256_full"], inc["text_matches_judged"] = texts, chars, tsha, match
    if not all(match):
        bad = inc.loc[[not m for m in match], "GKGRECORDID"].tolist()
        raise SystemExit(f"{len(bad)} included articles' fetch-log text does not match the text layer 3 judged: {bad[:5]}")

    out = inc[["GKGRECORDID", "tier", "title", "SourceCommonName", "url", "final_url", "crawl_time", "pub_date",
               "available_at", "label", "category"] + L3_CONTEXT
              + [f"l2_{c}" for c in s_cols if c != "GKGRECORDID"]
              + ["text_chars", "text_chars_full", "text_sha256_full", "sent_sha256", "text_matches_judged", "text"]]
    out = out.rename(columns={"label": "l3_label", "category": "l3_category", "text_chars": "text_chars_judged",
                              **{c: f"l3_{c}" for c in L3_CONTEXT}})
    order = {"A_core": 0, "B_adjacent": 1, "C_rescue_audit": 2}
    out = out.sort_values(["tier", "GKGRECORDID"], key=lambda s: s.map(order) if s.name == "tier" else s)
    out = out.reset_index(drop=True)

    exc = D[D["tier"].isna()].copy()
    exc["reason"] = [reason(r) for r in exc.itertuples()]
    exc = exc[["GKGRECORDID", "reason", "judge_status", "label", "category", "borderline_type", "text_source",
               "fetch_status", "text_ok", "title", "url"]].sort_values(["reason", "GKGRECORDID"]).reset_index(drop=True)

    day_dir = Path(out_dir or config.DATA_DIR / "events" / "policy_input") / day
    l3 = {"day": day, "run_id": m3["run_id"], "path": str(d3.relative_to(config.DATA_DIR)),
          "manifest_sha256": runs.sha256(d3 / runs.MANIFEST), "prompt": m3["prompt"]}
    fp = runs.fingerprint({"layer3": l3, "version": VERSION, "seed": SEED, "rescue_n": RESCUE_N,
                           "source_sha256": SOURCE_SHA})
    cur = runs.current(day_dir)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        return cur[1] | {"kept": True}
    run_id = runs.new_run_id()
    tmp = runs.begin(day_dir, run_id)
    try:
        out.to_parquet(tmp / "input.parquet", index=False)
        exc.to_parquet(tmp / "excluded.parquet", index=False)
        policy_lost = D["label"].eq("relevant") & D["category"].eq("policy") & D["tier"].isna()
        manifest = {
            "day": day, "run_id": run_id, "version": VERSION,
            "created_at": runs.now(), "code_version": config.CODE_VERSION,
            "builder": {"module": __name__, "source_sha256": SOURCE_SHA, "pandas": pd.__version__},
            "layer3": l3, "input_fingerprint": fp,
            "layer2": {"run_id": m3["layer2"]["run_id"]}, "layer1": {"run_id": m3["layer1"]["run_id"]},
            "rules": {"common": "judge_status == ok & text_source == full_text & text_ok", "A_core": "relevant & policy",
                      "B_adjacent": "borderline & policy", "C_rescue_audit": f"relevant & disruption, sample "
                      f"{RESCUE_N} seed {SEED} (pool sorted by GKGRECORDID)", "text": "fetch log selected attempt, "
                      f"up to {config.STORE_MAX_CHARS} chars, first {config.TEXT_CAP} chars hash == judged text"},
            "counts": {"layer3_articles": len(D), "included": len(out),
                       "by_tier": {k: int(v) for k, v in out["tier"].value_counts().items()},
                       "rescue_pool": len(pool),
                       "excluded_by_reason": {k: int(v) for k, v in exc["reason"].value_counts().items()},
                       "relevant_policy_excluded": {k: int(v) for k, v in
                                                    exc[exc["GKGRECORDID"].isin(D.loc[policy_lost, "GKGRECORDID"])]
                                                    ["reason"].value_counts().items()},
                       "text_chars_full": {"median": int(out["text_chars_full"].median()) if len(out) else 0,
                                           "over_text_cap": int((out["text_chars_full"] > config.TEXT_CAP).sum())}},
            "outputs": {name: {"rows": len(X), "sha256": runs.sha256(tmp / name)}
                        for name, X in (("input.parquet", out), ("excluded.parquet", exc))},
        }
        runs.publish(day_dir, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest | {"kept": False}


if __name__ == "__main__":
    m = main(sys.argv[1])
    print(json.dumps({k: m[k] for k in ("run_id", "kept", "version", "layer3", "counts", "outputs")}, indent=1,
                     default=str))
