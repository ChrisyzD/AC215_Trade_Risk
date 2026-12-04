"""Layer 3 output as event-extraction input: an input run (inputs.py: the selected layer-3 run's articles with their
full text, policy-input-v1 or event-input-v1) -> a dataset run and a full-text run in the formats extractrun reads, so
the extraction code runs on them unchanged.

Reads <DATA_DIR>/events/<policy_input|event_input>/<day>/ (its selected run, never written) and writes, under
<l3_policy|l3_event>/<day>/ (INPUTS):
  dataset/   runs/<run_id>/ articles.parquet (schema.ARTICLES; sample_stratum = the input tier),
             weak_labels.parquet (article_id and null label fields: this input has no labels; extractrun's leak check
             reads it), l3_context.parquet (layer-3 article-level fields as l3_*, layer-2 scores as l2_*, the tier,
             lineage and text hashes, the gold split of articles that are also in the gold dataset; with
             event-input-v1 also the disruption fields and scope, the extractor the article is routed to)
  fulltext/  runs/<run_id>/ text_articles.parquet (schema.TEXT_ARTICLES) and chunks.parquet (schema.CHUNKS), from the
             policy input's stored text through the same cleaning, judging, quality and chunking as textrun; nothing
             is fetched. split = the tier.
Both are immutable runs selected in CURRENT.json (runs.py); the full-text run names its dataset run, as extractrun
requires. The gold dataset (config.OUT_DIR) is only read, to flag overlaps: held-out gold articles must not be used
for prompt work. Layer 3's article-level fields are context, never a substitute for the extraction's mentions.
A policy-input-v1 run gives the same dataset and full-text runs as before the move (l3-input-v1, l3_policy).

The text is layer 3's fetch-log text (trafilatura, up to STORE_MAX_CHARS characters), put in one-paragraph-per-line layout
(layout: edge whitespace and blank lines removed, words unchanged) before cleaning. Without
the page's HTML or title, the paywall-markup signal and the page-title check are not available; a text cut at
STORE_MAX_CHARS is marked partial_text (store_cap_truncated) and so not eligible.
"""

import hashlib
import logging
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_event_extractor import build, chunking, cleaning, config, extractrun, fulltext, runs, schema
from trade_risk_event_extractor.build import _order

log = logging.getLogger(__name__)

VERSION = "l3-input-v1"
POLICY_INPUT_DIR = config.DATA_DIR / "events" / "policy_input"
ROOT = config.DATA_DIR / "events" / "l3_policy"          # <day>/dataset, <day>/fulltext, <day>/llm_extraction
# input version -> where its runs are, where this module writes, the dataset name and version it writes under
INPUTS = {
    "policy-input-v1": {"input_dir": POLICY_INPUT_DIR, "root": ROOT, "dataset": "l3_policy", "version": VERSION,
                        "stratum": "policy-input tier", "weight": "C: rescue pool / sample; A, B: 1"},
    "event-input-v1": {"input_dir": config.DATA_DIR / "events" / "event_input",
                       "root": config.DATA_DIR / "events" / "l3_event", "dataset": "l3_event", "version": "l3-input-v2",
                       "stratum": "event-input tier", "weight": "1 for every tier"},
}
TIERS = ("A_core", "B_adjacent", "C_rescue_audit", "D_core", "E_adjacent")
STORE_MAX_CHARS = config.STORE_MAX_CHARS               # layer 3's fetch-log cap
TEXT_SOURCE = "layer3_fetch_log"
GOLD_UNREADABLE = ("heldout_eval", "human_annotation")
L3_FIELDS = ("label", "category", "summary", "measure_name", "instrument", "direction", "stage", "evidence",
             "products", "hs_codes", "effective_date", "implementers", "affected", "more_measures", "sectors",
             "borderline_type", "note", "disruption_type", "disruption_countries", "place", "chokepoint",
             "disruption_status")                        # the disruption fields: event-input-v1 only
