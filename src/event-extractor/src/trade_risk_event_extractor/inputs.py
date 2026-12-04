"""The event-extraction input of one day, from the selected layer-3 run, and its routing to the extractors:

    python -m trade_risk_event_extractor.inputs 20261012 [--version event-input-v1|policy-input-v1]

Layer 1-3 outputs are only read (upstream.py). Writes <DATA_DIR>/events/<event_input|policy_input>/<day>/runs/<run_id>/
(input.parquet, excluded.parquet, manifest.json) and selects it in CURRENT.json (runs.publish: outputs checked against
their rows and SHA-256); keeps the selected run when the layer-3 run and the rules are the same. l3input reads it.

Both versions
- common: judge_status == ok, text_source == full_text, text_ok == True
- A core:      label relevant,   category policy       (default policy input)
- B adjacent:  label borderline, category policy       (included, flagged; borderline_type kept)
- excluded, with one reason code each (first that applies): judge_<status>, label_none, gkg_card_only, text_not_ok,
  borderline_<category>, disruption_not_sampled, other

policy-input-v1 (moved here from trade_risk_processor.policy_input unchanged; the frozen policy mentions came from it)
- C rescue audit (pilot only): label relevant, category disruption; a fixed sample of RESCUE_N (pandas sample, seed
  SEED, over the pool sorted by GKGRECORDID) to measure how many policy mentions the extraction finds in them; the rest
  are excluded as disruption_not_sampled

event-input-v1 (policy and disruption; no rescue sample)
- D core:      label relevant,   category disruption
- E adjacent:  label borderline, category disruption   (included, flagged; borderline_type kept)
- scope: the extractor each article is routed to, from its layer-3 category (A, B: policy; D, E: disruption). A and B
  rows are the same rows, with the same values, as policy-input-v1's.

Layer 3's article-level fields are context (l3_* columns), never mention labels. The text is the URL's selected fetch
attempt from layer 3's fetch log (up to STORE_MAX_CHARS), checked against the text layer 3 judged: the SHA-256 of its
first text_cap characters (layer 3's manifest) must equal texts.parquet's text_sha256.
"""

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from trade_risk_event_extractor import config, runs, upstream

SEED = 215
RESCUE_N = 15
SOURCE_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()   # the rules this module applies
L3_CONTEXT = ["summary", "measure_name", "instrument", "direction", "stage", "evidence", "products", "hs_codes",
              "effective_date", "implementers", "affected", "more_measures", "sectors", "borderline_type", "note"]
L3_DISRUPTION = ["disruption_type", "disruption_countries", "place", "chokepoint", "disruption_status"]

# version -> tiers (tier -> (layer-3 label, layer-3 category)), rescue sample, context columns, default output folder
VERSIONS = {
    "policy-input-v1": {"tiers": {"A_core": ("relevant", "policy"), "B_adjacent": ("borderline", "policy")},
                        "rescue": True, "context": L3_CONTEXT, "out": "policy_input"},
    "event-input-v1": {"tiers": {"A_core": ("relevant", "policy"), "B_adjacent": ("borderline", "policy"),
                                 "D_core": ("relevant", "disruption"), "E_adjacent": ("borderline", "disruption")},
                       "rescue": False, "context": L3_CONTEXT + L3_DISRUPTION, "out": "event_input"},
}
DEFAULT_VERSION = "event-input-v1"
TIER_ORDER = {"A_core": 0, "B_adjacent": 1, "C_rescue_audit": 2, "D_core": 3, "E_adjacent": 4}
SCOPE_OF_TIER = {"A_core": "policy", "B_adjacent": "policy", "C_rescue_audit": "policy", "D_core": "disruption",
                 "E_adjacent": "disruption"}
VERSION = "policy-input-v1"     # what trade_risk_processor.policy_input wrote; main() still defaults to it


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
        return f"borderline_{r.category}"
    if r.label == "relevant" and r.category == "disruption":
        return "disruption_not_sampled"
    return "other"


def default_dir(version: str) -> Path:
    """<DATA_DIR>/events/<policy_input|event_input>: where a version's runs go by default."""
    return config.DATA_DIR / "events" / VERSIONS[version]["out"]


