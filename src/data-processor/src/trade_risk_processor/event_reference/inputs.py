"""What the reference annotator may see, and nothing else.

The protocol run is read by its pinned run id and manifest SHA-256. reference_input.parquet must pass the protocol's
own allowlist validation (event_protocol.blind.validate); only its columns are rendered. eval_articles.parquet is read
for two fields that never reach a prompt: the partition (to refuse locked articles) and the duplicate component (to
force duplicate copies into each other's R2 candidates).
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from trade_risk_processor import runs
from trade_risk_processor.event_protocol import blind
from trade_risk_processor.event_reference import config as cfg


@dataclass(frozen=True)
class Article:
    article_id: str                      # reconciliation only: never rendered
    title: str
    source_name: str
    crawl_time: str                      # ISO UTC
    publication_date: str | None
    publication_date_status: str
    text: str
    text_sha256: str
    chunks: tuple[tuple[str, int, int], ...]   # (chunk_id, char_start, char_end), in order


def protocol_dir(data_dir: Path, protocol: dict | None = None) -> tuple[Path, dict]:
    p = protocol or cfg.PROTOCOL
    d = Path(data_dir) / p["dir"] / "runs" / p["run_id"]
    mp = d / runs.MANIFEST
    if not mp.exists():
        raise SystemExit(f"protocol run {p['run_id']} not found in {d.parent}")
    if runs.sha256(mp) != p["manifest_sha256"]:
        raise SystemExit(f"protocol run {p['run_id']}: manifest is not the pinned one")
    m = json.loads(mp.read_text())
    runs.check(d, m)
    return d, m


def load(data_dir: Path, protocol: dict | None = None) -> dict:
    """The blind reference input (validated against the allowlist and the protocol's chunks) and the partition map."""
    d, m = protocol_dir(data_dir, protocol)
    P = pd.read_parquet(d / "reference_input.parquet")
    errs = blind.validate(P)
    if errs:
        raise SystemExit(f"reference input fails the blind allowlist: {errs[:3]}")
    EA = pd.read_parquet(d / "eval_articles.parquet", columns=["article_id", "partition", "dup_component_id"])
    return {"dir": d, "manifest": m, "P": P.set_index("article_id", drop=False), "EA": EA.set_index("article_id")}


def freeze_fingerprint() -> str:
    """What locked-evaluation annotation must be frozen on: prompts, schemas, guideline, model settings, R2 settings."""
    from trade_risk_processor.event_reference import prompts
    return runs.fingerprint({"prompts": prompts.fingerprints(), "llm": cfg.LLM, "r2": cfg.R2,
                             "version": cfg.VERSION})


def check_partition(partition: str) -> None:
    """Development is open. Locked evaluation opens only when config.FREEZE equals the current freeze fingerprint,
    i.e. prompts and settings were frozen on development and approved."""
    if partition not in cfg.PARTITIONS:
        raise SystemExit(f"unknown partition {partition!r}")
    if partition == "locked_evaluation" and cfg.FREEZE != freeze_fingerprint():
        raise SystemExit("locked_evaluation is closed: prompts and settings are not frozen (config.FREEZE "
                         f"{cfg.FREEZE!r} != current {freeze_fingerprint()}); freeze them on development first")


def partition_ids(data: dict, partition: str) -> list[str]:
    ea = data["EA"]
    return sorted(ea.index[ea["partition"] == partition])


def select(data: dict, ids: list[str], partition: str = "development") -> list[str]:
    """The ids, checked: unique, in the protocol's blind input, all in `partition`, and the partition open."""
    check_partition(partition)
    ids = list(ids)
    if len(set(ids)) != len(ids) or not ids:
        raise SystemExit("selection empty or has duplicate ids")
    unknown = [a for a in ids if a not in data["P"].index]
    if unknown:
        raise SystemExit(f"not in the blind reference input: {unknown}")
    wrong = {a: data["EA"].at[a, "partition"] for a in ids if data["EA"].at[a, "partition"] != partition}
    if wrong:
        raise SystemExit(f"articles outside {partition}: {wrong}")
    return sorted(ids)


def article(data: dict, aid: str) -> Article:
    r = data["P"].loc[aid]
    ch = tuple((k["chunk_id"], int(k["char_start"]), int(k["char_end"])) for k in r["chunks"])
    return Article(article_id=aid, title=r["title"], source_name=r["source_name"],
                   crawl_time=pd.Timestamp(r["crawl_time"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   publication_date=r["publication_date"] if isinstance(r["publication_date"], str) else None,
                   publication_date_status=r["publication_date_status"], text=r["text"],
                   text_sha256=r["text_sha256"], chunks=ch)


def segments(a: Article) -> list[tuple[str, str, str]]:
    """(label, chunk_id, text shown) per chunk; overlapping text is shown once, under the earlier label."""
    out, end = [], 0
    for i, (cid, s, e) in enumerate(a.chunks):
        out.append((f"C{i}", cid, a.text[max(s, end):e].strip()))
        end = max(end, e)
    return out


def render(a: Article) -> str:
    chunks = "\n\n".join(f"[{lab}] {t}" for lab, _, t in segments(a))
    return (f"ARTICLE\ntitle: {a.title}\nsource: {a.source_name}\nfirst seen by GDELT (UTC): {a.crawl_time}\n"
            f"page date (page metadata, may be an update date; status vs crawl day: {a.publication_date_status}): "
            f"{a.publication_date or 'unknown'}\n\nTEXT (cleaned body without the title, in labelled chunks; "
            f"overlapping text is shown once)\n{chunks}")


def input_fingerprint(data: dict, ids: list[str]) -> str:
    """Hash of exactly what the selected articles contribute: their projected rows."""
    h = hashlib.sha256()
    for aid in sorted(ids):
        a = article(data, aid)
        h.update(json.dumps([a.article_id, a.title, a.source_name, a.crawl_time, a.publication_date,
                             a.publication_date_status, a.text_sha256, a.chunks]).encode())
    return h.hexdigest()