# Pilot: per tier, quotas over a sub-field, filled round robin over a spread field in the seeded order, preferring
# source domains not yet taken
PILOT = {"A_core": {"n": 20, "by": "l3_more_measures", "quota": {True: 10, False: 10}, "spread": "l3_instrument"},
         "B_adjacent": {"n": 10, "by": "l3_borderline_type",
                        "quota": {"commentary_no_measure": 5, "summit_visit_investment_no_measure": 5},
                        "spread": "source_name"},
         "C_rescue_audit": {"n": 10, "by": None, "quota": {}, "spread": "source_name"}}
# The disruption extractor's pilot (event-input-v1): disruption articles by type and source, and a few policy articles
# to see what the disruption extractor finds in them. prefer: ids to take first (pilot(prefer=...)).
PILOT_DISRUPTION = {"D_core": {"n": 25, "by": None, "quota": {}, "spread": "l3_disruption_type"},
                    "E_adjacent": {"n": 10, "by": None, "quota": {}, "spread": "source_name"},
                    "A_core": {"n": 5, "by": None, "quota": {}, "spread": "l3_instrument"}}


def dirs(day: str, root: Path | None = None, input_version: str = "policy-input-v1") -> dict[str, Path]:
    r = Path(root or INPUTS[input_version]["root"]) / day
    return {"dataset": r / "dataset", "text": r / "fulltext", "llm": r / "llm_extraction",
            "llm_disruption": r / "llm_extraction_disruption"}


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ---------------------------------------------------------------- inputs


def policy_input(day: str, policy_dir: Path | None = None) -> tuple[Path, dict, pd.DataFrame]:
    """The selected input run of the day in policy_dir (default: the policy input), checked: outputs match the
    manifest, known tiers, unique records, every text present with the SHA-256 the builder recorded and matching the
    text layer 3 judged."""
    d = Path(policy_dir or POLICY_INPUT_DIR) / day
    cur = runs.current(d)
    if cur is None:
        raise SystemExit(f"no input run selected in {d}")
    rd, m = cur
    runs.check(rd, m)
    PI = pd.read_parquet(rd / "input.parquet")
    problems = []
    if set(PI["tier"]) - set(TIERS):
        problems.append(f"unknown tiers {sorted(set(PI['tier']) - set(TIERS))}")
    if PI["GKGRECORDID"].duplicated().any():
        problems.append("duplicate GKGRECORDID")
    bad = [r.GKGRECORDID for r in PI.itertuples() if not isinstance(r.text, str) or not r.text
           or sha(r.text) != r.text_sha256_full]
    if bad:
        problems.append(f"{len(bad)} texts missing or not matching text_sha256_full: {bad[:5]}")
    if not PI["text_matches_judged"].fillna(False).astype(bool).all():
        problems.append("texts not matching what layer 3 judged")
    if problems:
        raise SystemExit(f"input run {m['run_id']}: " + "; ".join(problems))
    return rd, m, PI


def gold_splits(gold_dir: Path | None = None) -> tuple[pd.DataFrame, dict]:
    """article_id, gkg_record_id, gold split and pilot flag of the selected gold dataset run, if there is one."""
    cur = runs.current(Path(gold_dir or config.OUT_DIR))
    if cur is None:
        return pd.DataFrame(columns=["article_id", "gkg_record_id", "gold_split", "gold_in_pilot"]), {}
    d, m = cur
    A = pd.read_parquet(d / "articles.parquet", columns=["article_id", "gkg_record_id"])
    S = pd.read_parquet(d / "splits.parquet", columns=["article_id", "split", "in_pilot"])
    G = A.merge(S, on="article_id").rename(columns={"split": "gold_split", "in_pilot": "gold_in_pilot"})
    return G, {"run_id": m["run_id"], "manifest_sha256": runs.sha256(d / runs.MANIFEST)}


