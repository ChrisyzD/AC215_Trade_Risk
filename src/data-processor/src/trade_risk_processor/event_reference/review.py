"""Review packets for sample-based QA of the silver reference labels (Claude Code reads them; a human approves).

export() writes, once, to <root>/review/<export_id>/:
  packet_<article_id>.md     title, clean text in labelled chunks, R1 mentions with evidence, R2 clusters and the
                             relations behind them, adjudication items, and the review questions
  index.json                 provenance (protocol, R1 and R2 runs and manifest hashes) and the selection rule
  README.md                  how to review, and the corrections format
Inputs: the blind reference input and the reference runs only. No student (Gemini extraction) output, no historical
weak labels, no Review UI records.

Reviewers write proposed corrections to corrections.proposed.jsonl next to the packets (validate_corrections checks
it). Raw silver runs are never edited. A correction becomes human-verified only with status "human_approved" and an
approver; anything else stays a proposal.
"""

import hashlib
import json
from pathlib import Path

import pandas as pd

from trade_risk_processor import runs
from trade_risk_processor.event_reference import config as cfg
from trade_risk_processor.event_reference import inputs

QUESTIONS = [
    "Missing events: does the text report an in-scope or auxiliary development that has no mention? Cite the chunk.",
    "Incorrect events: is any mention not an event under the guidelines (background, opinion, out of scope)?",
    "Evidence: does each evidence quote, in its cited chunks, state the mention as described?",
    "Types: are development_type, actor_type, modality and the date right (section 7 scope)?",
    "Over-merging: is any mention in a cluster with a mention of a different development (stage, actor, time)?",
    "Over-splitting: is any mention in a different cluster from a mention of the same development?",
    "Uncertain or unresolved items: what is the right decision, and why?",
]
ISSUES = ("missing_event", "incorrect_event", "evidence_unsupported", "wrong_type", "wrong_modality", "wrong_date",
          "over_merge", "over_split", "relation_wrong", "other")
TARGETS = ("article", "mention", "cluster", "relation")
CORRECTION_FIELDS = ("export_id", "article_id", "target", "target_id", "issue", "proposed_change", "rationale",
                     "proposed_by", "status", "approved_by", "approved_at")
STATUSES = ("proposed", "human_approved", "human_rejected")


def _run(data_dir: Path, partition: str, stage: str, run_id: str) -> tuple[Path, dict]:
    from trade_risk_processor.event_reference import run as rn
    d = runs.run_dir(rn.stage_dir(data_dir, partition, stage), run_id)
    if not (d / runs.MANIFEST).exists():
        raise SystemExit(f"{stage} run {run_id} not found")
    m = json.loads((d / runs.MANIFEST).read_text())
    runs.check(d, m)
    return d, m


RISK_REASONS = ("adjudication_or_uncertain_cluster", "model_uncertain_mention", "multi_article_event",
                "several_mentions")


