"""Full-LLM event clustering baseline (Task 4A): every Development mention of the pinned Gemini extraction run, with
its article's metadata and supporting chunks, in ONE global request to Gemini, which returns canonical event clusters.

Inputs are pinned by run id and manifest SHA-256 (never through CURRENT.json): the evaluation protocol run, the
Development extraction run, and the dataset and full-text runs that extraction run names. Only articles in the
protocol's `development` partition are read; the loader refuses anything else (no Locked data, no reference labels).

Validation (`validate`): every input mention id exactly once, no unknown or duplicate ids, unique cluster keys, no two
mentions of one article in one cluster (the extraction makes one mention per decision, guidelines M4), relations
between existing distinct clusters. An invalid answer is asked once more with its errors (REPAIR_ATTEMPTS); a failed
request is retried once the same way. Persistent errors publish nothing. Soft guards (a speculative mention merged
with a non-speculative one, stated event dates more than DATE_GAP_DAYS apart) never change membership: they mark the
mentions uncertain with the guard's reason.

Cost: before each HTTP request the GuardedClient reserves the request's worst case (input estimated from characters
plus a margin, 2 x max_output_tokens at the output price) and sends it only if everything spent in this namespace
(spend_ledger.jsonl, append-only) plus the reservation stays within BUDGET_USD. Answered requests are charged from their
usage (missing usage at the worst case; total tokens beyond prompt + output + thinking as output); failed requests
whose outcome is unknown are charged at the worst case. Responses are cached in this namespace's own llm_cache.

Outputs: OUT_DIR/runs/<run_id>/ (runs.py conventions) with student_assignments.parquet (event_protocol STUDENT_
ASSIGNMENTS), clusters.parquet, mention_decisions.parquet, cluster_relations.parquet, llm_responses.parquet and
cost_ledger.parquet (COST_LEDGER), and manifest.json (pins, input hashes, prompt and schema hashes, settings, pricing,
usage, cost, latency, validation, stats).

    python -m trade_risk_processor.event_cluster.full_llm dry-run | count-tokens | run [--live] | verify | report
"""

import argparse
import hashlib
import json
import logging
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, Field, ValidationError

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_data import config as econfig
from trade_risk_processor.event_data import llm, schema
from trade_risk_processor.event_protocol import contracts

log = logging.getLogger(__name__)

METHOD = "full_llm"
PROMPT_VERSION = "cluster-full-llm-v1"
GUIDELINE_VERSION = "event-identity-v1.1"
PARTITION = "development"

# Pins (relative to PROCESSOR_DATA_DIR)
PINS = {
    "protocol": {"dir": "events/eval_protocol", "run_id": "20261113T161932665333Z-6346d0",
                 "manifest_sha256": "6f68736fe27789b2f635dd5be8154600350b9b5b79c30af66e83372b9083f6f3"},
    "extraction": {"dir": "events/gemini_extraction/development", "run_id": "20261113T173358453643Z-6e7729",
                   "manifest_sha256": "ef25be20be17f3b7f512a23a329e5bbe80889c701a7fef18149cb219be93a205"},
    "dataset": {"dir": "events/l3_policy/20261012/dataset", "run_id": "20261112T131221988999Z-8138c3"},
    "text": {"dir": "events/l3_policy/20261012/fulltext", "run_id": "20261112T131419449735Z-748a91"},
}
OUT_REL = "events/clustering/full_llm"

PROVIDER = "vertex"
# thinking LOW (as extract-v2): HIGH spent ~31.4k of the 32,768 output tokens on thinking and truncated the JSON
# (run 20261114T020111943185Z-2d2281, finish_reason MAX_TOKENS on both attempts, $0.556704, nothing published)
SETTINGS = {"model": "gemini-3.8-flash", "seed": 215, "thinking_level": "LOW", "max_output_tokens": 32768}
CALL = {"api_attempts": 1, "backoff_s": 4.0}      # no silent HTTP retries: the one retry is REPAIR_ATTEMPTS
REPAIR_ATTEMPTS = 1                               # one more request after a failed or invalid answer
BUDGET_USD = 2.00                                 # all paid requests of this namespace, reservations included
BUDGET_RULE = {"chars_per_token": 4.0, "input_margin": 0.25, "worst_output_factor": 2}
NOT_BILLED = frozenset({400, 401, 403, 404, 413, 422, 429})
MAX_CHUNK_CHARS = 1600                            # evidence chunk text shown, per chunk
DATE_GAP_DAYS = 3
ESTIMATE = {"output_per_mention": 45, "output_per_cluster": 70, "thinking": {"low": 0, "expected": 6000,
                                                                            "high": 20000}}


# ---------------------------------------------------------------- prompt and response schema