# ---------------------------------------------------------------- tables


def week_start(day: str) -> str:
    t = pd.Timestamp(day)
    return (t - pd.Timedelta(days=t.weekday())).strftime("%Y%m%d")


def tables(day: str, prd: Path, pm: dict, PI: pd.DataFrame, G: pd.DataFrame) -> dict:
    """articles, weak_labels, l3_context, text_articles, chunks and the exclusions, from the policy input."""
    PI = PI.copy()
    PI["article_id"] = PI["url"].map(build.article_id)
    PI["_rank"] = PI["tier"].map({t: i for i, t in enumerate(TIERS)})
    PI = PI.sort_values(["_rank", "GKGRECORDID"], kind="stable")
    dup = PI["article_id"].duplicated()
    excluded = [{"GKGRECORDID": r.GKGRECORDID, "tier": r.tier, "stage": "mapping", "reason": "duplicate_url",
                 "article_id": r.article_id} for r in PI[dup].itertuples()]
    PI = PI[~dup].drop(columns="_rank").reset_index(drop=True)

    # gold overlap, by article id (the same sha1(url) scheme) or by GKG record id
    by_id = G.set_index("article_id")[["gold_split", "gold_in_pilot"]] if len(G) else None
    by_gkg = G.dropna(subset=["gkg_record_id"]).drop_duplicates("gkg_record_id").set_index("gkg_record_id")[
        ["gold_split", "gold_in_pilot"]] if len(G) else None

    def gold(r, col):
        for idx, key in ((by_id, r.article_id), (by_gkg, r.GKGRECORDID)):
            if idx is not None and key in idx.index:
                return idx.at[key, col]
        return None
    PI["gold_split"] = [gold(r, "gold_split") for r in PI.itertuples()]
    PI["gold_in_pilot"] = [gold(r, "gold_in_pilot") for r in PI.itertuples()]

    pool = pm["counts"].get("rescue_pool") or 0
    n_c = int((PI["tier"] == "C_rescue_audit").sum())
    folder = INPUTS.get(pm.get("version"), INPUTS["policy-input-v1"])["input_dir"].name
    source = f"{folder}/{day}/runs/{pm['run_id']}/input.parquet"
    A = pd.DataFrame({
        "article_id": PI["article_id"], "dataset_version": VERSION, "source_file": source,
        "source_record_id": PI["GKGRECORDID"], "gkg_record_id": PI["GKGRECORDID"], "week_start": week_start(day),
        "title": PI["title"], "url": PI["url"], "source_name": PI["SourceCommonName"].fillna(""),
        "crawl_time": pd.to_datetime(PI["crawl_time"], utc=True).astype("datetime64[us, UTC]"),
        "pub_time": pd.Series(pd.NaT, index=PI.index, dtype="datetime64[us, UTC]"), "n_copies": None, "sample_stratum": PI["tier"],
        "sample_weight": [pool / n_c if t == "C_rescue_audit" and n_c else 1.0 for t in PI["tier"]],
        "text": None, "text_source": None, "extraction_status": "not_attempted", "html_http_status": None,
        "html_fetched_at": pd.Series(pd.NaT, index=PI.index, dtype="datetime64[us, UTC]"), "extractor": None, "gkg_join_status": "not_joined", "locations": None,
        "country_codes": None, "persons": None, "organizations": None, "themes": None})
    A["n_copies"] = A["n_copies"].astype("Int32")
    A["html_http_status"] = A["html_http_status"].astype("Int16")

    W = pd.DataFrame({"article_id": PI["article_id"], "weak_event_id": None, "weak_event_title": None,
                      "label_note": None}).astype({c: "string" for c in ("weak_event_id", "weak_event_title",
                                                                         "label_note")})

    l3 = {f"l3_{c}": PI[f"l3_{c}"] if f"l3_{c}" in PI else PI[c] for c in L3_FIELDS if f"l3_{c}" in PI or c in PI}
    scope = {"scope": PI["scope"]} if "scope" in PI else {}       # event-input-v1: the extractor it is routed to
    X = pd.DataFrame({"article_id": PI["article_id"], "gkg_record_id": PI["GKGRECORDID"], "tier": PI["tier"], **scope,
                      "url": PI["url"], "final_url": PI["final_url"], "source_name": PI["SourceCommonName"],
                      "pub_date": PI["pub_date"], "available_at": PI["available_at"], **l3,
                      **{c: PI[c] for c in PI.columns if c.startswith("l2_")},
                      "text_sha256_full": PI["text_sha256_full"], "text_chars_full": PI["text_chars_full"],
                      "sent_sha256": PI["sent_sha256"], "text_matches_judged": PI["text_matches_judged"],
                      "store_cap_truncated": PI["text_chars_full"] >= STORE_MAX_CHARS,
                      "gold_split": PI["gold_split"], "gold_in_pilot": PI["gold_in_pilot"],
                      "policy_input_run": pm["run_id"]})

    T, chunks = text_rows(PI)
    return {"articles": A, "weak_labels": W, "l3_context": X, "text_articles": T, "chunks": chunks,
            "excluded": excluded}


