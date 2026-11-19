"""Pinned Development inputs for scoring: protocol, Gemini extraction, silver reference (R1 + R2), a clustering run.

Every run is pinned by run id and manifest SHA-256 and checked against its manifest; CURRENT.json is never followed.
The Locked-evaluation gate: every article read must be in the protocol's `development` partition, and no path under a
`locked_evaluation` folder is opened. Locked scoring belongs to the frozen Task 7 run, not to this module.
"""

import json
from pathlib import Path

import pandas as pd

from trade_risk_processor import runs

PARTITION = "development"
PINS = {
    "protocol": {"dir": "events/eval_protocol", "run_id": "20261113T161932665333Z-6346d0",
                 "manifest_sha256": "6f68736fe27789b2f635dd5be8154600350b9b5b79c30af66e83372b9083f6f3"},
    "extraction": {"dir": "events/gemini_extraction/development", "run_id": "20261113T173358453643Z-6e7729",
                   "manifest_sha256": "ef25be20be17f3b7f512a23a329e5bbe80889c701a7fef18149cb219be93a205"},
    "reference_r1": {"dir": "events/reference_annotation/development/r1", "run_id": "20261114T000619260627Z-3b1aac",
                     "manifest_sha256": "5642e9e10b53a136a66891a66db3f47de945d78565f4cee6973d9632556b5de3"},
    "reference_r2": {"dir": "events/reference_annotation/development/r2", "run_id": "20261114T020135285583Z-511ada",
                     "manifest_sha256": "018f752b50cb470cbf01d255de1b8e684cf28946b045525d9cc0875ab661bfd9"},
    "dataset": {"dir": "events/l3_policy/20261012/dataset", "run_id": "20261112T131221988999Z-8138c3",
                "manifest_sha256": "2b7f0017dfb6fe8a465d11e770be91a37f1757b59706a0be263b4c22bae686f5"},
}
# Primary policy-event scope (guidelines v1.1, section 7)
PRIMARY_TYPES = frozenset({"policy_action", "legal_action", "negotiation_or_agreement", "official_statement"})
PRIMARY_ACTORS = frozenset({"government", "mixed"})
UNSCORED_STATUS = frozenset({"uncertain", "unresolved"})


def _refuse_locked(p: Path) -> None:
    if "locked_evaluation" in Path(p).resolve().parts:
        raise SystemExit(f"refused: {p} is under locked_evaluation (Task 7 only, after the freeze)")


def pinned(data_dir: Path, pin: dict) -> tuple[Path, dict]:
    d = Path(data_dir) / pin["dir"] / "runs" / pin["run_id"]
    _refuse_locked(d)
    mp = d / runs.MANIFEST
    if not mp.exists():
        raise SystemExit(f"pinned run {pin['run_id']} not found in {pin['dir']}")
    if runs.sha256(mp) != pin["manifest_sha256"]:
        raise SystemExit(f"pinned run {pin['run_id']}: manifest SHA-256 differs from the pin")
    m = json.loads(mp.read_text())
    if m.get("outputs") and not runs.valid(d, m):
        raise SystemExit(f"pinned run {pin['run_id']} does not match its manifest")
    return d, m


def pin_record(data_dir: Path) -> dict:
    return {k: {"run_id": v["run_id"], "manifest_sha256": v["manifest_sha256"]} for k, v in PINS.items()}


def load_reference(data_dir: Path) -> dict:
    """Development articles, the reference-annotated subset, reference mentions with their events, relations."""
    pdir, _ = pinned(data_dir, PINS["protocol"])
    r1, m1 = pinned(data_dir, PINS["reference_r1"])
    r2, m2 = pinned(data_dir, PINS["reference_r2"])
    if m1.get("partition") != PARTITION or m2.get("partition") != PARTITION:
        raise SystemExit("reference runs are not development runs")
    if m2["r1_run"]["run_id"] != m1["run_id"] or m2["r1_run"]["manifest_sha256"] != PINS["reference_r1"][
            "manifest_sha256"]:
        raise SystemExit("R2 run was not made from the pinned R1 run")
    E = pd.read_parquet(pdir / "eval_articles.parquet")
    dev = set(E.loc[E["partition"] == PARTITION, "article_id"])
    RA = pd.read_parquet(r1 / "reference_articles.parquet")
    RM = pd.read_parquet(r1 / "reference_mentions.parquet")
    RC = pd.read_parquet(r2 / "reference_clusters.parquet")
    RR = pd.read_parquet(r2 / "reference_relations.parquet")
    if not set(RA["article_id"]) <= dev:
        raise SystemExit("reference articles outside the development partition")
    RM = RM.merge(RC[["reference_mention_id", "reference_event_id", "status"]], on="reference_mention_id",
                  how="left", validate="one_to_one")
    RM["in_primary_scope"] = RM["development_type"].isin(PRIMARY_TYPES) & RM["actor_type"].isin(PRIMARY_ACTORS)
    return {"dev_articles": dev, "articles": RA, "mentions": RM, "relations": RR,
            "risk_reasons": {a: list(r) for a, r in zip(E["article_id"], E["risk_reasons"]) if a in dev}}


def load_extraction(data_dir: Path, dev: set[str]) -> dict:
    xdir, xm = pinned(data_dir, PINS["extraction"])
    AR = pd.read_parquet(xdir / "article_results.parquet")
    XM = pd.read_parquet(xdir / "event_mentions.parquet")
    if not set(AR["article_id"]) <= dev:
        raise SystemExit("extraction articles outside the development partition")
    return {"articles": AR, "mentions": XM, "manifest": xm}


def load_assignments(run_dir: Path, dev: set[str]) -> tuple[pd.DataFrame, dict]:
    """A clustering run's STUDENT_ASSIGNMENTS (any method), checked against its manifest; Development only."""
    run_dir = Path(run_dir)
    _refuse_locked(run_dir)
    m = json.loads((run_dir / runs.MANIFEST).read_text())
    if m.get("outputs") and not runs.valid(run_dir, m):
        raise SystemExit(f"clustering run {run_dir.name} does not match its manifest")
    S = pd.read_parquet(run_dir / "student_assignments.parquet")
    if not set(S["article_id"]) <= dev:
        raise SystemExit("clustering run holds articles outside the development partition")
    if not S["model_mention_id"].is_unique:
        raise SystemExit("clustering run assigns a mention twice")
    return S, {"run_id": m.get("run_id", run_dir.name), "manifest_sha256": runs.sha256(run_dir / runs.MANIFEST),
               "method": m.get("method"), "extraction_run": m.get("pins", {}).get("extraction", {}).get("run_id")}


def titles(data_dir: Path, ids: set[str]) -> dict[str, dict]:
    ddir, _ = pinned(data_dir, PINS["dataset"])
    A = pd.read_parquet(ddir / "articles.parquet", columns=["article_id", "title", "source_name", "crawl_time"])
    A = A[A["article_id"].isin(ids)]
    return {r.article_id: {"title": r.title, "source": r.source_name, "crawl_time": pd.Timestamp(r.crawl_time)}
            for r in A.itertuples()}