SYSTEM = """You cluster trade-policy event mentions into canonical events for a news-event clustering system. An earlier
step extracted each mention from one news article; a mention describes one concrete development. You receive every
mention of a small collection at once, with its article's metadata and the article text chunks that support it.

TASK
Group the mentions so that each group is one canonical event: the set of mentions, across articles, that report the
same underlying development. Every mention belongs to exactly one group. A group of one mention (a singleton) is a
normal answer.

SAME EVENT: merge only when all four match
1. the same actor(s): one government, agency, court or company, or the same parties to one agreement;
2. the same action at the same stage: threatened, proposed, investigated, decided or announced, taking effect,
   modified, suspended or withdrawn, and struck down are different stages;
3. the same object or scope: goods, sectors, countries, the named measure;
4. the same occurrence: one decision or development, not a repetition, a later round or a new decision.
Differences in wording, outlet, quotes, rounding, level of detail or publication date do not matter: two outlets
reporting the same decision report the same event.

DO NOT MERGE
- RELATED_EVENT: the same concrete thread but a different development: another stage of the same measure (proposal
  vs enactment, a later modification, rate change, delay or exemption, entry into force reported as new), a
  counterpart's response or retaliation, a reaction to a deal (political, business or market), another negotiation
  round, a court ruling on a measure. Keep them in separate groups and list the link in cluster_relations.
- SAME_TOPIC: only a shared theme, country, commodity, sector or instrument type (two different tariffs on steel, two
  different export bans by one country). Separate groups.
- Two mentions with the same article_id are different developments by construction (the extraction made one mention
  per decision): never put them in one group.
- Sharing countries, products or themes never makes two mentions the same event. When the text lacks the detail
  (actor, action, object or time) to decide, do not merge: keep them apart and report the doubt.

DATES AND MODALITY
- An announcement that names its effective date is one event; a later report that the measure took effect, told as
  news, is a separate related event. A report that merely repeats the effective date is the same event as the
  announcement.
- A speculative or planned mention and an actual decision are usually different stages; merge them only when they
  clearly describe one development.
- Use only the information given, no outside knowledge.

UNCERTAINTY
Never force a decision. When an assignment is doubtful (the mention could belong to another group, or a merge rests on
thin evidence), still put the mention in its most likely group, set that group's uncertain to true, and list the
mention in uncertain_mentions with a one-line reason and, if there is one, the cluster_key of the alternative group.

OUTPUT (JSON, following the schema)
- clusters: every group, in the order of its first mention in the input; cluster_key "E1", "E2", ... in that order.
  label: one short line naming the event (actor, action, object). mention_ids: the exact mention ids, copied
  verbatim, in input order. rationale: one sentence on why the mentions are one event (for a singleton: what sets it
  apart from the closest other mention). uncertain: true when any assignment in the group is doubtful.
- uncertain_mentions: the doubtful assignments (may be empty).
- cluster_relations: pairs of groups that are RELATED_EVENT (or a notable SAME_TOPIC), by cluster_key, each with a
  one-line reason (may be empty).
Every input mention id appears exactly once across all clusters, and no other id appears."""


class Cluster(BaseModel):
    cluster_key: str = Field(description='"E1", "E2", ... in the order of the first mention in the input')
    label: str = Field(description="one short line naming the event: actor, action, object")
    mention_ids: list[str] = Field(description="exact input mention ids, in input order")
    rationale: str = Field(description="why these mentions are one event, or what sets a singleton apart")
    uncertain: bool = Field(description="true when any assignment in the group is doubtful")


class UncertainMention(BaseModel):
    mention_id: str
    reason: str = Field(description="one line")
    alternative_cluster_key: str | None = Field(default=None, description="the other plausible group, if any")


class Relation(BaseModel):
    cluster_a: str
    cluster_b: str
    relation: Literal["RELATED_EVENT", "SAME_TOPIC"]
    reason: str = Field(description="one line")


class LLMClustering(BaseModel):
    clusters: list[Cluster]
    uncertain_mentions: list[UncertainMention] = Field(default_factory=list)
    cluster_relations: list[Relation] = Field(default_factory=list)


def schema_sha() -> str:
    return hashlib.sha256(json.dumps(LLMClustering.model_json_schema(), sort_keys=True).encode()).hexdigest()


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def system_sha() -> str:
    return _sha(PROMPT_VERSION + SYSTEM)


def render(inp: dict) -> str:
    """The user prompt: articles in input order, each with its mentions and the union of their supporting chunks."""
    out = [f"INPUT: {len(inp['mentions'])} event mentions from {len(inp['articles'])} articles, ordered by the time "
           "each article was first seen. Copy mention ids verbatim.", ""]
    for a in inp["articles"]:
        out += [f"=== ARTICLE {a['article_id']}", f"title: {a['title']}", f"source: {a['source']}",
                f"first_seen: {a['first_seen']}", f"page_date: {a['page_date'] or 'unknown'}", "mentions:"]
        for m in a["mentions"]:
            out.append(f"- {m['mention_id']} | modality={m['modality']} | primary={'yes' if m['is_primary'] else 'no'}"
                       f" | evidence_confidence={m['evidence_confidence']} | event_date={m['event_date'] or 'not stated'}"
                       f" | effective_date={m['effective_date'] or 'not stated'} | chunks={','.join(m['chunk_ids'])}")
            out.append(f"  description: {m['description']}")
        out.append("evidence chunks:")
        out += [f"[{cid}] {txt}" for cid, txt in a["evidence"]]
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def feedback(errors: list[str]) -> str:
    return ("\n\nYOUR PREVIOUS ANSWER WAS INVALID\n" + "\n".join(f"- {e}" for e in errors[:40]) +
            "\nAnswer again for the same input, following every rule above, with every mention id exactly once.")


def request(prompt: str) -> dict:
    return {"provider": PROVIDER, "location": econfig.LLM["location"], "settings": dict(SETTINGS),
            "prompt_version": PROMPT_VERSION, "schema_sha256": schema_sha(), "system": SYSTEM, "prompt": prompt}


# ---------------------------------------------------------------- pinned inputs (Development only)


def _pinned(data_dir: Path, pin: dict) -> tuple[Path, dict]:
    d = data_dir / pin["dir"] / "runs" / pin["run_id"]
    mp = d / runs.MANIFEST
    if not mp.exists():
        raise SystemExit(f"pinned run {pin['run_id']} not found in {pin['dir']}")
    if "manifest_sha256" in pin and runs.sha256(mp) != pin["manifest_sha256"]:
        raise SystemExit(f"pinned run {pin['run_id']}: manifest SHA-256 differs from the pin")
    m = json.loads(mp.read_text())
    if m.get("outputs") and not runs.valid(d, m):
        raise SystemExit(f"pinned run {pin['run_id']} does not match its manifest")
    return d, m