def select(A: pd.DataFrame, M: pd.DataFrame, K: pd.DataFrame, Q: pd.DataFrame, n: int,
           n_random: int = 3, F: pd.DataFrame | None = None) -> list[tuple[str, str]]:
    """[(article_id, reason)]: up to n - n_random high-risk articles, then a reproducible random sample of the rest
    (seeded hash order over every remaining article, zero-mention articles included).
    High-risk order: RISK_REASONS tier, then the number of adjudication rows the article is in (most first), then a
    seeded hash. Diversity: an article is skipped while the reference events of its risk-bearing mentions (the
    mentions that put it in its tier) are all covered by articles already chosen, so one multi-article event cannot
    fill every slot; skipped articles are used only if slots remain. Fewer high-risk articles leave more random
    slots."""
    risk = {a: (t, e) for a, t, e in _tiers(A, M, K, Q, F)}
    h = {a: hashlib.sha256(f"{cfg.LLM['seed']}:{a}".encode()).hexdigest() for a in A["article_id"]}
    art = M.set_index("reference_mention_id")["article_id"]
    n_adj = pd.Series(list(art.reindex(list(Q["mention_a"]) + list(Q["mention_b"])).dropna()),
                      dtype="object").value_counts()
    ev = K.set_index("reference_mention_id")["reference_event_id"]
    events = {a: set(ev.reindex(list(g["reference_mention_id"])).dropna()) for a, g in M.groupby("article_id")}
    risky = sorted((a for a in A["article_id"] if risk[a][0] < len(RISK_REASONS)),
                   key=lambda a: (risk[a][0], -int(n_adj.get(a, 0)), h[a]))
    slots, covered, chosen, skipped = max(n - n_random, 0), set(), [], []
    for a in risky:
        if len(chosen) >= slots:
            break
        if risk[a][1] and risk[a][1] <= covered:
            skipped.append(a)
            continue
        chosen.append((a, RISK_REASONS[risk[a][0]]))
        covered |= events.get(a, set())
    chosen += [(a, RISK_REASONS[risk[a][0]]) for a in skipped[:slots - len(chosen)]]
    taken = {a for a, _ in chosen}
    rand = sorted((a for a in A["article_id"] if a not in taken),
                  key=lambda a: hashlib.sha256(f"random:{cfg.LLM['seed']}:{a}".encode()).hexdigest())
    return chosen + [(a, f"random (seed {cfg.LLM['seed']})") for a in rand[:n - len(chosen)]]


def _tiers(A: pd.DataFrame, M: pd.DataFrame, K: pd.DataFrame, Q: pd.DataFrame, F: pd.DataFrame | None):
    """(article_id, tier, risk events): tier indexes RISK_REASONS (len(RISK_REASONS) = no risk signal); risk events
    are the reference events of the mentions that put the article in that tier."""
    ev = K.set_index("reference_mention_id")["reference_event_id"]
    st = K.set_index("reference_mention_id")["status"]
    art = M.set_index("reference_mention_id")["article_id"]
    multi_ev = {e for e, g in M.assign(ev=M["reference_mention_id"].map(ev)).groupby("ev")
                if g["article_id"].nunique() > 1}
    flagged = {i for i in art.index if st.get(i) != "silver"} | set(Q["mention_a"]) | set(Q["mention_b"])
    unsure = set() if F is None else set(F.loc[F["model_uncertain"].fillna(False).astype(bool),
                                               "reference_mention_id"])
    tests = (lambda i: i in flagged, lambda i: i in unsure, lambda i: ev.get(i) in multi_ev, None)
    for a, g in M.groupby("article_id"):
        mids = list(g["reference_mention_id"])
        for t, test in enumerate(tests):
            hit = mids if test is None and len(mids) >= 2 else [i for i in mids if test and test(i)]
            if hit:
                yield a, t, {ev[i] for i in hit if i in ev.index}
                break
        else:
            yield a, len(RISK_REASONS), set()
    for a in set(A["article_id"]) - set(M["article_id"]):
        yield a, len(RISK_REASONS), set()


