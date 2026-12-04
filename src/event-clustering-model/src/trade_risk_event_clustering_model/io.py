"""Offline research datasets and sealed references; common I/O comes from the production package."""
import hashlib
import os
from pathlib import Path
import pandas as pd
from trade_risk_event_clustering.io import (sha256, current, git_state, ledger_spent, ledger_book, vectors, publish)  # noqa: F401  (re-exported for research scripts)

DATA_DIR = Path(os.environ.get("CLUSTERING_DATA_DIR", "data/dev"))
PARTITIONS = ("train", "validation", "test")

def mentions(root: Path, partition: str) -> tuple[list[dict], dict]:
    """The frozen mentions of one partition in stream order, with their full cited passages, and the links to the runs."""
    if partition not in PARTITIONS:
        raise SystemExit(f"unknown partition {partition}")
    run, m = current(Path(root) / "mentions")
    prun, pm = current(Path(root) / "passages")
    if pm["mentions_run"] != m["run_id"]:
        raise SystemExit("passages of another mention table")
    D = pd.read_parquet(run / "mentions.parquet")
    P = pd.read_parquet(prun / "passages.parquet").set_index("mention_id")["passages"]
    D = D[D["partition"].eq(partition)].reset_index(drop=True)
    none = lambda x: x if isinstance(x, str) and x else None  # noqa: E731
    out = [{"mention_id": r.mention_id, "article_id": r.article_id, "mention_index": int(r.mention_index),
            "crawl_time": r.crawl_time, "day": r.day, "partition": r.partition, "in_s1": bool(r.in_s1), "title": r.title,
            "source": r.source_name, "page_date": none(r.page_date), "description": r.description, "modality": r.modality,
            "is_primary": bool(r.is_primary), "event_date": none(r.event_date), "effective_date": none(r.effective_date),
            "evidence": [str(x) for x in P[r.mention_id]], "gkg_record_id": r.gkg_record_id} for r in D.itertuples()]
    if len({x["mention_id"] for x in out}) != len(out):
        raise SystemExit("duplicate mention ids")
    links = {"mentions_run": m["run_id"], "passages_run": pm["run_id"],
             "mentions_sha256": m["outputs"]["mentions.parquet"]["sha256"],
             "passages_sha256": pm["outputs"]["passages.parquet"]["sha256"]}
    if (Path(root) / "PARTITIONS.json").is_file():
        links["partitions_sha256"] = sha256(Path(root) / "PARTITIONS.json")
    if "extractions" in m:
        links["extractions"] = m["extractions"]
    eligible = m.get("stats", {}).get("by_partition", {}).get(partition, {}).get("articles")
    if eligible is not None:
        links["eligible_articles"] = eligible
    return out, {**links,
                 "mention_ids_sha256": hashlib.sha256("\n".join(sorted(x["mention_id"] for x in out)).encode()).hexdigest()}


def reference(ref_home: Path, partition: str, unseal_test: bool = False) -> tuple[list[dict], dict]:
    """The published reference of one partition. Test labels open only with unseal_test, which the final scoring passes."""
    if partition == "test" and not unseal_test:
        raise SystemExit("the test reference is sealed: only the final scoring may open it")
    run, m = current(Path(ref_home) / f"published_{partition}")
    A = pd.read_parquet(run / "assignments.parquet")
    extra = [c for c in ("reference_status", "primary_eligible", "lenient_eligible", "event_type", "component_id", "annotator")
             if c in A.columns]                       # reference-policy-v1 references carry explicit eligibility
    B = A[["mention_id", "reference_event_id", "validity", "status", "partition", *extra]].astype(object)
    return B.where(B.notna(), None).to_dict("records"), {
        "reference_version": m["reference_version"], "reference_run": m["run_id"], "guideline": m["guideline"]["version"],
        "reference_policy_sha256": m.get("policy_sha256"), "reference_input_fingerprint": m.get("input_fingerprint"),
        "reference_home": str(Path(ref_home) / f"published_{partition}"),
        "reference_sha256": m["outputs"]["assignments.parquet"]["sha256"], "reference_plan_sha256": m.get("plan_sha256"),
        "reference_mentions_run": (m.get("mentions_run") or {}).get("run_id")}


def pairs(ref_home: Path, partition: str) -> pd.DataFrame:
    if partition == "test":
        raise SystemExit("test pairs are sealed")
    run = current(Path(ref_home) / f"published_{partition}")[0]
    return pd.read_parquet(run / ("pairs.parquet" if (run / "pairs.parquet").exists() else "constraints.parquet"))



def source_sha256():
    from trade_risk_event_clustering import io as shared
    own = hashlib.sha256()
    for p in sorted(Path(__file__).parent.rglob("*.py")):
        own.update(p.name.encode() + b"\0" + p.read_bytes())
    return hashlib.sha256((own.hexdigest() + shared.source_sha256()).encode()).hexdigest()