def load_inputs(data_dir: Path) -> dict:
    """The Development mentions, their articles' metadata and evidence chunks, in deterministic order."""
    data_dir = Path(data_dir)
    pd_, pm = _pinned(data_dir, PINS["protocol"])
    xd, xm = _pinned(data_dir, PINS["extraction"])
    dd, dm = _pinned(data_dir, PINS["dataset"])
    td, tm = _pinned(data_dir, PINS["text"])
    for k, m in (("dataset", dm), ("text", tm)):
        link = xm[f"{k}_run"]
        if link["run_id"] != m["run_id"] or link["manifest_sha256"] != runs.sha256(
                data_dir / PINS[k]["dir"] / "runs" / m["run_id"] / runs.MANIFEST):
            raise SystemExit(f"extraction run {xm['run_id']} was not made from the pinned {k} run")

    E = pd.read_parquet(pd_ / "eval_articles.parquet", columns=["article_id", "partition", "text_sha256",
                                                                 "risk_reasons"])
    dev = set(E.loc[E["partition"] == PARTITION, "article_id"])
    R = pd.read_parquet(xd / "article_results.parquet", columns=["article_id", "status", "text_sha256", "n_mentions"])
    if set(R["article_id"]) != dev:
        raise SystemExit(f"extraction articles != protocol {PARTITION} partition "
                         f"({len(set(R['article_id']) - dev)} outside, {len(dev - set(R['article_id']))} missing)")
    if not R["status"].isin(["ok", "no_events"]).all():
        raise SystemExit("extraction run has articles that are not ok/no_events")
    M = pd.read_parquet(xd / "event_mentions.parquet")
    if not set(M["article_id"]) <= dev:
        raise SystemExit("mentions outside the development partition")
    ids = set(R["article_id"])
    A = pd.read_parquet(dd / "articles.parquet", columns=["article_id", "title", "source_name", "crawl_time"])
    A = A[A["article_id"].isin(ids)].set_index("article_id")
    T = pd.read_parquet(td / "text_articles.parquet", columns=["article_id", "text", "text_sha256", "page_date"])
    T = T[T["article_id"].isin(ids)].set_index("article_id")
    C = pd.read_parquet(td / "chunks.parquet", columns=["chunk_id", "article_id", "chunk_index", "char_start",
                                                        "char_end"])
    C = C[C["article_id"].isin(ids)].set_index("chunk_id")
    Ei = E.set_index("article_id")
    for aid, r in R.set_index("article_id").iterrows():
        if not (r["text_sha256"] == T.at[aid, "text_sha256"] == Ei.at[aid, "text_sha256"]):
            raise SystemExit(f"text SHA-256 of {aid} differs between extraction, full text and protocol")

    def ts(x) -> str:
        return pd.Timestamp(x).strftime("%Y-%m-%dT%H:%M:%SZ")

    def none(x):
        return x if isinstance(x, str) and x else None

    order = sorted(M["article_id"].unique(), key=lambda a: (pd.Timestamp(A.at[a, "crawl_time"]), a))
    articles, mentions = [], []
    for aid in order:
        g = M[M["article_id"] == aid].sort_values("mention_index")
        text = T.at[aid, "text"]
        ms, cited = [], []
        for m in g.itertuples():
            chunk_ids = list(m.supporting_chunk_ids)
            for c in chunk_ids:
                if c not in C.index or C.at[c, "article_id"] != aid:
                    raise SystemExit(f"{m.event_mention_id}: chunk {c} is not a chunk of its article")
            cited += [c for c in chunk_ids if c not in cited]
            rec = {"mention_id": m.event_mention_id, "article_id": aid, "mention_index": int(m.mention_index),
                   "description": m.description, "modality": m.modality, "is_primary": bool(m.is_primary),
                   "evidence_confidence": m.evidence_confidence, "event_date": none(m.event_date),
                   "effective_date": none(m.effective_date), "chunk_ids": chunk_ids,
                   "crawl_time": ts(A.at[aid, "crawl_time"])}
            ms.append(rec)
            mentions.append(rec)
        cited.sort(key=lambda c: int(C.at[c, "chunk_index"]))
        evidence = []
        for c in cited:
            s = text[int(C.at[c, "char_start"]):int(C.at[c, "char_end"])]
            evidence.append((c, " ".join(s.split())[:MAX_CHUNK_CHARS]))
        articles.append({"article_id": aid, "title": A.at[aid, "title"], "source": A.at[aid, "source_name"],
                         "first_seen": ts(A.at[aid, "crawl_time"]), "page_date": none(T.at[aid, "page_date"]),
                         "mentions": ms, "evidence": evidence})
    risk = {a: list(Ei.at[a, "risk_reasons"]) for a in sorted(ids) if len(Ei.at[a, "risk_reasons"])}
    pins = {
        "protocol": {**PINS["protocol"], "partition": PARTITION, "n_partition_articles": len(dev)},
        "extraction": {**PINS["extraction"], "prompt_version": xm["settings"]["prompt_version"],
                       "prompt_sha256": xm["settings"]["prompt_sha256"],
                       "mentions_sha256": xm["outputs"]["event_mentions.parquet"]["sha256"],
                       "article_results_sha256": xm["outputs"]["article_results.parquet"]["sha256"],
                       "extraction_cost_usd": xm["stats"]["cost_usd"],
                       "extraction_cost_this_run_usd": xm["stats"]["cost_this_run_usd"],
                       "extraction_tokens": xm["stats"]["tokens"], "extraction_requests": xm["stats"]["requests"]},
        "dataset": {**PINS["dataset"], "manifest_sha256": runs.sha256(dd / runs.MANIFEST)},
        "text": {**PINS["text"], "manifest_sha256": runs.sha256(td / runs.MANIFEST)},
    }
    return {"articles": articles, "mentions": mentions, "n_input_articles": len(ids),
            "n_no_event_articles": int((R["n_mentions"] == 0).sum()), "pins": pins, "risk_reasons": risk,
            "mention_ids_sha256": _sha("\n".join(m["mention_id"] for m in mentions))}


# ---------------------------------------------------------------- validation


def parse(text: str | None) -> tuple[LLMClustering | None, list[str]]:
    if not text:
        return None, ["empty_response"]
    try:
        return LLMClustering.model_validate_json(text), []
    except ValidationError as e:
        return None, [f"schema: {'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}"
                      for err in e.errors()][:20]