def packet(a: inputs.Article, M: pd.DataFrame, F: pd.DataFrame, K: pd.DataFrame, R: pd.DataFrame, Q: pd.DataFrame,
           allM: pd.DataFrame, titles: dict) -> str:
    ev = K.set_index("reference_mention_id")
    lab = {mid: f"M{i + 1}" for i, mid in enumerate(M["reference_mention_id"])}
    flags = F.set_index("reference_mention_id")
    cid = {c: f"C{i}" for i, (c, _, _) in enumerate(a.chunks)}
    out = [f"# Review packet: {a.title}", "",
           f"- article_id: `{a.article_id}` (reconciliation only)",
           f"- source: {a.source_name}; first seen: {a.crawl_time}; page date: {a.publication_date or 'unknown'} "
           f"({a.publication_date_status})", "", "## Text", ""]
    out += [f"[{lb}] {t}" for lb, _, t in inputs.segments(a)]
    out += ["", f"## R1 mentions ({len(M)})", ""]
    if not len(M):
        out.append("No mention (the annotator judged the article to report no in-scope or auxiliary event).")
    for r in M.itertuples():
        f = flags.loc[r.reference_mention_id] if r.reference_mention_id in flags.index else None
        chunks = ", ".join(cid.get(c, c) for c in r.supporting_chunk_ids)
        out += [f"### {lab[r.reference_mention_id]} `{r.reference_mention_id}`",
                f"- description: {r.description}",
                f"- primary: {r.is_primary}; modality: {r.modality}; type: {r.development_type}; actor: "
                f"{r.actor_type}; date: {r.event_date if isinstance(r.event_date, str) and r.event_date else 'none'} ({r.date_status})",
                f"- evidence [{chunks}]: \"{r.evidence_quote}\""]
        if f is not None and (f["model_uncertain"] or f["model_note"]):
            out.append(f"- annotator uncertain: {bool(f['model_uncertain'])}; note: {f['model_note']}")
        if r.reference_mention_id in ev.index:
            e = ev.loc[r.reference_mention_id]
            mates = K[(K["reference_event_id"] == e["reference_event_id"]) &
                      (K["reference_mention_id"] != r.reference_mention_id)]["reference_mention_id"]
            out.append(f"- R2 event `{e['reference_event_id']}` (status {e['status']}), with {len(mates)} other "
                       f"mention(s):")
            for mid in mates:
                o = allM.set_index("reference_mention_id").loc[mid]
                out.append(f"  - `{mid}` ({titles.get(o['article_id'], '')}): {o['description']}")
            rel = R[((R["mention_a"] == r.reference_mention_id) | (R["mention_b"] == r.reference_mention_id))
                    & (R["relation"] != "UNRELATED")]
            if len(rel):
                out.append("- relations other than UNRELATED:")
                for x in rel.itertuples():
                    other = x.mention_b if x.mention_a == r.reference_mention_id else x.mention_a
                    o = allM.set_index("reference_mention_id").loc[other]
                    out.append(f"  - {x.relation} ({x.status}) with `{other}`: {o['description']}  [{x.note}]")
        out.append("")
    q = Q[Q["mention_a"].isin(M["reference_mention_id"]) | Q["mention_b"].isin(M["reference_mention_id"])]
    if len(q):
        out += ["## Adjudication items", ""] + [f"- {x.kind}: `{x.mention_a}` / `{x.mention_b}`: {x.detail}"
                                                 for x in q.itertuples()] + [""]
    out += ["## Review questions", ""] + [f"{i + 1}. {t}" for i, t in enumerate(QUESTIONS)]
    return "\n".join(out) + "\n"


README = """# Reference annotation review packets

Read the guideline (docs/event-protocol/EVENT_IDENTITY_GUIDELINES_v1.1.md) first. For every packet, answer the
review questions. Write each proposed correction as one JSON line in `corrections.proposed.jsonl` in this folder,
with exactly these fields:

{fields}

- target: {targets}; target_id: the article_id, reference_mention_id, reference_event_id, or "mention_a|mention_b"
- issue: {issues}
- proposed_change: what should change (for missing_event: description, type, modality, date, chunk labels, quote)
- proposed_by: "claude-code" (or a reviewer id); status: "proposed"; approved_by and approved_at: null

The silver runs are never edited. Only a human sets status "human_approved" (with approved_by and approved_at);
only approved corrections can give a label human-verified status.
"""


