"""One extraction run: the selected dataset run's articles -> fetched pages, extracted full text, chunks.

Reads the dataset run selected in config.OUT_DIR/CURRENT.json (Module 2A) and never writes to it. Writes
config.TEXT_OUT_DIR/runs/<run_id>/ with text_articles.parquet (every dataset article, with its status, raw and cleaned
text and quality flags), chunks.parquet (cleaned text of the articles extracted ok) and manifest.json (the dataset run
it read, selection, retry policy, settings, versions, input fingerprint, statistics, output hashes), and selects it in
CURRENT.json (runs.py). A run over the same dataset run, articles, settings and cached pages keeps the selected run.
Pages are fetched only for selected articles, at most config.MAX_SELECTED per run unless allow_large, and never when
offline (the run fails instead if the cache cannot answer).
"""

import logging
import platform
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_data import chunking, cleaning, config, fulltext, schema
from trade_risk_processor.event_data.build import _order

log = logging.getLogger(__name__)
RETRY_POLICIES = ("transient", "failed", "none", "all")


# ---------------------------------------------------------------- dataset and selection


def dataset(dataset_dir: Path) -> tuple[Path, dict, pd.DataFrame]:
    """The selected dataset run (its folder, manifest) and one row per article with what this run needs."""
    cur = runs.current(dataset_dir)
    if cur is None:
        raise SystemExit(f"no dataset run selected in {dataset_dir}: run `event_data.cli build` first")
    d, m = cur
    if not runs.valid(d, m):
        raise SystemExit(f"dataset run {m['run_id']} does not match its manifest")
    A = pd.read_parquet(d / "articles.parquet", columns=["article_id", "url", "title", "source_name"])
    S = pd.read_parquet(d / "splits.parquet", columns=["article_id", "split", "near_dup_group", "split_unit",
                                                        "in_pilot", "pilot_reasons"])
    W = pd.read_parquet(d / "weak_labels.parquet", columns=["article_id", "weak_event_id"])
    D = A.merge(S, on="article_id", validate="1:1").merge(W, on="article_id", validate="1:1")
    return d, m, D


def pilot_subset(P: pd.DataFrame, n: int) -> list[str]:
    """n pilot articles covering every pilot reason and as many source domains as possible: first every member of a
    near-duplicate group with several pilot articles, then round robin over the reasons, each turn the next article
    of that reason (seeded order) from a domain not yet taken, else the next one."""
    picked: list[str] = []
    groups = P.groupby("near_dup_group")["article_id"].apply(lambda s: sorted(s, key=_order))
    for g in sorted(groups[groups.map(len) > 1].index, key=_order):
        picked += [a for a in groups[g] if a not in picked][: max(n - len(picked), 0)]
    reasons = P.assign(r=P["pilot_reasons"].str.split(";")).explode("r")
    queues = {r: sorted(g["article_id"], key=_order) for r, g in reasons.groupby("r")}
    domain = dict(zip(P["article_id"], P["source_name"]))
    while len(picked) < n and any(a not in picked for q in queues.values() for a in q):
        for r in sorted(queues):
            if len(picked) >= n:
                break
            left = [a for a in queues[r] if a not in picked]
            if not left:
                continue
            taken = {domain[a] for a in picked}
            picked.append(next((a for a in left if domain[a] not in taken), left[0]))
    return picked


def select(D: pd.DataFrame, mode: str, limit: int | None, ids: list[str] | None) -> tuple[list[str], str]:
    if mode == "pilot":
        P = D[D["in_pilot"]]
        if limit is None or limit >= len(P):
            return sorted(P["article_id"], key=_order), "every pilot article"
        return pilot_subset(P, limit), (f"pilot_subset({limit}): near-duplicate groups, then reasons round robin "
                                        "preferring new source domains")
    if mode == "ids":
        unknown = sorted(set(ids or []) - set(D["article_id"]))
        if not ids or unknown:
            raise SystemExit(f"--ids: none given or not in the dataset run: {unknown[:5]}")
        return list(dict.fromkeys(ids)), "explicit article ids"
    raise SystemExit(f"unknown selection {mode!r}")


