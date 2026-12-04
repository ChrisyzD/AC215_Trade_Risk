"""The Disruption extension of the frozen mention table: `mentions_v3` = every frozen policy mention, unchanged, plus the
Disruption mentions of pinned extraction runs, in one table with the same layout (and `event_type` plus the disruption fields).

Nothing frozen is touched: the policy table (`mentions`), its passages, the partitions and the inventory stay as they are; the
extension is a new immutable run under <root>/mentions_v3 (passages under mentions_v3_passages) with a manifest that pins the
policy run and every extraction run by id and hash.

Partition of a Disruption article = the partition of its day (`config.PARTITION_OF_DAY`, the rule of the policy cohort).
No article and no mention is dropped for a similar title: near-duplicates and quality flags are recorded in the article table
and reported, never used to exclude. An article is kept when its extraction answered (`ok` or `no_events`); a failed one
is listed and excluded for every method alike.

    python -m trade_risk_processor.event_identity.extension freeze --pins pins.json [--passages]
    python -m trade_risk_processor.event_identity.extension report            # QC of the frozen extension table
    python -m trade_risk_processor.event_identity.extension plan --tag v3 --caps '{"opus": N, "grok": N}'   # approved caps only
pins.json: {"<day>": {"dir": "events/l3_event/<day>/llm_extraction_disruption", "run_id": "<run id>"}, ...}  (by id, never CURRENT)
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_identity import cohort, mentions
from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key

TABLE = "mentions_v3"
D_FIELDS = ["event_type", "disruption_type", "disruption_status", "place", "countries", "chokepoint"]
REQUIRED = mentions.REQUIRED + D_FIELDS
OK_STATUS = ("ok", "no_events")
EXPECTED_PROMPT = "extract-disruption-v1"


def _l3_event(data_dir: Path, day: str, sub: str) -> tuple[Path, dict]:
    cur = runs.current(Path(data_dir) / "events" / "l3_event" / day / sub)
    if cur is None:
        raise SystemExit(f"{day}: no l3_event/{sub} run")
    runs.check(*cur)
    return cur


def _col(df: pd.DataFrame, *names: str) -> pd.Series:
    for n in names:
        if n in df.columns:
            return df[n]
    raise SystemExit(f"missing column, one of {names}")


def read_extraction(data_dir: Path, day: str, pin: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(mentions, article results, link) of one pinned disruption extraction run (by id, outputs checked)."""
    d = runs.run_dir(Path(data_dir) / pin["dir"], pin["run_id"])
    if not (d / runs.MANIFEST).exists():
        raise SystemExit(f"{day}: pinned extraction run {d} is missing")
    m = json.loads((d / runs.MANIFEST).read_text())
    runs.check(d, m)
    if pin.get("manifest_sha256") and pin["manifest_sha256"] != runs.sha256(d / runs.MANIFEST):
        raise SystemExit(f"{day}: manifest of {pin['run_id']} is not the pinned one")
    pv = (m.get("settings") or {}).get("prompt_version") or m.get("prompt_version")
    if pv not in (None, EXPECTED_PROMPT):
        raise SystemExit(f"{day}: extraction run {pin['run_id']} is {pv!r}, not {EXPECTED_PROMPT}")
    M = pd.read_parquet(d / "event_mentions.parquet")
    M = M.rename(columns={"event_mention_id": "mention_id"}) if "event_mention_id" in M.columns else M
    R = pd.read_parquet(d / "article_results.parquet")
    return M, R, {"day": day, "run_id": m["run_id"], "manifest_sha256": runs.sha256(d / runs.MANIFEST),
                  "prompt_version": pv}