def layout(text: str) -> str:
    """Layer 3's stored text in the layout cleaning and chunking expect (textrun's extractor output): one paragraph per
    line, no edge whitespace, no blank lines. Only whitespace changes: the words are the same, in order (checked);
    the original text keeps its SHA-256 in l3_context (text_sha256_full)."""
    out = "\n".join(ln.strip() for ln in text.split("\n") if ln.strip())
    if out.split() != text.split():
        raise ValueError("layout changed the words")
    return out


def text_rows(PI: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """TEXT_ARTICLES rows and CHUNKS from the stored texts, through textrun's cleaning, judging, quality and
    chunking (fulltext.judge, cleaning.clean / quality / markers, chunking.chunk), without HTML."""
    clfp = runs.fingerprint({"clean": config.CLEAN, "quality": config.QUALITY})
    cfp = runs.fingerprint(config.CHUNK)
    rows, chunks = [], []
    for r in PI.itertuples(index=False):
        raw = layout(r.text)
        cl = cleaning.clean(raw, r.title, None, config.CLEAN)
        text = cl["text"]
        j = fulltext.judge(text, None, r.title, config.EXTRACT)
        q = cleaning.quality(raw, cl, None, j["extraction_status"], config.QUALITY)
        if len(r.text) >= STORE_MAX_CHARS:                 # cut by layer 3's store cap: only part of the page
            q["partial_text"] = True
            q["quality_notes"] = [*(q["quality_notes"] or []), "store_cap_truncated"]
        row = {c: None for c in schema.TEXT_ARTICLES.names}
        row.update(j, **q, article_id=r.article_id, selected=True, url=r.url, split=r.tier, final_url=r.final_url,
                   extractor=TEXT_SOURCE, page_date=r.pub_date if isinstance(r.pub_date, str) else None,
                   raw_text=raw, raw_text_sha256=fulltext.text_sha(raw), extracted_chars=len(raw),
                   extracted_words=len(raw.split()), boilerplate_markers=cleaning.markers(raw),
                   removed_lines=cl["removed"], clean_config=clfp, text=text,
                   text_source=TEXT_SOURCE if text else None, text_sha256=fulltext.text_sha(text) if text else None,
                   n_paragraphs=chunking.n_paragraphs(text) if text else None)
        if j["extraction_status"] == "ok":
            cs = chunking.chunk(text, config.CHUNK["target_tokens"], config.CHUNK["overlap_tokens"],
                                config.CHUNK["min_tail_tokens"])
            for c in cs:
                chunks.append(c | {"chunk_id": f"{r.article_id}:{c['chunk_index']:03d}", "article_id": r.article_id,
                                   "n_chunks": len(cs), "text_sha256": fulltext.text_sha(c["text"]),
                                   "chunk_config": cfp})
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
    C = pd.DataFrame(chunks, columns=schema.CHUNKS.names)
    for c in ("chunk_index", "n_chunks", "char_start", "char_end", "token_start", "token_end", "n_tokens",
              "overlap_tokens", "paragraph_start", "paragraph_end"):
        C[c] = C[c].astype("int32")
    return T, C.sort_values(["article_id", "chunk_index"], kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------- runs


def _publish(out: Path, manifest: dict, frames: dict) -> dict:
    """A new run with these parquet outputs (schema-checked where the frame has a schema), selected."""
    run_id = runs.new_run_id()
    tmp = runs.begin(out, run_id)
    try:
        for name, (df, sch) in frames.items():
            if sch is None:
                df.to_parquet(tmp / name, index=False, compression="zstd")
            else:
                pq.write_table(schema.table(df, sch), tmp / name, compression="zstd")
        manifest = {"run_id": run_id, "created_at": runs.now(), "code_version": config.CODE_VERSION, **manifest,
                    "outputs": {n: {"rows": len(df), "sha256": runs.sha256(tmp / n)} for n, (df, _) in frames.items()}}
        runs.publish(out, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest


def _keep(out: Path, fp: str) -> dict | None:
    cur = runs.current(out)
    return cur[1] if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur) else None


def make(day: str, policy_dir: Path | None = None, root: Path | None = None, gold_dir: Path | None = None,
         input_version: str = "policy-input-v1") -> dict:
    """Build (or keep) the day's dataset run and full-text run from its input run of input_version (INPUTS; policy_dir
    and root override its folders). Returns both manifests and whether each was kept."""
    spec = INPUTS[input_version]
    policy_dir = Path(policy_dir or spec["input_dir"])
    prd, pm, PI = policy_input(day, policy_dir)
    if pm.get("version") != input_version:
        raise SystemExit(f"input run {pm['run_id']} is {pm.get('version')}, not {input_version}")
    G, gold_link = gold_splits(gold_dir)
    t = tables(day, prd, pm, PI, G)
    out = dirs(day, root, input_version)
    plink = {"dir": str(policy_dir / day), "run_id": pm["run_id"],
             "version": pm.get("version"), "manifest_sha256": runs.sha256(prd / runs.MANIFEST),
             "input_sha256": pm["outputs"]["input.parquet"]["sha256"]}
    upstream = {k: pm[k] for k in ("layer3", "layer2", "layer1") if k in pm}
    X, T, C = t["l3_context"], t["text_articles"], t["chunks"]
    status = T.merge(X[["article_id", "tier"]], on="article_id")
    el = extractrun.eligibility(status)
    status["eligibility"] = el.values
    counts = {
        "input_rows": len(PI), "articles": len(t["articles"]), "excluded_at_mapping": t["excluded"],
        "by_tier": {k: int(v) for k, v in X["tier"].value_counts().items()},
        "extraction_status": {f"{a}|{b}": int(v) for (a, b), v in
                              status.groupby(["tier", "extraction_status"]).size().items()},
        "eligibility": {f"{a}|{b}": int(v) for (a, b), v in status.groupby(["tier", "eligibility"]).size().items()},
        "store_cap_truncated": int(X["store_cap_truncated"].sum()),
        "gold_overlap": {str(k): int(v) for k, v in X["gold_split"].value_counts(dropna=True).items()},
        "chunks": len(C)}
    dfp = runs.fingerprint({"policy_input": plink, "version": spec["version"], "gold": gold_link})
    dm = _keep(out["dataset"], dfp)
    kept_d = dm is not None
    if dm is None:
        dm = _publish(out["dataset"], {
            "dataset": spec["dataset"], "version": spec["version"], "day": day, "policy_input_run": plink,
            "upstream": upstream,
            "gold_dataset_run": gold_link, "gold_unreadable_splits": list(GOLD_UNREADABLE),
            "rules": {"article_id": "build.article_id(url) = sha1(url)[:16], as the gold dataset",
                      "sample_stratum": spec["stratum"], "sample_weight": spec["weight"],
                      "weak_labels": "none: all label fields null", "l3_fields": "article-level context only"},
            "input_fingerprint": dfp, "counts": counts},
            {"articles.parquet": (t["articles"], schema.ARTICLES), "weak_labels.parquet": (t["weak_labels"], None),
             "l3_context.parquet": (X, None)})
    ddir = runs.run_dir(out["dataset"], dm["run_id"])
    link = {"dir": str(out["dataset"]), "run_id": dm["run_id"], "manifest_sha256": runs.sha256(ddir / runs.MANIFEST),
            "articles_sha256": dm["outputs"]["articles.parquet"]["sha256"]}
    settings = {"extract": {k: config.EXTRACT[k] for k in ("min_words", "title_match", "title_mismatch")},
                "clean": config.CLEAN, "quality": config.QUALITY, "chunk": config.CHUNK,
                "text_source": TEXT_SOURCE, "store_max_chars": STORE_MAX_CHARS}
    tfp = runs.fingerprint({"dataset_run": link, "settings": settings, "version": spec["version"],
                            "texts": sorted(zip(T["article_id"], T["raw_text_sha256"]))})
    tm = _keep(out["text"], tfp)
    kept_t = tm is not None
    if tm is None:
        tm = _publish(out["text"], {
            "dataset": f"{spec['dataset']}_fulltext", "version": spec["version"], "day": day, "dataset_run": link,
            "selection": {"mode": "all", "rule": "every article of the dataset run"}, "settings": settings,
            "clean_config": runs.fingerprint({"clean": config.CLEAN, "quality": config.QUALITY}),
            "chunk_config": runs.fingerprint(config.CHUNK), "input_fingerprint": tfp, "counts": counts},
            {"text_articles.parquet": (T, schema.TEXT_ARTICLES), "chunks.parquet": (C, schema.CHUNKS)})
    log.info("l3 input %s: dataset run %s%s, full-text run %s%s", day, dm["run_id"], " (kept)" * kept_d,
             tm["run_id"], " (kept)" * kept_t)
    return {"dataset": dm, "text": tm, "kept": {"dataset": kept_d, "text": kept_t}, "counts": counts}


# ---------------------------------------------------------------- pilot and dry run


def pilot(X: pd.DataFrame, eligible: set[str], spec: dict | None = None, prefer: set[str] = frozenset(),
          exclude: set[str] = frozenset()) -> tuple[list[str], dict]:
    """A stratified pilot per spec (default PILOT): eligible articles not in an unreadable gold split nor in exclude,
    the prefer ids first (in the seeded order _order), then the rest filled round robin over the spread field in the
    seeded order, preferring source domains not yet taken. Returns the ids and the shortfall per tier and quota value."""
    P = X[X["article_id"].isin(eligible) & ~X["gold_split"].isin(GOLD_UNREADABLE) & ~X["article_id"].isin(exclude)].copy()
    P["_o"] = P["article_id"].map(_order)
    domain = dict(zip(X["article_id"], X["source_name"].astype(str)))
    picked, short = [], {}
    for tier, spec in (spec or PILOT).items():
        Q = P[P["tier"] == tier].sort_values("_o")
        groups = [(v, n, Q[Q[spec["by"]] == v]) for v, n in spec["quota"].items()] if spec["by"] else \
            [(None, spec["n"], Q)]
        for v, n, g in groups:
            got = list(g[g["article_id"].isin(prefer)].sort_values("_o")["article_id"])[:n]     # prefer: first
            rest = g[~g["article_id"].isin(got)]
            queues = {s: list(h["article_id"]) for s, h in rest.groupby(rest[spec["spread"]].astype(str), sort=True)}
            while len(got) < n and any(queues.values()):
                for s in sorted(queues, key=_order):
                    if len(got) >= n or not queues[s]:
                        continue
                    taken = {domain[a] for a in picked + got}
                    q = queues[s]
                    a = next((a for a in q if domain[a] not in taken), q[0])
                    q.remove(a)
                    got.append(a)
            if len(got) < n:
                short[f"{tier}|{v}"] = n - len(got)
            picked += got
    return picked, short


def dry_run(day: str, root: Path | None = None, pilot_n: int = 40, scope: str = "policy",
            input_version: str = "policy-input-v1", pilot_spec: dict | None = None, prefer: set[str] = frozenset(),
            exclude: set[str] = frozenset(), tiers: tuple[str, ...] | None = None) -> dict:
    """extractrun.dry_run with the scope's extractor over every eligible article of the day's L3 input (of tiers, if
    given) (no request), with the estimate split by tier and for the stratified pilot (pilot_spec, prefer, exclude:
    see pilot)."""
    out = dirs(day, root, input_version)
    data = extractrun.load(out["dataset"], out["text"])
    dd, _ = data["dataset"]
    X = pd.read_parquet(dd / "l3_context.parquet")
    el = extractrun.eligibility(data["A"])
    eligible = set(el[el == "eligible"].index)
    if tiers is not None:
        eligible &= set(X.loc[X["tier"].isin(tiers), "article_id"])
    r = extractrun.dry_run("eligible", None, out["dataset"], out["text"], scope=scope) if tiers is None else \
        extractrun.dry_run("ids", sorted(eligible, key=_order), out["dataset"], out["text"], scope=scope)
    R = pd.DataFrame(r["articles"]).merge(X[["article_id", "tier", "gold_split"]], on="article_id")
    day0 = r["estimate"]["day"]
    model = r["model"]

    def est(rows: pd.DataFrame) -> dict:
        e = rows[["input_tokens", "output_tokens"]].to_dict("records")
        return {"articles": len(rows), "chunks": int(rows["chunks"].sum()),
                "input_tokens": int(rows["input_tokens"].sum()), "output_tokens": int(rows["output_tokens"].sum()),
                "usd": extractrun.cost_range(e, model, day0)}
    ids, short = pilot(X, eligible, pilot_spec, prefer, exclude)
    status = pd.DataFrame({"tier": X.set_index("article_id")["tier"], "eligibility": el})
    return {
        "dataset_run": r["dataset_run"], "text_run": r["text_run"], "model": model, "settings": config.LLM,
        "scope": scope, "input_version": input_version,
        "prompt_version": r["prompt_version"], "prompt_sha256": r["prompt_sha256"],
        "schema_sha256": r["schema_sha256"], "ok": r["ok"], "cached": r["cached"],
        "input_problems": {a: p for a, p in zip(R["article_id"], R["input_problems"]) if p},
        "weak_label_leaks": {a: p for a, p in zip(R["article_id"], R["weak_label_leaks"]) if p},
        "eligibility": {f"{a}|{b}": int(v) for (a, b), v in status.groupby(["tier", "eligibility"]).size().items()},
        "all_eligible": est(R), "by_tier": {t: est(R[R["tier"] == t]) for t in TIERS if t in set(X["tier"])},
        "pilot": {"ids": ids, "shortfall": short, **est(R[R["article_id"].isin(ids)]),
                  "by_tier": {t: int(v) for t, v in R[R["article_id"].isin(ids)]["tier"].value_counts().items()}},
        "assumptions": r["estimate"]["assumptions"], "pricing": r["estimate"]["pricing"], "day": day0,
        "words": {"median": float(R["words"].median()), "max": int(R["words"].max())},
        "boilerplate_needs_review": sorted(el[el == "needs_review"].index),
    }