def _day(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s and len(s) == 10 else None
    except ValueError:
        return None


def validate(out: LLMClustering, mentions: list[dict]) -> tuple[list[str], list[str], dict[str, list[str]]]:
    """(errors, warnings, guard flags per mention id). Errors make the answer invalid."""
    errors, warnings, flags = [], [], {}
    by_id = {m["mention_id"]: m for m in mentions}
    keys = [c.cluster_key for c in out.clusters]
    dup_keys = sorted(k for k, n in Counter(keys).items() if n > 1)
    if dup_keys:
        errors.append(f"duplicate cluster_key: {dup_keys}")
    if any(not k.strip() for k in keys):
        errors.append("empty cluster_key")
    seen = Counter(i for c in out.clusters for i in c.mention_ids)
    unknown = sorted(i for i in seen if i not in by_id)
    if unknown:
        errors.append(f"unknown mention ids (copy ids verbatim): {unknown}")
    dups = sorted(i for i, n in seen.items() if n > 1 and i in by_id)
    if dups:
        errors.append(f"mention ids in more than one place (each exactly once): {dups}")
    missing = [i for i in by_id if i not in seen]
    if missing:
        errors.append(f"mention ids missing from every cluster: {missing}")
    for c in out.clusters:
        if not c.mention_ids:
            errors.append(f"cluster {c.cluster_key} is empty")
        arts = Counter(by_id[i]["article_id"] for i in set(c.mention_ids) if i in by_id)
        same = sorted(a for a, n in arts.items() if n > 1)
        if same:
            errors.append(f"cluster {c.cluster_key} holds two mentions of one article ({same}); mentions of one "
                          "article are different developments")
        members = [by_id[i] for i in dict.fromkeys(c.mention_ids) if i in by_id]
        mods = {m["modality"] for m in members}
        if "speculative" in mods and len(mods) > 1:
            for m in members:
                flags.setdefault(m["mention_id"], []).append("guard:speculative_merged_with_non_speculative")
        days = [d for d in (_day(m["event_date"]) for m in members) if d]
        if days and (max(days) - min(days)).days > DATE_GAP_DAYS:
            for m in members:
                flags.setdefault(m["mention_id"], []).append(f"guard:event_dates_over_{DATE_GAP_DAYS}_days_apart")
    keyset = set(keys)
    for u in out.uncertain_mentions:
        if u.mention_id not in by_id:
            errors.append(f"uncertain_mentions: unknown mention id {u.mention_id}")
        if u.alternative_cluster_key and u.alternative_cluster_key not in keyset:
            warnings.append(f"uncertain_mentions: {u.mention_id}: unknown alternative {u.alternative_cluster_key}")
    pairs = Counter()
    for r in out.cluster_relations:
        if r.cluster_a not in keyset or r.cluster_b not in keyset:
            errors.append(f"cluster_relations: unknown cluster key in {r.cluster_a}-{r.cluster_b}")
        elif r.cluster_a == r.cluster_b:
            errors.append(f"cluster_relations: {r.cluster_a} related to itself")
        pairs[frozenset((r.cluster_a, r.cluster_b))] += 1
    if any(n > 1 for n in pairs.values()):
        warnings.append("cluster_relations: a pair listed more than once")
    return errors, warnings, flags


def canonical_id(member_ids: list[str]) -> str:
    """Stable: the same member set gives the same id in any run."""
    return "ev-" + _sha("|".join(sorted(member_ids)))[:12]


# ---------------------------------------------------------------- budget


class BudgetStop(Exception):
    code = 402


class Spend:
    """Append-only spend ledger of the namespace (one row per HTTP attempt)."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def rows(self) -> list[dict]:
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()] if self.path.exists() else []

    def total(self) -> float:
        return round(sum(r["usd"] for r in self.rows()), 6)

    def add(self, row: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()


def price_today() -> dict:
    p = llm.price(SETTINGS["model"], runs.now()[:10], econfig.PRICING[PROVIDER])
    if p is None:
        raise SystemExit(f"no {PROVIDER} price for {SETTINGS['model']}: the budget cannot be enforced")
    return p


def est_input_tokens(system: str, prompt: str) -> int:
    return round((len(system) + len(prompt)) / BUDGET_RULE["chars_per_token"])


def worst_case_usd(system: str, prompt: str, p: dict) -> float:
    tin = est_input_tokens(system, prompt) * (1 + BUDGET_RULE["input_margin"])
    tout = BUDGET_RULE["worst_output_factor"] * SETTINGS["max_output_tokens"]
    return round((tin * p["input"] + tout * p["output"]) / 1e6, 6)


def charge(usage: dict | None, worst: float, p: dict) -> tuple[float, str]:
    if not usage or usage.get("prompt_tokens") is None or usage.get("output_tokens") is None:
        return worst, "usage_missing_worst_case"
    pt, ot, th = usage["prompt_tokens"], usage["output_tokens"], usage.get("thinking_tokens") or 0
    out, basis = ot + th, "usage"
    extra = (usage.get("total_tokens") or 0) - (pt + ot + th)
    if extra > 0:
        out, basis = out + extra, "usage_extra_total_as_output"
    return round((pt * p["input"] + out * p["output"]) / 1e6, 6), basis


class GuardedClient:
    def __init__(self, inner, spend: Spend, limit: float, p: dict, run_id: str):
        self.inner, self.spend, self.limit, self.p, self.run_id = inner, spend, limit, p, run_id
        self.sent = 0

    def generate(self, system, prompt, schema_, settings):
        worst = worst_case_usd(system, prompt, self.p)
        spent = self.spend.total()
        if spent + worst > self.limit + 1e-9:
            raise BudgetStop(f"402 not sent: spent {spent} USD + worst case {worst} > budget {self.limit}")
        base = {"run_id": self.run_id, "at": runs.now(), "worst_case_usd": worst,
                "request_key": llm.request_key(request(prompt))}
        self.sent += 1
        t0 = time.monotonic()
        try:
            r = self.inner.generate(system, prompt, schema_, settings)
        except Exception as e:
            code = llm._status_code(e)
            usd = 0.0 if code in NOT_BILLED else worst
            self.spend.add(base | {"outcome": "error", "code": code, "error": f"{type(e).__name__}: {e}"[:300],
                                   "usd": usd, "basis": "not_billed" if usd == 0 else "unknown_outcome_worst_case"})
            raise
        usd, basis = charge(r.get("usage"), worst, self.p)
        self.spend.add(base | {"outcome": "answered", "usd": usd, "basis": basis, "usage": r.get("usage"),
                               "latency_ms": round((time.monotonic() - t0) * 1000)})
        return r


def make_client():
    from trade_risk_processor.event_data import extractrun
    if econfig.LLM["provider"] != PROVIDER:
        raise SystemExit("event_data config provider is not vertex")
    return extractrun.make_client()


# ---------------------------------------------------------------- tables

CLUSTERS = pa.schema([
    schema._f("canonical_event_id", pa.string(), False, "ev-<sha256 of the sorted member ids>[:12]: stable"),
    schema._f("cluster_order", pa.int32(), False, "position by first member in input order (0-based)"),
    schema._f("cluster_key", pa.string(), False, "the model's key (E1, E2, ...)"),
    schema._f("label", pa.string(), False, "the model's one-line event label"),
    schema._f("n_mentions", pa.int32(), False, "members"),
    schema._f("n_articles", pa.int32(), False, "distinct articles of the members"),
    schema._f("mention_ids", pa.list_(pa.string()), False, "members, input order"),
    schema._f("article_ids", pa.list_(pa.string()), False, "articles of the members, input order"),
    schema._f("uncertain", pa.bool_(), False, "the model or a guard marked an assignment doubtful"),
    schema._f("rationale", pa.string(), False, "the model's one-sentence rationale"),
])
DECISIONS = pa.schema([
    schema._f("model_mention_id", pa.string(), False, "extract-v2 event_mention_id"),
    schema._f("article_id", pa.string(), False, "article of the mention"),
    schema._f("input_order", pa.int32(), False, "position in the prompt (0-based)"),
    schema._f("canonical_event_id", pa.string(), False, "assigned cluster"),
    schema._f("cluster_key", pa.string(), False, "the model's key of that cluster"),
    schema._f("uncertain", pa.bool_(), False, "doubtful assignment (model or guard)"),
    schema._f("uncertainty_source", pa.string(), True, "llm | guard | llm+guard; null when certain"),
    schema._f("uncertainty_reasons", pa.list_(pa.string()), False, "the model's reason and guard flags"),
    schema._f("alternative_canonical_event_id", pa.string(), True, "the other plausible cluster the model named"),
])
RELATIONS = pa.schema([
    schema._f("canonical_event_id_a", pa.string(), False, "cluster a"),
    schema._f("canonical_event_id_b", pa.string(), False, "cluster b"),
    schema._f("relation", pa.string(), False, "RELATED_EVENT | SAME_TOPIC"),
    schema._f("reason", pa.string(), False, "the model's one-line reason"),
])
RESPONSES = pa.schema([
    schema._f("attempt", pa.int32(), False, "0 = first request, 1 = repair"),
    schema._f("request_key", pa.string(), False, "cache key of the request"),
    schema._f("from_cache", pa.bool_(), False, "answered from the namespace cache (no spend in this run)"),
    schema._f("status", pa.string(), False, "valid | invalid | api_error"),
    schema._f("errors", pa.list_(pa.string()), False, "validation errors or the exception"),
    schema._f("warnings", pa.list_(pa.string()), False, "validation warnings"),
    schema._f("model_version", pa.string(), True, "reported model version"),
    schema._f("finish_reason", pa.string(), True, "reported finish reason"),
    schema._f("prompt_tokens", pa.int64(), True, "reported input tokens"),
    schema._f("output_tokens", pa.int64(), True, "reported answer tokens"),
    schema._f("thinking_tokens", pa.int64(), True, "reported thinking tokens (billed as output)"),
    schema._f("total_tokens", pa.int64(), True, "reported total tokens"),
    schema._f("cost_usd", pa.float64(), True, "usage at the run day's price"),
    schema._f("latency_ms", pa.int64(), True, "request latency when it was answered"),
    schema._f("created_at", pa.string(), True, "when the response was received"),
    schema._f("raw_output", pa.string(), True, "response text as returned"),
])


def _write(tmp: Path, name: str, rows: list[dict], sch: pa.Schema) -> dict:
    df = pd.DataFrame(rows, columns=sch.names)
    for f in sch:
        if pa.types.is_integer(f.type) and not f.nullable:
            df[f.name] = df[f.name].astype("int64")
    pq.write_table(schema.table(df, sch), tmp / name, compression="zstd")
    return {"rows": len(df), "sha256": runs.sha256(tmp / name)}


def build(out: LLMClustering, inp: dict, flags: dict[str, list[str]]) -> dict:
    """Assignments, clusters, decisions and relations from a valid answer, with stable ids and input order."""
    pos = {m["mention_id"]: i for i, m in enumerate(inp["mentions"])}
    by_id = {m["mention_id"]: m for m in inp["mentions"]}
    cl = sorted(out.clusters, key=lambda c: min(pos[i] for i in c.mention_ids))
    key2id, clusters = {}, []
    unc = {u.mention_id: u for u in out.uncertain_mentions}
    for n, c in enumerate(cl):
        mids = sorted(dict.fromkeys(c.mention_ids), key=pos.get)
        cid = canonical_id(mids)
        key2id[c.cluster_key] = cid
        arts = list(dict.fromkeys(by_id[i]["article_id"] for i in mids))
        clusters.append({"canonical_event_id": cid, "cluster_order": n, "cluster_key": c.cluster_key,
                         "label": c.label, "n_mentions": len(mids), "n_articles": len(arts), "mention_ids": mids,
                         "article_ids": arts, "uncertain": bool(c.uncertain or any(i in unc or i in flags
                                                                                  for i in mids)),
                         "rationale": c.rationale})
    assign = {i: (c["canonical_event_id"], c["cluster_key"]) for c in clusters for i in c["mention_ids"]}
    decisions = []
    for m in inp["mentions"]:
        i = m["mention_id"]
        u, g = unc.get(i), flags.get(i, [])
        src = "+".join(s for s, on in (("llm", u is not None), ("guard", bool(g))) if on) or None
        decisions.append({"model_mention_id": i, "article_id": m["article_id"], "input_order": pos[i],
                          "canonical_event_id": assign[i][0], "cluster_key": assign[i][1],
                          "uncertain": src is not None, "uncertainty_source": src,
                          "uncertainty_reasons": ([f"llm:{u.reason}"] if u else []) + g,
                          "alternative_canonical_event_id": key2id.get(u.alternative_cluster_key) if u else None})
    relations = sorted(({"canonical_event_id_a": key2id[r.cluster_a], "canonical_event_id_b": key2id[r.cluster_b],
                         "relation": r.relation, "reason": r.reason} for r in out.cluster_relations),
                       key=lambda r: (r["canonical_event_id_a"], r["canonical_event_id_b"], r["relation"]))
    return {"clusters": clusters, "decisions": decisions, "relations": relations}


def stats(clusters: list[dict], decisions: list[dict], relations: list[dict]) -> dict:
    sizes = Counter(c["n_mentions"] for c in clusters)
    return {"clusters": len(clusters), "mentions": len(decisions),
            "size_distribution": {str(k): sizes[k] for k in sorted(sizes)},
            "singletons": sizes.get(1, 0),
            "multi_mention_clusters": sum(1 for c in clusters if c["n_mentions"] > 1),
            "multi_article_clusters": sum(1 for c in clusters if c["n_articles"] > 1),
            "mentions_in_multi_article_clusters": sum(c["n_mentions"] for c in clusters if c["n_articles"] > 1),
            "uncertain_clusters": sum(c["uncertain"] for c in clusters),
            "uncertain_mentions": sum(d["uncertain"] for d in decisions),
            "uncertain_by_source": dict(Counter(d["uncertainty_source"] for d in decisions if d["uncertain"])),
            "relations": dict(Counter(r["relation"] for r in relations))}


# ---------------------------------------------------------------- commands


def paths(data_dir: Path) -> dict:
    out = Path(data_dir) / OUT_REL
    return {"out": out, "cache": out / "llm_cache", "spend": out / "spend_ledger.jsonl"}


def dry_run(data_dir: Path) -> dict:
    inp = load_inputs(data_dir)
    prompt = render(inp)
    p = price_today()
    tin = est_input_tokens(SYSTEM, prompt)
    n = len(inp["mentions"])
    base_out = n * ESTIMATE["output_per_mention"] + n * ESTIMATE["output_per_cluster"]
    est = {k: round((tin * p["input"] + (base_out + th) * p["output"]) / 1e6, 6)
           for k, th in ESTIMATE["thinking"].items()}
    P = paths(data_dir)
    cache = llm.Cache(P["cache"])
    worst = worst_case_usd(SYSTEM, prompt, p)
    spent = Spend(P["spend"]).total()
    return {"pins": inp["pins"], "partition": PARTITION, "input_articles": inp["n_input_articles"],
            "articles_with_mentions": len(inp["articles"]), "no_event_articles": inp["n_no_event_articles"],
            "mentions": n, "mention_ids_sha256": inp["mention_ids_sha256"],
            "evidence_chunks": sum(len(a["evidence"]) for a in inp["articles"]),
            "prompt_chars": len(prompt), "system_chars": len(SYSTEM), "prompt_sha256": _sha(prompt),
            "system_sha256": system_sha(), "schema_sha256": schema_sha(), "prompt_version": PROMPT_VERSION,
            "provider": PROVIDER, "location": econfig.LLM["location"], "settings": SETTINGS, "call": CALL,
            "repair_attempts": REPAIR_ATTEMPTS, "price_per_1m": p, "est_input_tokens": tin,
            "est_output_tokens_without_thinking": base_out, "est_cost_usd": est,
            "worst_case_per_request_usd": worst, "max_requests": 1 + REPAIR_ATTEMPTS,
            "worst_case_total_usd": round(worst * (1 + REPAIR_ATTEMPTS), 6), "budget_usd": BUDGET_USD,
            "spent_usd": spent, "fits_budget": spent + worst * (1 + REPAIR_ATTEMPTS) <= BUDGET_USD,
            "first_request_cached": cache.get(llm.request_key(request(prompt))) is not None,
            "response_schema": LLMClustering.model_json_schema(), "risk_reasons": inp["risk_reasons"]}


def count_tokens(data_dir: Path) -> dict:
    """Free countTokens through the Vertex ADC client: no generation."""
    inp = load_inputs(data_dir)
    c = make_client().client
    r = c.models.count_tokens(model=SETTINGS["model"], contents=SYSTEM + "\n\n" + render(inp))
    return {"vertexai": c.vertexai, "project": c._api_client.project, "location": c._api_client.location,
            "api_key_used": bool(c._api_client.api_key), "model": SETTINGS["model"], "total_tokens": r.total_tokens}


def run(data_dir: Path, live: bool = False, client_factory=None, sleep=time.sleep) -> dict:
    data_dir = Path(data_dir)
    P = paths(data_dir)
    inp = load_inputs(data_dir)
    prompt = render(inp)
    cache, spend = llm.Cache(P["cache"]), Spend(P["spend"])
    p = price_today()
    run_id = runs.new_run_id()
    first_cached = cache.get(llm.request_key(request(prompt))) is not None
    client = None
    if live:
        worst = worst_case_usd(SYSTEM, prompt, p)
        spent = spend.total()
        if not first_cached and spent + worst > BUDGET_USD:
            raise SystemExit(f"refused: spent {spent} + worst case {worst} > budget {BUDGET_USD}")
        client = GuardedClient((client_factory or make_client)(), spend, BUDGET_USD, p, run_id)
    elif not first_cached:
        raise SystemExit("the request is not cached: pass --live (paid) after dry-run")
    spent_before = spend.total()
    t0 = time.monotonic()
    attempts, extra, final = [], "", None
    for attempt in range(1 + REPAIR_ATTEMPTS):
        req = request(prompt + extra)
        key = llm.request_key(req)
        try:
            rec, cached = llm.ask(client, req, LLMClustering, cache, CALL, sleep)
        except BudgetStop as e:
            attempts.append({"attempt": attempt, "request_key": key, "from_cache": False, "status": "api_error",
                             "errors": [str(e)], "warnings": []})
            break
        except Exception as e:
            attempts.append({"attempt": attempt, "request_key": key, "from_cache": False, "status": "api_error",
                             "errors": [f"{type(e).__name__}: {e}"[:500]], "warnings": []})
            log.warning("attempt %d failed: %s", attempt, type(e).__name__)
            continue                                  # the one retry: the same request again
        out, errs = parse(rec.get("text"))
        warns, flags = [], {}
        if out is not None:
            errs, warns, flags = validate(out, inp["mentions"])
        if rec.get("finish_reason") == "MAX_TOKENS":
            errs = ["finish_reason MAX_TOKENS: the answer was truncated"] + errs
        u = rec.get("usage") or {}
        attempts.append({"attempt": attempt, "request_key": key, "from_cache": cached,
                         "status": "invalid" if errs else "valid", "errors": errs, "warnings": warns,
                         "model_version": rec.get("model_version"), "finish_reason": rec.get("finish_reason"),
                         "prompt_tokens": u.get("prompt_tokens"), "output_tokens": u.get("output_tokens"),
                         "thinking_tokens": u.get("thinking_tokens"), "total_tokens": u.get("total_tokens"),
                         "cost_usd": llm.cost(u or None, p), "latency_ms": rec.get("latency_ms"),
                         "created_at": rec.get("created_at"), "raw_output": rec.get("text")})
        if not errs:
            final = (out, flags, rec)
            break
        extra = feedback(errs)
    wall = round(time.monotonic() - t0, 3)
    spent_after = spend.total()
    this_run = round(sum(r["usd"] for r in spend.rows() if r["run_id"] == run_id), 6)
    summary = {"run_id": run_id, "attempts": [{k: a.get(k) for k in ("attempt", "status", "from_cache", "errors",
                                                                       "prompt_tokens", "output_tokens",
                                                                       "thinking_tokens", "latency_ms")}
                                               for a in attempts],
               "spent_before_usd": spent_before, "spent_after_usd": spent_after, "cost_this_run_usd": this_run,
               "sent": client.sent if client else 0, "wall_seconds": wall}
    if final is None:
        raise SystemExit("no valid clustering after the repair attempt; nothing published: "
                         + json.dumps(summary, default=str))

    out, flags, rec = final
    b = build(out, inp, flags)
    st = stats(b["clusters"], b["decisions"], b["relations"])
    model_version = rec.get("model_version") or SETTINGS["model"]
    settings = {"provider": PROVIDER, "location": econfig.LLM["location"], **SETTINGS, "call": CALL,
                "repair_attempts": REPAIR_ATTEMPTS, "prompt_version": PROMPT_VERSION, "system_sha256": system_sha(),
                "schema_sha256": schema_sha(), "guideline_version": GUIDELINE_VERSION,
                "max_chunk_chars": MAX_CHUNK_CHARS, "date_gap_days": DATE_GAP_DAYS}
    cfp = runs.fingerprint(settings)
    fp = runs.fingerprint({"pins": inp["pins"], "prompt_sha256": _sha(prompt), "settings": settings,
                           "responses": [(a["request_key"], a["status"]) for a in attempts]})
    cur = runs.current(P["out"])
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        return cur[1] | {"kept": True, "cost_this_run_usd": this_run}

    now = datetime.now(timezone.utc)
    by_id = {m["mention_id"]: m for m in inp["mentions"]}
    sa = [{"run_id": run_id, "extraction_run_id": PINS["extraction"]["run_id"], "model_mention_id": d["model_mention_id"],
           "article_id": d["article_id"], "canonical_event_id": d["canonical_event_id"],
           "supporting_chunk_ids": by_id[d["model_mention_id"]]["chunk_ids"], "method": METHOD,
           "decision_source": "llm", "model_name": SETTINGS["model"], "model_version": model_version,
           "prompt_version": PROMPT_VERSION, "config_fingerprint": cfp, "confidence": None,
           "decided_at_stream_time": pd.Timestamp(by_id[d["model_mention_id"]]["crawl_time"]),
           "created_at": pd.Timestamp(now)} for d in b["decisions"]]
    answered = [a for a in attempts if a["status"] != "api_error"]
    tok = {k: int(sum(a.get(k) or 0 for a in answered)) for k in ("prompt_tokens", "output_tokens",
                                                                 "thinking_tokens", "total_tokens")}
    new_tok = {k: int(sum(a.get(k) or 0 for a in answered if not a["from_cache"]))
               for k in ("prompt_tokens", "output_tokens", "thinking_tokens")}
    src = econfig.PRICING_SOURCE[PROVIDER]
    ledger = [{"stage": "full_llm_clustering", "run_id": run_id, "model": SETTINGS["model"],
               "n_calls": len(answered), "n_cached_calls": sum(a["from_cache"] for a in answered),
               "n_articles": inp["n_input_articles"], "n_mentions": len(inp["mentions"]),
               "input_tokens": new_tok["prompt_tokens"], "output_tokens": new_tok["output_tokens"],
               "thinking_tokens": new_tok["thinking_tokens"], "compute_seconds": None, "hardware": None,
               "cost_usd": this_run, "cost_kind": "observed", "pricing_source": src["url"],
               "pricing_checked": src["checked"], "price_input_per_1m": p["input"], "price_output_per_1m": p["output"],
               "note": "new spend of this run from the namespace spend ledger (observed tokens x catalog price, not "
                       "billing); cached calls cost nothing here"}]
    tmp = runs.begin(P["out"], run_id)
    try:
        outputs = {}
        df = pd.DataFrame(sa, columns=contracts.STUDENT_ASSIGNMENTS.names)
        pq.write_table(schema.table(df, contracts.STUDENT_ASSIGNMENTS), tmp / "student_assignments.parquet",
                       compression="zstd")
        outputs["student_assignments.parquet"] = {"rows": len(df),
                                                  "sha256": runs.sha256(tmp / "student_assignments.parquet")}
        outputs["clusters.parquet"] = _write(tmp, "clusters.parquet", b["clusters"], CLUSTERS)
        outputs["mention_decisions.parquet"] = _write(tmp, "mention_decisions.parquet", b["decisions"], DECISIONS)
        outputs["cluster_relations.parquet"] = _write(tmp, "cluster_relations.parquet", b["relations"], RELATIONS)
        outputs["llm_responses.parquet"] = _write(tmp, "llm_responses.parquet", attempts, RESPONSES)
        outputs["cost_ledger.parquet"] = _write(tmp, "cost_ledger.parquet", ledger, contracts.COST_LEDGER)
        latency = [a.get("latency_ms") for a in answered if a.get("latency_ms") is not None]
        manifest = {
            "dataset": "full_llm_clustering", "method": METHOD, "run_id": run_id, "created_at": runs.now(),
            "code_version": proc.CODE_VERSION, "pins": inp["pins"],
            "input": {"partition": PARTITION, "articles": inp["n_input_articles"],
                      "articles_with_mentions": len(inp["articles"]), "no_event_articles": inp["n_no_event_articles"],
                      "mentions": len(inp["mentions"]), "mention_ids_sha256": inp["mention_ids_sha256"],
                      "prompt_sha256": _sha(prompt), "prompt_chars": len(prompt),
                      "risk_reasons": inp["risk_reasons"]},
            "settings": settings, "config_fingerprint": cfp, "live": client is not None,
            "pricing": {"source": src, "day": runs.now()[:10], "price_per_1m": p},
            "budget": {"limit_usd": BUDGET_USD, "rule": BUDGET_RULE, "spent_before_usd": spent_before,
                       "spent_after_usd": spent_after, "cost_this_run_usd": this_run, "requests_sent": client.sent
                       if client else 0},
            "usage": {"tokens_all_answers": tok, "tokens_new": new_tok,
                      "gross_cost_usd": round(sum(a.get("cost_usd") or 0 for a in answered), 6),
                      "latency_ms": latency, "wall_seconds": wall, "model_version": model_version,
                      "finish_reason": rec.get("finish_reason")},
            "validation": {"attempts": [{k: a.get(k) for k in ("attempt", "status", "from_cache", "errors", "warnings")}
                                        for a in attempts],
                           "final_attempt": attempts[-1]["attempt"], "guard_flags": flags,
                           "coverage": {"input": len(inp["mentions"]), "assigned": len(b["decisions"])}},
            "stats": st, "input_fingerprint": fp, "outputs": outputs,
        }
        runs.publish(P["out"], tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest | {"kept": False, "cost_this_run_usd": this_run, "summary": summary}


def verify(data_dir: Path) -> dict:
    """Offline: the selected run against its manifest, pins, a re-validation of its stored answer, and spend."""
    data_dir = Path(data_dir)
    P = paths(data_dir)
    cur = runs.current(P["out"])
    if cur is None:
        raise SystemExit("no clustering run selected")
    d, m = cur
    checks = {"run_valid": runs.valid(d, m)}
    inp = load_inputs(data_dir)
    checks["pins_unchanged"] = inp["pins"] == m["pins"]
    checks["input_unchanged"] = (inp["mention_ids_sha256"] == m["input"]["mention_ids_sha256"]
                                 and _sha(render(inp)) == m["input"]["prompt_sha256"])
    resp = pd.read_parquet(d / "llm_responses.parquet")
    last = resp[resp["status"] == "valid"].iloc[-1]
    out, errs = parse(last["raw_output"])
    errs = errs or validate(out, inp["mentions"])[0]
    checks["stored_answer_revalidates"] = not errs
    S = pd.read_parquet(d / "student_assignments.parquet")
    D = pd.read_parquet(d / "mention_decisions.parquet")
    C = pd.read_parquet(d / "clusters.parquet")
    ids = [x["mention_id"] for x in inp["mentions"]]
    checks["exact_coverage"] = sorted(S["model_mention_id"]) == sorted(ids) and S["model_mention_id"].is_unique
    rebuilt = build(out, inp, validate(out, inp["mentions"])[2])
    checks["assignments_rebuild"] = (dict(zip(S["model_mention_id"], S["canonical_event_id"])) ==
                                     {x["model_mention_id"]: x["canonical_event_id"] for x in rebuilt["decisions"]})
    checks["clusters_consistent"] = (set(C["canonical_event_id"]) == set(S["canonical_event_id"])
                                     and int(C["n_mentions"].sum()) == len(ids))
    checks["no_same_article_merge"] = bool((S.groupby("canonical_event_id")["article_id"].nunique() ==
                                            S.groupby("canonical_event_id").size()).all())
    checks["decisions_match"] = D.set_index("model_mention_id")["canonical_event_id"].to_dict() == \
        S.set_index("model_mention_id")["canonical_event_id"].to_dict()
    L = pd.read_parquet(d / "cost_ledger.parquet")
    rows = Spend(P["spend"]).rows()
    checks["ledger_matches_spend"] = abs(float(L["cost_usd"].sum()) - sum(r["usd"] for r in rows
                                                                          if r["run_id"] == m["run_id"])) < 1e-6
    checks["within_budget"] = Spend(P["spend"]).total() <= BUDGET_USD + 1e-9
    return {"run_id": m["run_id"], "failed": [k for k, v in checks.items() if not v], "checks": checks,
            "stats": m["stats"], "spent_usd": Spend(P["spend"]).total()}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="full_llm")
    ap.add_argument("cmd", choices=["dry-run", "count-tokens", "run", "verify"])
    ap.add_argument("--live", action="store_true", help="allow paid requests (run)")
    ap.add_argument("--data-dir", default=str(proc.DATA_DIR))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    dd = Path(a.data_dir)
    if a.cmd == "dry-run":
        r = dry_run(dd)
    elif a.cmd == "count-tokens":
        r = count_tokens(dd)
    elif a.cmd == "run":
        r = run(dd, live=a.live)
        r = {k: r[k] for k in ("run_id", "kept", "cost_this_run_usd", "stats", "usage", "budget", "validation")
             if k in r}
    else:
        r = verify(dd)
    print(json.dumps(r, indent=1, default=str))
    if a.cmd == "verify" and r["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
