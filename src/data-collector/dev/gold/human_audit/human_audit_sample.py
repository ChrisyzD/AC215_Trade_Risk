"""Human audit of the v2-scope gold labels: draw 140 articles from the two gold weeks for blind relabeling by a human,
plus 10 calibration articles outside them. Nothing here calls Jev or scores anything.

Cells partition the 3,000 gold articles by layer-1 decision (coarse rule, same as eval_scope.py) x AI category x AI
confidence; each cell is sampled at random with a fixed seed. final_weight = orig_weight * cell_size / cell_n, so
weighted results estimate the two weeks, not just the oversampled cells.

The blind files carry only what the AI labeler saw (title, source, URL, date) plus empty label columns. AI labels,
filter decisions, strata and weights live in key/, which stays closed until labeling is done (ANNOTATION.md).

Run from src/data-collector:
    uv run python dev/gold/human_audit/human_audit_sample.py                 # write files; if they exist, verify them
    uv run python dev/gold/human_audit/human_audit_sample.py --check-labels  # check labeled blind CSVs (format only)
Output (in dev/gold/human_audit/): human_audit_blind.csv, calibration/calibration_blind.csv,
        key/{human_audit_key,calibration_key}.csv, key/manifest.json
"""

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent  # dev/gold/human_audit
sys.path.insert(0, str(HERE.parents[1]))  # dev/, for gold_jev_variants and jev_v2_scope
from gold_jev_variants import slug  # noqa: E402
from jev_v2_scope import disruption_kw  # noqa: E402

GOLD = HERE.parent
OUT = HERE
WEEKS = ("20260921", "20260928")
SEED = 215

# cell -> (layer-1 keep, AI category group, AI confidence group, quota)
CELLS = {
    "D1": (False, "relevant", "any", 3),
    "D2": (False, "none", "medlow", 15),
    "D3": (False, "none", "high", 25),
    "K1": (True, "policy", "high", 15),
    "K2": (True, "policy", "medlow", 15),
    "K3": (True, "disruption", "high", 10),
    "K4": (True, "disruption", "medlow", 15),
    "K5": (True, "none", "medlow", 20),
    "K6": (True, "none", "high", 22),
}
# calibration: (layer-1 keep, AI category, count), English titles only, drawn after the audit sample
CALIBRATION = [(True, "policy", 3), (True, "disruption", 3), (True, "none", 2), (False, "none", 2)]
# titles and AI labels of these were shown to the annotator while planning the audit (2026-10-23);
# report agreement with and without them
SHOWN_BEFORE_LABELING = {"w0119", "w1437", "x1335"}

TEXT_COLS = ["source", "title", "url"]
LABEL_COLS = ["category", "confidence", "category_after_reading", "opened_article", "notes"]
BLIND_COLS = ["audit_id", "date", "source", "title", "url", "url_slug"] + LABEL_COLS
KEY_COLS = ["audit_id", "gold_id", "week", "audit_cell", "cell_size", "cell_n", "orig_stratum", "orig_weight",
            "final_weight", "n_copies", "ai_category", "ai_trade_relevant", "ai_confidence", "ai_note", "m_ours_rule",
            "m_haolin", "m_cqiao", "disruption_kw", "layer1_keep", "shown_before_labeling", "date", "source", "title",
            "url"]
CATEGORIES = {"policy", "disruption", "none", "unreadable"}
CONFIDENCES = {"high", "medium", "low"}
YES_NO = {"yes", "no"}

FILES = {"blind": OUT / "human_audit_blind.csv", "key": OUT / "key" / "human_audit_key.csv",
         "cal_blind": OUT / "calibration" / "calibration_blind.csv", "cal_key": OUT / "key" / "calibration_key.csv",
         "manifest": OUT / "key" / "manifest.json"}