def build(data_dir: Path, root: Path, pins: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(mention table, article table, links). The policy rows are the frozen table's rows, bit for bit, plus event_type."""
    data_dir, root = Path(data_dir), Path(root)
    pcur = runs.current(root / "mentions")
    if pcur is None:
        raise SystemExit("the policy mention table is not frozen")
    runs.check(*pcur)
    P = pd.read_parquet(pcur[0] / "mentions.parquet")
    P_art = pd.read_parquet(pcur[0] / "articles.parquet", columns=["article_id"])
    pol_part = dict(zip(P["article_id"], P["partition"]))
    rows, arts, links = [], [], {"policy": {"run_id": pcur[1]["run_id"], "manifest_sha256": runs.sha256(pcur[0] / runs.MANIFEST)},
                                 "extractions": {}}
    for day in sorted(pins):
        if day not in cfg.PARTITION_OF_DAY:
            raise SystemExit(f"{day} has no partition in config.PARTITION_OF_DAY")
        part = cfg.PARTITION_OF_DAY[day]
        Mx, Rx, link = read_extraction(data_dir, day, pins[day])
        links["extractions"][day] = link
        dd, _ = _l3_event(data_dir, day, "dataset")
        ft, _ = _l3_event(data_dir, day, "fulltext")
        A = pd.read_parquet(dd / "articles.parquet").set_index("article_id")
        T = pd.read_parquet(ft / "text_articles.parquet").set_index("article_id")
        L = pd.read_parquet(dd / "l3_context.parquet").set_index("article_id")
        C = pd.read_parquet(ft / "chunks.parquet", columns=["chunk_id", "article_id", "chunk_index", "char_start", "char_end"])
        Ci = {r.chunk_id: (r.article_id, int(r.chunk_index), int(r.char_start), int(r.char_end)) for r in C.itertuples()}
        if Rx["article_id"].duplicated().any() or Mx["mention_id"].duplicated().any():
            raise SystemExit(f"{day}: duplicate article or mention ids in the extraction run")
        missing = sorted(set(Rx["article_id"]) - set(A.index))
        if missing:
            raise SystemExit(f"{day}: {len(missing)} extracted articles are not in the dataset run: {missing[:3]}")
        bad = [a for a, t in zip(Rx["article_id"], Rx["text_sha256"]) if T.at[a, "text_sha256"] != t]
        if bad:
            raise SystemExit(f"{day}: {len(bad)} articles were extracted from another text than the fulltext run's: {bad[:3]}")
        n = Mx.groupby("article_id").size()
        for r in Rx[Rx["status"].eq("ok")].itertuples():
            if n.get(r.article_id, 0) != r.n_mentions:
                raise SystemExit(f"{r.article_id}: {n.get(r.article_id, 0)} mention rows, {r.n_mentions} recorded")
        kept = set(Rx.loc[Rx["status"].isin(OK_STATUS), "article_id"])
        for r in Rx.itertuples():
            a = r.article_id
            if a in pol_part and pol_part[a] != part:
                raise SystemExit(f"{a}: policy partition {pol_part[a]} differs from the day's {part}")
            arts.append({"article_id": a, "day": day, "partition": part, "extraction_status": r.status,
                         "kept": a in kept, "n_disruption_mentions": int(n.get(a, 0)), "title": A.at[a, "title"],
                         "has_policy_mentions": a in pol_part, "tier": L.at[a, "tier"] if a in L.index else None,
                         "boilerplate_suspected": bool(T.at[a, "boilerplate_suspected"]) if a in T.index else None,
                         "short_text": bool(T.at[a, "short_text"]) if a in T.index else None,
                         "partial_text": bool(T.at[a, "partial_text"]) if a in T.index else None,
                         "text_sha256": T.at[a, "text_sha256"]})
        Mk = Mx[Mx["article_id"].isin(kept)]
        for r in Mk.itertuples():
            a = r.article_id
            ids = list(r.supporting_chunk_ids)
            for c in ids:
                if c not in Ci or Ci[c][0] != a:
                    raise SystemExit(f"{r.mention_id}: cites chunk {c}, not of its article")
            ids.sort(key=lambda c: Ci[c][1])
            text = T.at[a, "text"]
            ev = [" ".join(text[Ci[c][2]:Ci[c][3]].split())[:cfg.MENTION_EVIDENCE_CHARS]
                  for c in ids[:cfg.ANCHOR_EVIDENCE["chunks"]]]
            x = A.loc[a]
            rows.append({
                "mention_id": r.mention_id, "article_id": a, "mention_index": int(r.mention_index), "partition": part, "day": day,
                "in_s1": False, "description": r.description, "modality": r.modality, "is_primary": bool(r.is_primary),
                "salience_score": int(r.salience_score), "evidence_confidence": r.evidence_confidence,
                "event_date": mentions._s(r.event_date), "effective_date": mentions._s(r.effective_date), "chunk_ids": ids,
                "evidence": ev, "title": x["title"], "source_name": x["source_name"],
                "crawl_time": pd.Timestamp(x["crawl_time"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "page_date": mentions._s(T.at[a, "page_date"]) if "page_date" in T.columns else None,
                "gkg_record_id": x["gkg_record_id"], "extraction": f"disruption:{link['run_id']}",
                "l3_implementers": [], "l3_affected": [], "l3_instrument": None, "event_type": "disruption",
                "disruption_type": r.disruption_type, "disruption_status": r.disruption_status,
                "place": mentions._s(r.place), "countries": [str(c) for c in (r.countries if r.countries is not None else [])],
                "chokepoint": r.chokepoint})
    Dm = pd.DataFrame(rows, columns=REQUIRED)
    Pm = P.assign(event_type="policy", disruption_type=None, disruption_status=None, place=None, chokepoint=None,
                  countries=[[] for _ in range(len(P))])[REQUIRED]
    if set(Dm["mention_id"]) & set(Pm["mention_id"]):
        raise SystemExit("a disruption mention id collides with a policy mention id")
    Dm["_t"] = 1
    Pm["_t"] = 0
    T_all = pd.concat([Pm, Dm], ignore_index=True).sort_values(["crawl_time", "article_id", "_t", "mention_index"],
                                                               ignore_index=True).drop(columns="_t")
    Ar = pd.DataFrame(arts)
    if len(Ar):
        key = Ar["title"].map(lambda t: dedupe_key(clean_title(t)))
        first = {}
        for a, k in sorted(zip(Ar["article_id"], key)):
            if len(k.split()) >= 4:
                first.setdefault(k, a)
        Ar["near_duplicate_of"] = [first.get(k) if len(k.split()) >= 4 and first.get(k) != a else None
                                   for a, k in zip(Ar["article_id"], key)]
    else:
        Ar["near_duplicate_of"] = None
    if (P_art["article_id"].duplicated()).any():
        raise SystemExit("duplicate policy article ids")
    return T_all, Ar, links


def freeze(data_dir: Path | None = None, root: Path | None = None, pins: dict | None = None) -> dict:
    data_dir, root = Path(data_dir or proc.DATA_DIR), Path(root or cfg.ROOT)
    T_all, Ar, links = build(data_dir, root, pins or {})
    fp = runs.fingerprint({"links": links, "version": cfg.VERSION, "table": TABLE})
    cur = runs.current(root / TABLE)
    if cur and cur[1]["input_fingerprint"] == fp and runs.valid(*cur):
        return cur[1]
    D = T_all[T_all["event_type"].eq("disruption")]
    stats = {"mentions": len(T_all), "disruption_mentions": len(D), "policy_mentions": int((T_all["event_type"] == "policy").sum()),
             "by_partition_type": {f"{p}/{t}": int(n) for (p, t), n in T_all.groupby(["partition", "event_type"]).size().items()},
             "disruption_articles": {p: {"extracted": int((g["partition"] == p).sum()), "kept": int(g["kept"].sum()),
                                         "with_mentions": int((g["n_disruption_mentions"] > 0).sum())}
                                     for p, g in Ar.groupby("partition")} if len(Ar) else {},
             "article_status": dict(Counter(Ar["extraction_status"])) if len(Ar) else {},
             "excluded_failed_extraction": sorted(Ar.loc[~Ar["kept"], "article_id"]) if len(Ar) else [],
             "mention_ids_sha256": cohort.ids_sha(T_all["mention_id"]), "extension_ids_sha256": cohort.ids_sha(D["mention_id"])}
    return cohort._publish(root / TABLE, {"mentions.parquet": (T_all, None), "articles.parquet": (Ar, None)},
                           {"stage": "mentions_v3", "input_fingerprint": fp, "links": links, "stats": stats,
                            "guideline_disruption": cfg.GUIDELINE_DISRUPTION})


def freeze_passages(data_dir: Path | None = None, root: Path | None = None) -> dict:
    """Full text of every cited chunk: the policy rows reuse the frozen policy passages, disruption rows read their day's chunks."""
    data_dir, root = Path(data_dir or proc.DATA_DIR), Path(root or cfg.ROOT)
    cur = runs.current(root / TABLE)
    if cur is None:
        raise SystemExit("the extension mention table is not frozen")
    pol = runs.current(root / "passages")
    if pol is None:
        raise SystemExit("the policy passages are not frozen")
    D = pd.read_parquet(cur[0] / "mentions.parquet", columns=["mention_id", "article_id", "day", "chunk_ids", "event_type"])
    PP = pd.read_parquet(pol[0] / "passages.parquet").set_index("mention_id")["passages"]
    rows = [{"mention_id": i, "passages": list(PP[i])} for i in D.loc[D["event_type"].eq("policy"), "mention_id"]]
    for day, g in D[D["event_type"].eq("disruption")].groupby("day"):
        ft, _ = _l3_event(data_dir, day, "fulltext")
        T = pd.read_parquet(ft / "text_articles.parquet", columns=["article_id", "text"]).set_index("article_id")["text"]
        C = {r.chunk_id: (r.article_id, int(r.char_start), int(r.char_end))
             for r in pd.read_parquet(ft / "chunks.parquet", columns=["chunk_id", "article_id", "char_start", "char_end"]).itertuples()}
        for r in g.itertuples():
            ps = []
            for c in r.chunk_ids:
                a, i, j = C[c]
                if a != r.article_id:
                    raise SystemExit(f"{r.mention_id}: chunk {c} is not of its article")
                ps.append(" ".join(T[a][i:j].split()))
            rows.append({"mention_id": r.mention_id, "passages": ps})
    Pdf = pd.DataFrame(rows).sort_values("mention_id", ignore_index=True)
    fp = runs.fingerprint({"mentions": cur[1]["run_id"], "policy_passages": pol[1]["run_id"]})
    out = root / f"{TABLE}_passages"
    old = runs.current(out)
    if old and old[1]["input_fingerprint"] == fp and runs.valid(*old):
        return old[1]
    return cohort._publish(out, {"passages.parquet": (Pdf, None)},
                           {"stage": "passages", "input_fingerprint": fp, "mentions_run": cur[1]["run_id"]})


def make_plan_v3(root: Path | None = None, tag: str = "v3", caps: dict | None = None, base_tag: str = "v2",
                 note: str = "Disruption extension: Disruption anchors, Disruption x Disruption and Policy x Disruption pairs") -> dict:
    """The frozen plan of the Disruption extension, from the frozen extension table and the base plan's annotators.

    Anchors = the Disruption mentions only, so the candidates are Disruption x Disruption and Disruption x Policy pairs and no
    Policy x Policy pair is ever asked again. Every pair stays inside one partition (`scope: within`; the cross-partition overlap
    channel is a separate, sealed, deferred diagnostic as for Policy). The catalogue pass covers the anchors only. `caps` (USD
    per annotator) must be given explicitly: the extension has its own ledger and budget, nothing is inherited from the base plan."""
    root = Path(root or cfg.ROOT)
    from trade_risk_processor.event_identity import reference
    base = reference.load_plan(base_tag, root)
    if not caps or set(caps) != set(base["annotators"]):
        raise SystemExit(f"caps must name every annotator of the base plan: {sorted(base['annotators'])}")
    M, link = mentions.load(root, TABLE)
    anchors = sorted(m["id"] for m in M if m.get("event_type") == "disruption")
    if not anchors:
        raise SystemExit("the extension table has no Disruption mention")
    ann = {n: {"cap_usd": float(caps[n]), "role": a["role"], "transports": a["transports"]} for n, a in base["annotators"].items()}
    ext = {"mentions_table": TABLE, "scope": {n: {p: "within" for p in reference.PARTS} for n in ann}, "catalog": "anchors",
           "event_types": ["disruption"], "parent_tag": base_tag}
    return reference.make_plan(tag, sorted(m["id"] for m in M), anchors, ann, base["adjudicators"], base["overlap_share"], note, root,
                               link, audit=base.get("audit"), adjudication_cap=base.get("adjudication_cap_usd", 0.0), extension=ext)


def report(root: Path | None = None) -> dict:
    """QC aggregates of the frozen extension table: counts by partition and type, mentions per article, flags. No test text."""
    root = Path(root or cfg.ROOT)
    cur = runs.current(root / TABLE)
    if cur is None:
        raise SystemExit("the extension mention table is not frozen")
    M = pd.read_parquet(cur[0] / "mentions.parquet")
    A = pd.read_parquet(cur[0] / "articles.parquet")
    D = M[M["event_type"].eq("disruption")]
    per = D.groupby("article_id").size()
    return {"run_id": cur[1]["run_id"], "stats": cur[1]["stats"],
            "disruption_mentions_per_article": {"mean": float(per.mean()) if len(per) else 0.0,
                                                "max": int(per.max()) if len(per) else 0,
                                                "multi_mention_articles": int((per > 1).sum())},
            "disruption_by_type": {str(k): int(v) for k, v in D["disruption_type"].value_counts().items()},
            "disruption_by_modality": {str(k): int(v) for k, v in D["modality"].value_counts().items()},
            "articles_with_both_types": int(A["has_policy_mentions"].sum()) if len(A) else 0,
            "flags": {c: int(A[c].fillna(False).astype(bool).sum()) for c in ("boilerplate_suspected", "short_text", "partial_text")}
            if len(A) else {},
            "near_duplicate_articles": int(A["near_duplicate_of"].notna().sum()) if len(A) else 0,
            "empty_description": int(D["description"].str.strip().eq("").sum()),
            "without_evidence": int(D["evidence"].map(len).eq(0).sum())}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["freeze", "report", "plan"])
    ap.add_argument("--tag", default="v3")
    ap.add_argument("--caps", default=None, help="plan only: json {annotator: cap_usd}, the approved budget")
    ap.add_argument("--root", default=None)
    ap.add_argument("--pins", default=None, help="json file {day: {dir, run_id}} of the disruption extraction runs")
    ap.add_argument("--passages", action="store_true", help="also freeze the passages of the extension table")
    a = ap.parse_args(argv)
    root = Path(a.root) if a.root else None
    if a.command == "freeze":
        if not a.pins:
            raise SystemExit("--pins is required")
        m = freeze(root=root, pins=json.loads(Path(a.pins).read_text()))
        out = {"mentions_v3": m["run_id"], "stats": m["stats"]}
        if a.passages:
            out["passages"] = freeze_passages(root=root)["run_id"]
        print(json.dumps(out, indent=1, default=str))
    elif a.command == "plan":
        p = make_plan_v3(root, a.tag, json.loads(a.caps) if a.caps else None)
        print(json.dumps({"tag": p["tag"], "plan_sha256": p["plan_sha256"], "anchors": len(p["anchors"]), "ids": len(p["ids"])}, indent=1))
    else:
        print(json.dumps(report(root), indent=1, default=str))


if __name__ == "__main__":
    main()