# ---------------------------------------------------------------- fetch, extract, chunk


def resolve(sel: pd.DataFrame, cache: fulltext.Cache, fetcher_factory, policy: str) -> dict:
    """article_id -> (fetch record, page bytes or None, from_cache). Fetches what the cache cannot answer under the
    retry policy; caches every new record and page."""
    out, todo = {}, []
    for aid, url in zip(sel["article_id"], sel["url"]):
        rec = cache.record(aid)
        if fulltext.reuse(rec, policy) and rec.get("url") == url:
            body = cache.html(aid, rec["html_sha256"]) if rec["fetch_status"] == "fetched" else None
            if rec["fetch_status"] != "fetched" or body is not None:
                out[aid] = (rec, body, True)
                continue
        todo.append((aid, url))
    if todo:
        fetcher = fetcher_factory()
        log.info("fetching %d pages (%d from cache)", len(todo), len(out))
        for aid, (rec, body) in fetcher.fetch_many(todo).items():
            rec = rec | {"article_id": aid}
            if body is not None:
                cache.put_html(aid, body)
            cache.put_record(aid, rec)
            out[aid] = (rec, body, False)
    return out


def extract_config_fp(version: str) -> str:
    keys = ("extractor", "include_comments", "include_tables", "favor_precision")
    return runs.fingerprint({**{k: config.EXTRACT[k] for k in keys}, "version": version})


def chunk_config_fp() -> str:
    return runs.fingerprint(config.CHUNK)


def clean_config_fp() -> str:
    return runs.fingerprint({"clean": config.CLEAN, "quality": config.QUALITY})


def article_rows(D: pd.DataFrame, chosen: set, got: dict, cache: fulltext.Cache) -> tuple[pd.DataFrame, list]:
    """One row per dataset article (schema.TEXT_ARTICLES, without n_chunks), and the chunks of the ok ones."""
    version = fulltext.extractor_version() if any(r["fetch_status"] == "fetched" for r, _, _ in got.values()) \
        else None
    efp = extract_config_fp(version) if version else None
    cfp, clfp = chunk_config_fp(), clean_config_fp()
    rows, chunks = [], []
    for r in D.itertuples(index=False):
        row = {c: None for c in schema.TEXT_ARTICLES.names}
        row.update(article_id=r.article_id, selected=r.article_id in chosen, url=r.url, split=r.split,
                   extraction_status="not_attempted")
        if r.article_id in got:
            rec, body, hit = got[r.article_id]
            row.update({k: rec.get(k) for k in ("http_status", "final_url", "content_type", "robots", "attempts",
                                               "html_sha256", "html_bytes", "error", "transient")},
                       fetched_at=pd.Timestamp(rec["fetched_at"]) if rec.get("fetched_at") else None,
                       from_cache=hit, extraction_status=rec["fetch_status"])
            if rec["fetch_status"] == "fetched":
                ext = cache.extraction(r.article_id, efp, rec["html_sha256"])
                if ext is None:
                    ext = fulltext.extract(body, rec["final_url"] or r.url, config.EXTRACT) | {
                        "html_sha256": rec["html_sha256"], "extractor": version}
                    cache.put_extraction(r.article_id, efp, ext)
                raw = ext["text"]
                cl = cleaning.clean(raw, r.title, ext["page_title"], config.CLEAN) if raw else None
                text = cl["text"] if cl else None
                j = fulltext.judge(text, ext["page_title"], r.title, config.EXTRACT)
                q = cleaning.quality(raw, cl, body, j["extraction_status"], config.QUALITY)
                row.update(j, **q, extractor=version, extract_config=efp, page_title=ext["page_title"],
                           page_date=ext["page_date"], raw_text=raw,
                           raw_text_sha256=fulltext.text_sha(raw) if raw else None,
                           extracted_words=len(raw.split()) if raw else 0, extracted_chars=len(raw) if raw else 0,
                           boilerplate_markers=cleaning.markers(raw), removed_lines=cl["removed"] if cl else None,
                           clean_config=clfp if cl else None, text=text,
                           text_source="html_extract" if text else None,
                           text_sha256=fulltext.text_sha(text) if text else None,
                           n_paragraphs=chunking.n_paragraphs(text) if text else None)
                if j["extraction_status"] == "ok":
                    cs = chunking.chunk(text, config.CHUNK["target_tokens"], config.CHUNK["overlap_tokens"],
                                        config.CHUNK["min_tail_tokens"])
                    for c in cs:
                        chunks.append(c | {"chunk_id": f"{r.article_id}:{c['chunk_index']:03d}",
                                           "article_id": r.article_id, "n_chunks": len(cs),
                                           "text_sha256": fulltext.text_sha(c["text"]), "chunk_config": cfp})
                    row["n_chunks"] = len(cs)
        rows.append(row)
    T = pd.DataFrame(rows, columns=schema.TEXT_ARTICLES.names)
    T["fetched_at"] = pd.to_datetime(T["fetched_at"], utc=True).astype("datetime64[us, UTC]")
    for c in ("http_status", "attempts"):
        T[c] = T[c].astype("Int16")
    for c in ("html_bytes", "extracted_chars", "extracted_words", "clean_chars", "clean_words", "n_paragraphs",
              "n_chunks"):
        T[c] = T[c].astype("Int32")
    for c in ("transient", "from_cache", "short_text", "partial_text", "boilerplate_suspected"):
        T[c] = T[c].astype("boolean")
    T["title_overlap"] = T["title_overlap"].astype("Float64")
    return T, chunks