def load_gold() -> pd.DataFrame:
    """The 3,000 gold articles with v2-scope labels and the layer-1 decision, one row per gold id."""
    parts = []
    for wk in WEEKS:
        G = pd.read_csv(GOLD / f"week_{wk}.csv")
        L = pd.DataFrame([json.loads(x) for x in open(GOLD / f"scope_week_{wk}.jsonl")])
        assert G.id.is_unique and L.id.is_unique and set(G.id) == set(L.id), f"week {wk}: gold CSV and labels differ"
        # week CSV `confidence` belongs to the older label schema; the v2-scope one comes from the jsonl
        X = G.drop(columns=["confidence", "note"]).merge(
            L[["id", "trade_relevant", "category", "confidence", "note"]], on="id", how="inner", validate="1:1")
        X["week"] = wk
        parts.append(X)
    X = pd.concat(parts, ignore_index=True)
    X["disruption_kw"] = [disruption_kw(t, u) for t, u in zip(X.title, X.url)]
    X["layer1_keep"] = X.m_ours_rule | X.m_cqiao | X.disruption_kw
    X["date"] = X.crawl_time.str[:10]
    X["cell"] = [cell_of(r) for r in X.itertuples()]
    return X.sort_values("id", ignore_index=True)


def cell_of(r) -> str:
    rel = "relevant" if r.category != "none" else "none"
    conf = "high" if r.confidence == "high" else "medlow"
    hits = [c for c, (keep, cat, cf, _) in CELLS.items()
            if keep == r.layer1_keep and cat in (r.category, rel) and cf in (conf, "any")]
    assert len(hits) == 1, f"{r.id} falls in {hits}"
    return hits[0]