def export(data_dir: Path, r1_run: str, r2_run: str, partition: str = "development", ids: list[str] | None = None,
           n: int = 8, protocol: dict | None = None, n_random: int = 3) -> dict:
    data_dir = Path(data_dir)
    data = inputs.load(data_dir, protocol)
    d1, m1 = _run(data_dir, partition, "r1", r1_run)
    d2, m2 = _run(data_dir, partition, "r2", r2_run)
    if m2["r1_run"]["run_id"] != r1_run:
        raise SystemExit(f"R2 run {r2_run} was built on R1 run {m2['r1_run']['run_id']}, not {r1_run}")
    A = pd.read_parquet(d1 / "reference_articles.parquet")
    M = pd.read_parquet(d1 / "reference_mentions.parquet")
    F = pd.read_parquet(d1 / "mention_flags.parquet")
    K = pd.read_parquet(d2 / "reference_clusters.parquet")
    R = pd.read_parquet(d2 / "reference_relations.parquet")
    Q = pd.read_parquet(d2 / "adjudication_queue.parquet")
    reasons = {a: "explicit" for a in ids} if ids else dict(select(A, M, K, Q, n, n_random, F))
    chosen = sorted(reasons)
    unknown = sorted(set(chosen) - set(A["article_id"]))
    if unknown:
        raise SystemExit(f"not in R1 run {r1_run}: {unknown}")
    export_id = runs.fingerprint({"r1": r1_run, "r2": r2_run, "ids": chosen, "reasons": reasons,
                                  "questions": QUESTIONS})
    out = Path(data_dir) / "events" / "reference_annotation" / "review" / export_id
    if out.exists():
        return {"export_id": export_id, "dir": str(out), "new": False}
    tmp = out.with_name(f".{export_id}.partial")
    tmp.mkdir(parents=True)
    titles = {aid: inputs.article(data, aid).title for aid in set(M["article_id"])}
    for aid in chosen:
        mm = M[M["article_id"] == aid].sort_values("mention_index")
        (tmp / f"packet_{aid}.md").write_text(packet(inputs.article(data, aid), mm, F, K, R, Q, M, titles))
    index = {"export_id": export_id, "created_at": runs.now(), "partition": partition, "articles": chosen,
             "selection": "explicit" if ids else
             f"review.select: up to {n - n_random} high-risk ({', '.join(RISK_REASONS)}), then seeded random; n={n}",
             "selection_reasons": reasons,
             "protocol_run": m1["protocol_run"], "guideline": m1["guideline"],
             "r1_run": {"run_id": r1_run, "manifest_sha256": runs.sha256(d1 / runs.MANIFEST)},
             "r2_run": {"run_id": r2_run, "manifest_sha256": runs.sha256(d2 / runs.MANIFEST)},
             "label_status": "silver", "corrections_file": "corrections.proposed.jsonl"}
    (tmp / "index.json").write_text(json.dumps(index, indent=1))
    (tmp / "README.md").write_text(README.format(fields=", ".join(CORRECTION_FIELDS), targets=" | ".join(TARGETS),
                                                 issues=" | ".join(ISSUES)))
    tmp.rename(out)
    return {"export_id": export_id, "dir": str(out), "new": True, "articles": reasons}


def validate_corrections(path: Path, index: dict) -> list[str]:
    """Problems of a corrections file against its export: fields, enums, targets in the packets, approval rules."""
    errs = []
    if not Path(path).exists():
        return []
    for i, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            c = json.loads(line)
        except json.JSONDecodeError:
            errs.append(f"line {i}: not JSON")
            continue
        if tuple(sorted(c)) != tuple(sorted(CORRECTION_FIELDS)):
            errs.append(f"line {i}: fields must be exactly {CORRECTION_FIELDS}")
            continue
        if c["export_id"] != index["export_id"] or c["article_id"] not in index["articles"]:
            errs.append(f"line {i}: not an article of export {index['export_id']}")
        if c["target"] not in TARGETS or c["issue"] not in ISSUES or c["status"] not in STATUSES:
            errs.append(f"line {i}: target, issue or status not allowed")
        if c["status"] == "human_approved" and not (c["approved_by"] and c["approved_at"]):
            errs.append(f"line {i}: human_approved needs approved_by and approved_at")
        if c["status"] == "proposed" and (c["approved_by"] or c["approved_at"]):
            errs.append(f"line {i}: a proposal carries no approval")
        if c["status"] == "human_approved" and c["approved_by"] in ("claude-code", c["proposed_by"]):
            errs.append(f"line {i}: approval must come from a human other than the proposer")
    return errs