# ---------------------------------------------------------------- statistics


def _shingles(text: str, k: int) -> set:
    w = text.lower().split()
    return {" ".join(w[i:i + k]) for i in range(max(len(w) - k + 1, 1))}


def duplicates(T: pd.DataFrame, D: pd.DataFrame) -> list[dict]:
    """Pairs of extracted texts that are identical, share >= DUP_JACCARD of their word shingles, or where >=
    DUP_CONTAINMENT of the shorter text's shingles are in the other; with their partitions, near-duplicate groups and
    weak events. Reported only: partitions are never changed here."""
    X = T[T["text"].notna()].merge(D[["article_id", "near_dup_group", "weak_event_id"]], on="article_id")
    sh = [_shingles(t, config.DUP_SHINGLE) for t in X["text"]]
    out = []
    for i in range(len(X)):
        for j in range(i + 1, len(X)):
            common = len(sh[i] & sh[j])
            jac, cont = common / len(sh[i] | sh[j]), common / min(len(sh[i]), len(sh[j]))
            if jac >= config.DUP_JACCARD or cont >= config.DUP_CONTAINMENT or \
                    X["text_sha256"].iat[i] == X["text_sha256"].iat[j]:
                a, b = X.iloc[i], X.iloc[j]
                out.append({"a": a["article_id"], "b": b["article_id"], "jaccard": round(jac, 3),
                            "containment": round(cont, 3),
                            "identical": a["text_sha256"] == b["text_sha256"], "split_a": a["split"],
                            "split_b": b["split"], "cross_split": a["split"] != b["split"],
                            "same_near_dup_group": a["near_dup_group"] == b["near_dup_group"],
                            "same_weak_event": a["weak_event_id"] == b["weak_event_id"]})
    return out


def _q(s: pd.Series) -> dict:
    s = s.dropna().astype(float)
    return {k: float(s.quantile(q)) for k, q in (("min", 0), ("p25", .25), ("median", .5), ("p75", .75),
                                                  ("max", 1))} if len(s) else {}


def _cleaning(X: pd.DataFrame) -> dict:
    """Lines and words cleaning removed, by rule, over the articles with text."""
    lines, words = Counter(), Counter()
    for raw, removed in zip(X["raw_text"], X["removed_lines"]):
        rl = raw.split("\n")
        for r in removed:
            lines[r["rule"]] += 1
            words[r["rule"]] += len(rl[r["line"]].split())
    return {"articles": len(X), "articles_changed": int((X["removed_lines"].map(len) > 0).sum()),
            "raw_words": int(X["extracted_words"].sum()), "clean_words": int(X["clean_words"].sum()),
            "lines_removed": dict(sorted(lines.items())), "words_removed": dict(sorted(words.items()))}