def main(day: str, out_dir: Path | None = None, version: str = VERSION) -> dict:
    spec = VERSIONS[version]
    d3, m3 = upstream.layer3_run(day)
    cap = upstream.text_cap(m3)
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
    for t, (label, category) in spec["tiers"].items():
        tier[ok & D["label"].eq(label) & D["category"].eq(category)] = t
    pool = D[ok & D["label"].eq("relevant") & D["category"].eq("disruption")].sort_values("GKGRECORDID")
    if spec["rescue"]:
        rescue = pool.sample(n=min(RESCUE_N, len(pool)), random_state=SEED).index
        tier[rescue] = "C_rescue_audit"
    D["tier"] = tier

    # Full text: the selected fetch attempt of each included article's URL, checked against what layer 3 judged
    logged = upstream.read_fetch_log(upstream.fetch_log_paths(day))
    inc = D[D["tier"].notna()].copy()
    texts, chars, tsha, match = [], [], [], []
    for r in inc.itertuples():
        a = upstream.select_attempt(logged.get(r.url, []))
        t = (a or {}).get("text") or ""
        texts.append(t)
        chars.append(len(t))
        tsha.append(sha(t) if t else None)
        match.append(bool(t) and sha(t[:cap]) == r.sent_sha256)
    inc["text"], inc["text_chars_full"], inc["text_sha256_full"], inc["text_matches_judged"] = texts, chars, tsha, match
    if not all(match):
        bad = inc.loc[[not m for m in match], "GKGRECORDID"].tolist()
        raise SystemExit(f"{len(bad)} included articles' fetch-log text does not match the text layer 3 judged: {bad[:5]}")

    context = [c for c in spec["context"] if c in inc.columns]
    out = inc[["GKGRECORDID", "tier", "title", "SourceCommonName", "url", "final_url", "crawl_time", "pub_date",
               "available_at", "label", "category"] + context
              + [f"l2_{c}" for c in s_cols if c != "GKGRECORDID"]
              + ["text_chars", "text_chars_full", "text_sha256_full", "sent_sha256", "text_matches_judged", "text"]]
    out = out.rename(columns={"label": "l3_label", "category": "l3_category", "text_chars": "text_chars_judged",
                              **{c: f"l3_{c}" for c in context}})
    if not spec["rescue"]:
        out.insert(2, "scope", out["tier"].map(SCOPE_OF_TIER))
    out = out.sort_values(["tier", "GKGRECORDID"], key=lambda s: s.map(TIER_ORDER) if s.name == "tier" else s)
    out = out.reset_index(drop=True)

    exc = D[D["tier"].isna()].copy()
    exc["reason"] = [reason(r) for r in exc.itertuples()]
    exc = exc[["GKGRECORDID", "reason", "judge_status", "label", "category", "borderline_type", "text_source",
               "fetch_status", "text_ok", "title", "url"]].sort_values(["reason", "GKGRECORDID"]).reset_index(drop=True)

    day_dir = Path(out_dir or default_dir(version)) / day
    l3 = {"day": day, "run_id": m3["run_id"], "path": str(d3.relative_to(config.DATA_DIR)),
          "manifest_sha256": runs.sha256(d3 / runs.MANIFEST), "prompt": m3["prompt"]}
    fp_in = {"layer3": l3, "version": version, "source_sha256": SOURCE_SHA}
    if spec["rescue"]:
        fp_in |= {"seed": SEED, "rescue_n": RESCUE_N}
    fp = runs.fingerprint(fp_in)
    cur = runs.current(day_dir)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        return cur[1] | {"kept": True}
    rules = {"common": "judge_status == ok & text_source == full_text & text_ok",
             **{t: f"{label} & {category}" for t, (label, category) in spec["tiers"].items()}}
    if spec["rescue"]:
        rules["C_rescue_audit"] = f"relevant & disruption, sample {RESCUE_N} seed {SEED} (pool sorted by GKGRECORDID)"
    else:
        rules["scope"] = {t: SCOPE_OF_TIER[t] for t in spec["tiers"]}
    rules["text"] = (f"fetch log selected attempt, up to {config.STORE_MAX_CHARS} chars, first {cap} chars hash == "
                     "judged text")
    run_id = runs.new_run_id()
    tmp = runs.begin(day_dir, run_id)
    try:
        out.to_parquet(tmp / "input.parquet", index=False)
        exc.to_parquet(tmp / "excluded.parquet", index=False)
        lost = {}
        for category in ("policy", "disruption"):
            if any(c == category for _, c in spec["tiers"].values()):
                m = D["label"].eq("relevant") & D["category"].eq(category) & D["tier"].isna()
                lost[f"relevant_{category}_excluded"] = {k: int(v) for k, v in exc[exc["GKGRECORDID"].isin(
                    D.loc[m, "GKGRECORDID"])]["reason"].value_counts().items()}
        counts = {"layer3_articles": len(D), "included": len(out),
                  "by_tier": {k: int(v) for k, v in out["tier"].value_counts().items()}}
        if spec["rescue"]:
            counts["rescue_pool"] = len(pool)
        else:
            counts["by_scope"] = {k: int(v) for k, v in out["scope"].value_counts().items()}
        counts |= {"excluded_by_reason": {k: int(v) for k, v in exc["reason"].value_counts().items()}, **lost,
                   "text_chars_full": {"median": int(out["text_chars_full"].median()) if len(out) else 0,
                                       "over_text_cap": int((out["text_chars_full"] > cap).sum())}}
        manifest = {
            "day": day, "run_id": run_id, "version": version,
            "created_at": runs.now(), "code_version": config.CODE_VERSION,
            "builder": {"module": __name__, "source_sha256": SOURCE_SHA, "pandas": pd.__version__},
            "layer3": l3, "input_fingerprint": fp,
            "layer2": {"run_id": m3["layer2"]["run_id"]}, "layer1": {"run_id": m3["layer1"]["run_id"]},
            "rules": rules, "counts": counts,
            "outputs": {name: {"rows": len(X), "sha256": runs.sha256(tmp / name)}
                        for name, X in (("input.parquet", out), ("excluded.parquet", exc))},
        }
        runs.publish(day_dir, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest | {"kept": False}


def cli(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m trade_risk_event_extractor.inputs")
    p.add_argument("day")
    p.add_argument("--version", choices=sorted(VERSIONS), default=VERSION,
                   help=f"input rules (default {VERSION}, as trade_risk_processor.policy_input)")
    p.add_argument("--out-dir", type=Path, help="default: <DATA_DIR>/events/<policy_input|event_input>")
    a = p.parse_args(argv)
    m = main(a.day, out_dir=a.out_dir, version=a.version)
    print(json.dumps({k: m[k] for k in ("run_id", "kept", "version", "layer3", "counts", "outputs")}, indent=1,
                     default=str))


if __name__ == "__main__":
    cli()