def build(X: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Audit sample (shuffled, anonymous ids) and calibration sample."""
    size = X.cell.value_counts()
    S = []
    for c, (*_, n) in CELLS.items():
        s = X[X.cell == c].sample(n=n, random_state=seed)
        S.append(s.assign(cell_size=size[c], cell_n=n, final_weight=s.weight * size[c] / n))
    S = pd.concat(S).sample(frac=1, random_state=seed).reset_index(drop=True)
    S["audit_id"] = [f"h{i:03d}" for i in range(1, len(S) + 1)]

    rest = X[~X.id.isin(S.id) & X.stratum.ne("N_nonen")]
    C = pd.concat([rest[(rest.layer1_keep == keep) & (rest.category == cat)].sample(n=n, random_state=seed + 1)
                   for keep, cat, n in CALIBRATION])
    C = C.sample(frac=1, random_state=seed + 1).reset_index(drop=True)
    C["audit_id"] = [f"c{i:02d}" for i in range(1, len(C) + 1)]
    return S, C


def to_key(S: pd.DataFrame) -> pd.DataFrame:
    K = S.rename(columns={"id": "gold_id", "cell": "audit_cell", "stratum": "orig_stratum", "weight": "orig_weight",
                          "category": "ai_category", "trade_relevant": "ai_trade_relevant",
                          "confidence": "ai_confidence", "note": "ai_note"})
    K["shown_before_labeling"] = K.gold_id.isin(SHOWN_BEFORE_LABELING)
    return K[KEY_COLS]


def to_blind(S: pd.DataFrame) -> pd.DataFrame:
    B = S.assign(url_slug=S.url.map(slug), **{c: "" for c in LABEL_COLS})
    return B[BLIND_COLS]


def write_csv(df: pd.DataFrame, path: Path) -> None:
    # quoted UTF-8 with BOM: Excel opens non-ASCII titles correctly and keeps commas inside titles
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, quoting=csv.QUOTE_ALL, encoding="utf-8-sig")


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(X: pd.DataFrame, S: pd.DataFrame, C: pd.DataFrame, seed: int) -> list[str]:
    """Checks on the in-memory sample; returns one line per passed check, raises on failure."""
    ok = []
    assert X.id.is_unique and len(X) == 3000, "gold ids not unique or not 3,000"
    assert X.cell.value_counts().sum() == len(X) and X.cell.notna().all(), "cells do not partition the gold set"
    ok.append(f"cells partition the {len(X):,} gold articles (each falls in exactly one cell)")

    got = S.cell.value_counts().to_dict()
    want = {c: q for c, (*_, q) in CELLS.items()}
    assert got == want and len(S) == 140, f"cell counts {got} != quotas {want}"
    ok.append("cell counts match quotas: " + ", ".join(f"{c}={n}" for c, n in want.items()) + f" (total {len(S)})")
    cal = C.groupby(["layer1_keep", "category"]).size().to_dict()
    assert cal == {(k, c): n for k, c, n in CALIBRATION} and len(C) == 10, f"calibration counts {cal}"
    ok.append(f"calibration counts match ({len(C)} items, English only)")

    for name, D in (("audit", S), ("calibration", C)):
        assert D.audit_id.is_unique and D.id.is_unique, f"{name}: duplicate ids"
    assert not set(S.id) & set(C.id) and not set(S.audit_id) & set(C.audit_id), "audit and calibration overlap"
    ok.append("audit_id and gold_id unique; audit and calibration samples disjoint")

    for D in (S, C):
        J = D[["id", "title", "url", "source", "category", "confidence"]].merge(
            X[["id", "title", "url", "source", "category", "confidence"]], on="id", suffixes=("", "_g"),
            validate="1:1")
        assert len(J) == len(D), "gold ids missing from the gold set"
        for c in ("title", "url", "source", "category", "confidence"):
            assert (J[c] == J[c + "_g"]).all(), f"{c} differs after join"
    ok.append("every sampled gold_id joins 1:1 to week CSV + scope jsonl; text and AI labels match the source")

    assert ((S.final_weight - S.weight * S.cell_size / S.cell_n).abs() < 1e-9).all()
    ok.append("final_weight = orig_weight * cell_size / cell_n for every row")

    S2, C2 = build(X, seed)
    assert S2[["audit_id", "id"]].equals(S[["audit_id", "id"]]) and C2[["audit_id", "id"]].equals(C[["audit_id", "id"]])
    ok.append(f"rebuilding with seed {seed} gives the identical sample and order")
    return ok


def check_files(S: pd.DataFrame, C: pd.DataFrame) -> list[str]:
    """Existing files on disk still match a fresh build (ids, order, text) and keep their structure."""
    ok = []
    for kb, kk, D in (("blind", "key", S), ("cal_blind", "cal_key", C)):
        B, K = read_csv(FILES[kb]), read_csv(FILES[kk])
        assert list(B.columns) == BLIND_COLS, f"{FILES[kb].name}: columns changed"
        assert list(K.columns) == KEY_COLS, f"{FILES[kk].name}: columns changed"
        assert list(K.audit_id) == list(D.audit_id) and list(K.gold_id) == list(D.id), f"{FILES[kk].name}: ids differ"
        assert set(B.audit_id) == set(K.audit_id) and len(B) == len(K), f"{FILES[kb].name}: audit_ids differ from key"
        J = B.merge(K[["audit_id"] + TEXT_COLS], on="audit_id", suffixes=("", "_k"), validate="1:1")
        bad = [f"{r.audit_id}.{c}" for c in TEXT_COLS for r in J[J[c] != J[c + "_k"]].itertuples()]
        assert not bad, f"{FILES[kb].name}: article text changed in {bad[:10]}"
        ok.append(f"{FILES[kb].name} and {FILES[kk].name}: columns, ids and article text intact ({len(B)} rows)")
    leaked = set(BLIND_COLS) & (set(KEY_COLS) - {"audit_id", "date", "source", "title", "url"})
    assert not leaked, f"blind file exposes {leaked}"
    ok.append("blind files carry no AI label, confidence, filter, stratum or weight column")
    return ok


def check_labels() -> None:
    """Format check of the labeled blind files; never prints AI labels."""
    for kb, kk in (("cal_blind", "cal_key"), ("blind", "key")):
        B, K = read_csv(FILES[kb]), read_csv(FILES[kk])
        errs = []
        if list(B.columns) != BLIND_COLS:
            errs.append(f"columns are {list(B.columns)}, expected {BLIND_COLS} (check delimiter and encoding)")
        else:
            J = B.merge(K[["audit_id"] + TEXT_COLS], on="audit_id", how="outer", suffixes=("", "_k"), indicator=True)
            errs += [f"{a}: audit_id not in key" for a in J[J._merge == "left_only"].audit_id]
            errs += [f"{a}: row missing" for a in J[J._merge == "right_only"].audit_id]
            if not B.audit_id.is_unique:
                errs.append("duplicate audit_id rows")
            J = J[J._merge == "both"]
            errs += [f"{r.audit_id}: {c} was edited" for c in TEXT_COLS for r in J[J[c] != J[c + "_k"]].itertuples()]
            done = 0
            for r in B.itertuples():
                v = {c: str(getattr(r, c)).strip().lower() for c in LABEL_COLS}
                if not v["category"]:
                    if any(v[c] for c in LABEL_COLS if c != "notes"):
                        errs.append(f"{r.audit_id}: category empty but other label columns filled")
                    continue
                done += 1
                if v["category"] not in CATEGORIES:
                    errs.append(f"{r.audit_id}: category '{v['category']}' not in {sorted(CATEGORIES)}")
                if v["category"] != "unreadable" and v["confidence"] not in CONFIDENCES:
                    errs.append(f"{r.audit_id}: confidence '{v['confidence']}' not in {sorted(CONFIDENCES)}")
                if v["category_after_reading"] and v["category_after_reading"] not in CATEGORIES:
                    errs.append(f"{r.audit_id}: category_after_reading '{v['category_after_reading']}' not allowed")
                if v["opened_article"] and v["opened_article"] not in YES_NO:
                    errs.append(f"{r.audit_id}: opened_article '{v['opened_article']}' not yes/no")
                if v["category_after_reading"] and v["opened_article"] != "yes":
                    errs.append(f"{r.audit_id}: category_after_reading set but opened_article is not yes")
                if v["confidence"] == "low" and not v["notes"]:
                    print(f"  reminder (not an error): {r.audit_id} has low confidence and no note")
            print(f"{FILES[kb].name}: {done}/{len(B)} labeled")
        print("  OK" if not errs else "  " + "\n  ".join(errs))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--check-labels", action="store_true")
    args = ap.parse_args()
    if args.check_labels:
        check_labels()
        return

    X = load_gold()
    S, C = build(X, args.seed)
    checks = validate(X, S, C, args.seed)
    C = C.assign(cell_size="", cell_n="", final_weight="")  # calibration is not weighted

    present = [p for k, p in FILES.items() if k != "manifest" and p.exists()]
    if present and len(present) < 4:
        sys.exit(f"some output files exist and some do not ({[p.name for p in present]}); resolve by hand, "
                 "nothing was written")
    if present:
        checks += check_files(S, C)
        print("output files exist: kept as they are (never overwritten), verified against a fresh build")
    else:
        for kb, kk, D in (("blind", "key", S), ("cal_blind", "cal_key", C)):
            write_csv(to_blind(D), FILES[kb])
            write_csv(to_key(D), FILES[kk])
        checks += check_files(S, C)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
        manifest = {
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"), "git_sha": sha,
            "seed": args.seed, "weeks": list(WEEKS),
            "cells": {c: {"layer1_keep": k, "ai_category": cat, "ai_confidence": cf, "size": int((X.cell == c).sum()),
                          "n": q} for c, (k, cat, cf, q) in CELLS.items()},
            "calibration": [{"layer1_keep": k, "ai_category": c, "n": n} for k, c, n in CALIBRATION],
            "inputs_sha256": {p.name: sha256(p) for wk in WEEKS
                              for p in (GOLD / f"week_{wk}.csv", GOLD / f"scope_week_{wk}.jsonl")},
            "outputs_sha256": {p.name: sha256(p) for k, p in FILES.items() if k != "manifest"},
        }
        FILES["manifest"].write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"wrote {OUT}")
    print("\n".join("  pass  " + c for c in checks))


if __name__ == "__main__":
    main()