def stats(T: pd.DataFrame, C: pd.DataFrame, D: pd.DataFrame, requests: int, dups: list) -> dict:
    sel = T[T["selected"]].merge(D[["article_id", "source_name", "title"]], on="article_id")
    ok = sel[sel["extraction_status"] == "ok"]
    fail = sel[sel["extraction_status"] != "ok"]
    return {
        "selected": len(sel), "ok": len(ok), "success_rate": round(len(ok) / len(sel), 4) if len(sel) else None,
        "status": {k: int(v) for k, v in sel["extraction_status"].value_counts().items()},
        "transient_failures": int(fail["transient"].fillna(False).sum()),
        "http_status": {str(k): int(v) for k, v in sel["http_status"].value_counts().items()},
        "failures_by_domain": {r.source_name: f"{r.extraction_status} (http {r.http_status})"
                               for r in fail.itertuples()},
        "from_cache": int(sel["from_cache"].fillna(False).sum()), "http_requests": requests,
        "robots": {k: int(v) for k, v in sel["robots"].value_counts().items()},
        "redirected_to_other_host": int(sum(urlsplit(a).netloc != urlsplit(b).netloc for a, b in
                                            zip(sel["url"], sel["final_url"]) if isinstance(b, str))),
        "ok_words": _q(ok["clean_words"]), "ok_raw_words": _q(ok["extracted_words"]), "ok_chars": _q(ok["clean_chars"]),
        "ok_paragraphs": _q(ok["n_paragraphs"]),
        "chunks": len(C), "chunks_per_article": _q(ok["n_chunks"]),
        "chunks_per_article_hist": {str(k): int(v) for k, v in ok["n_chunks"].value_counts().sort_index().items()},
        "chunk_tokens": _q(C["n_tokens"]) if len(C) else {},
        "title_check": {k: int(v) for k, v in sel["title_check"].value_counts().items()},
        "title_not_matching": [{"article_id": r.article_id, "status": r.extraction_status,
                                "overlap": r.title_overlap, "headline": r.title, "page_title": r.page_title}
                               for r in sel[sel["title_check"].isin(["weak", "mismatch"])].itertuples()],
        "boilerplate_markers": dict(Counter(m for ms in ok["boilerplate_markers"].dropna() for m in ms)),
        "articles_with_boilerplate_markers": int(ok["boilerplate_markers"].map(
            lambda m: m is not None and len(m) > 0).sum()),
        "cleaning": _cleaning(sel[sel["raw_text"].notna()]),
        "quality": {"short_text": int(ok["short_text"].sum()), "partial_text": int(ok["partial_text"].sum()),
                    "boilerplate_suspected": int(ok["boilerplate_suspected"].sum()),
                    "flagged": {r.article_id: list(r.quality_notes) for r in ok.itertuples()
                                if r.short_text or r.partial_text or r.boilerplate_suspected}},
        "text_duplicate_pairs": dups,
        "cross_split_text_duplicates": sum(p["cross_split"] for p in dups),
        "text_duplicates_outside_near_dup_groups": sum(not p["same_near_dup_group"] for p in dups),
    }


# ---------------------------------------------------------------- run


def versions() -> dict:
    import httpx
    import lxml
    import trafilatura

    return {"trafilatura": trafilatura.__version__, "httpx": httpx.__version__, "lxml": lxml.__version__,
            "python": platform.python_version()}


