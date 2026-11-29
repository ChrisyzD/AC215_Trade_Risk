"""The blind reference input: what the future independent reference annotator (Task 2) may see of an article.

Enforced by an allowlist, not by string matching: project() builds the table from named source columns only, and
validate() refuses any table whose columns are not exactly ALLOWED (in order), whose chunk struct has other fields, or
whose column names look like model output, labels or partitions (FORBIDDEN). Content checks then prove the text and
chunks are the pinned full-text run's, byte for byte. leak_scan() is a secondary check only: it looks for long
model-written strings (Gemini mention descriptions, layer-3 summaries) inside the projected text.

Allowed: title, source, crawl time, cleaned full text, deterministic chunks, the page's own date with its trust status.
article_id is kept for reconciliation only and must not be rendered as evidence. Never allowed: Gemini extraction or
clustering output, weak event ids and maps, L2/L3 decisions and l3_* fields, tiers and sample strata, student or
encoder output, human review decisions, partition or split labels, URLs.
"""

import hashlib
import re

import pandas as pd

from trade_risk_processor.event_protocol import contracts, partition

ALLOWED = tuple(contracts.REFERENCE_INPUT.names)
CHUNK_FIELDS = tuple(f.name for f in contracts.CHUNK)
# Column-name patterns that must never reach the annotator, even if a later change adds them by mistake
FORBIDDEN = re.compile(r"(^l[123]_|weak|gold|split|partition|tier|stratum|sample|mention|cluster|review|approv|label|"
                       r"score|predict|encoder|embedding|impact|measure|summary|judg|relevan|model|prompt|event_id|"
                       r"salience|modality|primary|url|quarantine|risk|pilot)", re.I)
LEAK_MIN_CHARS = 30                     # model-written strings shorter than this match ordinary text by chance


def project(A: pd.DataFrame, T: pd.DataFrame, C: pd.DataFrame, ids: list[str]) -> pd.DataFrame:
    """REFERENCE_INPUT rows for ids, sorted by article_id. A: dataset articles (article_id, title, source_name,
    crawl_time); T: text articles (article_id, text, text_sha256, page_date); C: chunks (chunk_id, article_id,
    chunk_index, char_start, char_end, text)."""
    ids = sorted(set(ids))
    a = A.set_index("article_id").loc[ids, ["title", "source_name", "crawl_time"]]
    t = T.set_index("article_id").loc[ids, ["text", "text_sha256", "page_date"]]
    cs = C[C["article_id"].isin(ids)].sort_values(["article_id", "chunk_index"])
    chunks = {k: [{"chunk_id": r.chunk_id, "chunk_index": int(r.chunk_index), "char_start": int(r.char_start),
                   "char_end": int(r.char_end), "text": r.text} for r in g.itertuples()]
              for k, g in cs.groupby("article_id")}
    P = pd.DataFrame({"article_id": ids, "title": a["title"].values, "source_name": a["source_name"].values,
                      "crawl_time": list(a["crawl_time"]),
                      "publication_date": [p if isinstance(p, str) else None for p in t["page_date"]],
                      "text": t["text"].values, "text_sha256": t["text_sha256"].values,
                      "chunks": [chunks.get(i, []) for i in ids]})
    P["publication_date_status"] = partition.date_status(P["publication_date"], P["crawl_time"]).values
    return P[list(ALLOWED)]


def validate(P: pd.DataFrame, T: pd.DataFrame | None = None, C: pd.DataFrame | None = None) -> list[str]:
    """Problems of a reference-input table; empty when it is fit to send. With T and C (the pinned full-text run's
    text articles and chunks) the text and every chunk are checked against the source."""
    errs = []
    cols = tuple(P.columns)
    if cols != ALLOWED:
        errs.append(f"columns {cols} are not exactly the allowlist {ALLOWED}")
    bad = [c for c in cols if FORBIDDEN.search(c) and c not in ALLOWED]
    if bad:
        errs.append(f"forbidden columns: {bad}")
    if "article_id" in P and P["article_id"].duplicated().any():
        errs.append("duplicate article_id")
    for r in P.itertuples():
        if not isinstance(r.text, str) or not r.text:
            errs.append(f"{r.article_id}: no text")
            continue
        if hashlib.sha256(r.text.encode()).hexdigest() != r.text_sha256:
            errs.append(f"{r.article_id}: text_sha256 does not match text")
        ch = list(r.chunks) if r.chunks is not None else []
        if not ch:
            errs.append(f"{r.article_id}: no chunks")
            continue
        for k in ch:
            if tuple(k.keys()) != CHUNK_FIELDS:
                errs.append(f"{r.article_id}: chunk fields {tuple(k.keys())} are not {CHUNK_FIELDS}")
                break
            if r.text[k["char_start"]:k["char_end"]] != k["text"]:
                errs.append(f"{r.article_id}: chunk {k['chunk_id']} is not text[char_start:char_end]")
                break
        idx = [k["chunk_index"] for k in ch]
        if idx != list(range(len(ch))) or ch[0]["char_start"] != 0 or ch[-1]["char_end"] != len(r.text):
            errs.append(f"{r.article_id}: chunks are out of order or do not span the text")
    if T is not None:
        src = T.set_index("article_id")
        for r in P.itertuples():
            if r.article_id not in src.index:
                errs.append(f"{r.article_id}: not in the source full-text run")
            elif src.at[r.article_id, "text"] != r.text or src.at[r.article_id, "text_sha256"] != r.text_sha256:
                errs.append(f"{r.article_id}: text differs from the source full-text run")
    if C is not None:
        src = C.set_index("chunk_id")
        for r in P.itertuples():
            for k in (r.chunks if r.chunks is not None else []):
                if k["chunk_id"] not in src.index or src.at[k["chunk_id"], "text"] != k["text"]:
                    errs.append(f"{r.article_id}: chunk {k['chunk_id']} differs from the source chunks")
                    break
    return errs


def leak_scan(P: pd.DataFrame, strings: dict[str, list[str]]) -> dict[str, list[str]]:
    """Secondary check: {kind: [article_id, ...]} of the articles whose projected title or text contains a string of
    that kind (strings: kind -> model-written strings; only those >= LEAK_MIN_CHARS, whitespace and case normalised).
    Every string of a kind is looked for in every article."""
    def norm(s: str) -> str:
        return " ".join(s.lower().split())
    docs = {r.article_id: norm(f"{r.title}\n{r.text}") for r in P.itertuples()}
    out = {}
    for kind, values in strings.items():
        vals = sorted({norm(v) for v in values if isinstance(v, str) and len(v) >= LEAK_MIN_CHARS})
        out[kind] = sorted(a for a, d in docs.items() if any(v in d for v in vals))
    return out