def run(mode: str = "pilot", limit: int | None = None, ids: list[str] | None = None, retry: str = "transient",
        allow_large: bool = False, dataset_dir: Path | None = None, out_dir: Path | None = None,
        cache_dir: Path | None = None, fetcher_factory=None, offline: bool = False) -> dict:
    """Build an extraction run and select it, or keep the selected one when nothing it depends on changed. offline:
    no HTTP request at all; fails if a selected article needs one under the retry policy."""
    if retry not in RETRY_POLICIES:
        raise SystemExit(f"retry policy must be one of {RETRY_POLICIES}")
    dataset_dir = Path(dataset_dir or config.OUT_DIR)
    out_dir, cache = Path(out_dir or config.TEXT_OUT_DIR), fulltext.Cache(cache_dir or config.TEXT_CACHE_DIR)
    dd, dm, D = dataset(dataset_dir)
    chosen, rule = select(D, mode, limit, ids)
    if len(chosen) > config.MAX_SELECTED and not allow_large:
        raise SystemExit(f"{len(chosen)} articles selected, more than {config.MAX_SELECTED}: pass allow_large")
    made = []

    def factory():
        if offline:
            raise SystemExit("offline: some selected articles are not in the cache under this retry policy "
                             "(try --retry none, or run without --offline)")
        f = (fetcher_factory or (lambda: fulltext.Fetcher(config.FETCH)))()
        made.append(f)
        return f

    got = resolve(D[D["article_id"].isin(chosen)], cache, factory, retry)
    T, chunk_list = article_rows(D, set(chosen), got, cache)
    C = pd.DataFrame(chunk_list, columns=schema.CHUNKS.names)
    for c in ("chunk_index", "n_chunks", "char_start", "char_end", "token_start", "token_end", "n_tokens",
              "overlap_tokens", "paragraph_start", "paragraph_end"):
        C[c] = C[c].astype("int32")
    C = C.sort_values(["article_id", "chunk_index"], kind="stable").reset_index(drop=True)

    link = {"dir": str(dataset_dir), "run_id": dm["run_id"], "manifest_sha256": runs.sha256(dd / runs.MANIFEST),
            "articles_sha256": dm["outputs"]["articles.parquet"]["sha256"],
            "splits_sha256": dm["outputs"]["splits.parquet"]["sha256"]}
    settings = {"fetch": config.FETCH, "extract": config.EXTRACT, "clean": config.CLEAN, "quality": config.QUALITY,
                "chunk": config.CHUNK,
                "dup": {"shingle": config.DUP_SHINGLE, "jaccard": config.DUP_JACCARD,
                        "containment": config.DUP_CONTAINMENT}}
    pages = sorted((a, r["fetch_status"], r["html_sha256"]) for a, (r, _, _) in got.items())
    fp = runs.fingerprint({"dataset_run": link, "selection": chosen, "settings": settings, "pages": pages,
                           "extract_config": T["extract_config"].dropna().unique().tolist(),
                           "clean_config": clean_config_fp(), "chunk_config": chunk_config_fp(),
                           "dataset_version": config.VERSION})
    cur = runs.current(out_dir)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        log.info("same dataset run, selection, settings and pages as run %s; it stays selected", cur[1]["run_id"])
        return cur[1] | {"kept": True, "http_requests": sum(f.requests for f in made)}

    requests = sum(f.requests for f in made)
    st = stats(T, C, D, requests, duplicates(T, D))
    run_id = runs.new_run_id()
    tmp = runs.begin(out_dir, run_id)
    try:
        tables = {"text_articles.parquet": (T, schema.TEXT_ARTICLES), "chunks.parquet": (C, schema.CHUNKS)}
        for name, (df, sch) in tables.items():
            pq.write_table(schema.table(df, sch), tmp / name, compression="zstd")
        manifest = {
            "dataset": f"{config.DATASET}_fulltext", "version": config.VERSION, "run_id": run_id,
            "created_at": runs.now(), "code_version": proc.CODE_VERSION, "dataset_run": link,
            "selection": {"mode": mode, "limit": limit, "rule": rule, "article_ids": chosen},
            "retry_policy": retry, "offline": offline, "settings": settings,
            "extract_config": T["extract_config"].dropna().unique().tolist(), "clean_config": clean_config_fp(),
            "chunk_config": chunk_config_fp(),
            "versions": versions(), "cache_dir": str(cache.root), "input_fingerprint": fp, "stats": st,
            "outputs": {n: {"rows": len(df), "sha256": runs.sha256(tmp / n)} for n, (df, _) in tables.items()},
        }
        runs.publish(out_dir, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    log.info("run %s: %d selected, %d ok, %d chunks", run_id, st["selected"], st["ok"], st["chunks"])
    return manifest | {"kept": False, "http_requests": requests}
