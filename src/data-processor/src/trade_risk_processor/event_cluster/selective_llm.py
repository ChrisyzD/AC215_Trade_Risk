"""B1: BGE-small candidate retrieval + selective Gemini adjudication (Development, experimental).

The mentions are the Full-LLM baseline's input (`full_llm.load_inputs`: the pinned Development extraction, the
protocol's development partition); the vectors are embed_baseline's BGE-small embeddings of those mentions (pinned by
the inputs fingerprint and the embeddings SHA-256). Nothing here reads a reference label, a Locked run or event_eval.

Online, in stream order (crawl time, article id, mention index), for each mention q:
1. Retrieve its top-K earlier mentions by cosine (ties by mention id). A candidate whose cluster already holds a
   mention of q's article is ineligible (guidelines M4: the mentions of one article are different developments).
2. Route on the best eligible cosine s:
   - s >= accept_hi                -> join that candidate's cluster (decision_source "encoder");
   - no eligible candidate >= reject_lo -> start a new cluster ("encoder");
   - otherwise                      -> one Gemini request: q against the candidate clusters with a member >= reject_lo
     (at most max_clusters, by best cosine), each shown by its members most similar to q.
3. Gemini labels every candidate cluster SAME_EVENT / RELATED_EVENT / DIFFERENT_EVENT / UNCERTAIN under the same
   event-identity rules as the Full-LLM prompt (copied verbatim from full_llm.SYSTEM). q joins the SAME_EVENT
   cluster (several: the most similar one, flagged); otherwise it starts a new cluster. UNCERTAIN never merges.
   RELATED_EVENT links are kept as cluster relations. The model is not asked for a confidence; its label is a
   decision of the method, never ground truth.
4. A request that fails, stays invalid after one repair, or would exceed the budget leaves q in a new cluster,
   flagged `llm_unavailable` (conservative: no merge without a decision).

Cost: every HTTP request first reserves its worst case (input from characters plus a margin, 2 x max_output_tokens
at the output price) against the namespace's append-only spend ledger and BUDGET_USD. Responses are cached by the
hash of the whole request, so a replay without --live costs nothing and reproduces the run.

    python -m trade_risk_processor.event_cluster.selective_llm plan | run [--live] [--budget USD]
"""

import argparse
import hashlib
import json
import logging
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, Field, ValidationError

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_cluster import embed_baseline as eb
from trade_risk_processor.event_cluster import full_llm
from trade_risk_processor.event_data import config as econfig
from trade_risk_processor.event_data import llm, schema
from trade_risk_processor.event_protocol import contracts

log = logging.getLogger(__name__)

METHOD = "encoder_selective_llm"            # contracts.STUDENT_METHODS
PROMPT_VERSION = "selective-llm-v1"
OUT_REL = "events/clustering/selective_llm"
INPUTS_REL = "events/clustering/bge_small/inputs/558e62bc62216eb0"      # embed_baseline inputs + BGE-small vectors
INPUTS_FINGERPRINT = "558e62bc62216eb0"
EMBEDDINGS_SHA256 = "5e115d030eafcde3108dd7636a4220066ff4607e462b3f673e0e3928690aeff9"

# Routing. Chosen from the B0 sweep on Development (variant `desc`; no impure cluster at cosine >= 0.65, the
# original-matching plateau ended at 0.875): in-sample, disclosed in every report.
ROUTING = {"variant": "desc", "k": 10, "accept_hi": 0.85, "reject_lo": 0.65, "max_clusters": 5,
           "members_shown": 2, "same_article": True, "on_llm_failure": "new_cluster"}
SETTINGS = {"model": "gemini-3.8-flash", "seed": 215, "thinking_level": "LOW", "max_output_tokens": 2048}
PROVIDER = "vertex"
CALL = {"api_attempts": 2, "backoff_s": 4.0}
REPAIR_ATTEMPTS = 1
BUDGET_USD = 1.00
BUDGET_RULE = {"chars_per_token": 4.0, "input_margin": 0.25, "worst_output_factor": 2}
MAX_CHUNK_CHARS = 700
MAX_CHUNKS = 2
EST_OUTPUT = {"base": 40, "per_candidate": 60}        # tokens, for the plan only (thinking LOW: 0 in the baseline)

_RULES_START, _RULES_END = "SAME EVENT: merge only when all four match", "UNCERTAINTY\n"
RULES = full_llm.SYSTEM[full_llm.SYSTEM.index(_RULES_START):full_llm.SYSTEM.index(_RULES_END)].rstrip()

SYSTEM = f"""You decide whether a new trade-policy event mention reports the same underlying development as earlier
candidate events in a news-event clustering system. An earlier step extracted each mention from one news article; a
mention describes one concrete development. You receive the NEW mention and up to five CANDIDATE events (C1, C2, ...),
each shown by one or two of its mentions, with article metadata and the article text chunks that support them.

The event-identity rules are those of the full clustering task:

{RULES}

TASK
For every candidate, give exactly one relation between the NEW mention and that candidate event:
- SAME_EVENT: all four SAME EVENT conditions hold.
- RELATED_EVENT: the same concrete thread but a different development (see DO NOT MERGE).
- DIFFERENT_EVENT: only a shared theme, country, product or instrument type, or nothing in common.
- UNCERTAIN: the text lacks the detail (actor, action, object or time) to decide. Never force a SAME_EVENT.
Several candidates may be RELATED_EVENT; normally at most one is SAME_EVENT.

OUTPUT (JSON, following the schema): decisions, one per candidate in the order given, each with the candidate label
copied verbatim ("C1", ...), the relation, and a one-sentence reason naming the actor, action and object that decide."""


class Decision(BaseModel):
    candidate: str = Field(description='the candidate label, "C1", "C2", ...')
    relation: Literal["SAME_EVENT", "RELATED_EVENT", "DIFFERENT_EVENT", "UNCERTAIN"]
    reason: str = Field(description="one sentence")


class Adjudication(BaseModel):
    decisions: list[Decision]


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def schema_sha() -> str:
    return _sha(json.dumps(Adjudication.model_json_schema(), sort_keys=True))


def system_sha() -> str:
    return _sha(PROMPT_VERSION + SYSTEM)


def request(prompt: str, settings: dict = SETTINGS) -> dict:
    return {"provider": PROVIDER, "location": econfig.LLM["location"], "settings": dict(settings),
            "prompt_version": PROMPT_VERSION, "schema_sha256": schema_sha(), "system": SYSTEM, "prompt": prompt}


# ---------------------------------------------------------------- inputs (Development only, pinned)


def load(data_dir: Path) -> dict:
    """The pinned Development mentions with their articles and evidence, and their BGE-small vectors."""
    data_dir = Path(data_dir)
    inp = full_llm.load_inputs(data_dir)            # pins, development partition, text hashes
    d = data_dir / INPUTS_REL
    T, info, E = eb.load_embeddings(d)
    if info["fingerprint"] != INPUTS_FINGERPRINT or E["info"]["embeddings_sha256"] != EMBEDDINGS_SHA256:
        raise SystemExit("embedding inputs differ from the pinned fingerprint / SHA-256")
    if runs.sha256(d / "embeddings.npz") != EMBEDDINGS_SHA256:
        raise SystemExit("embeddings.npz differs from its pinned SHA-256")
    if info["mention_ids_sha256"] != inp["mention_ids_sha256"] or info["pins"] != inp["pins"]:
        raise SystemExit("embedding inputs were made from other mentions or pins")
    arts = {a["article_id"]: a for a in inp["articles"]}
    by_id = {m["mention_id"]: m for m in inp["mentions"]}
    return {"inp": inp, "T": T, "E": E, "info": info, "arts": arts, "by_id": by_id}


# ---------------------------------------------------------------- prompt


def _mention_block(m: dict, art: dict) -> list[str]:
    ev = dict(art["evidence"])
    lines = [f"  article: {art['title']} | source: {art['source']} | first_seen: {art['first_seen']} | "
             f"page_date: {art['page_date'] or 'unknown'}",
             f"  description: {m['description']}",
             f"  modality={m['modality']} | event_date={m['event_date'] or 'not stated'} | "
             f"effective_date={m['effective_date'] or 'not stated'}"]
    for c in m["chunk_ids"][:MAX_CHUNKS]:
        lines.append(f"  evidence: {ev.get(c, '')[:MAX_CHUNK_CHARS]}")
    return lines


def render(q: dict, cands: list[tuple[str, list[dict]]], arts: dict) -> str:
    out = ["NEW mention:"] + _mention_block(q, arts[q["article_id"]]) + ["", "CANDIDATE events:"]
    for label, members in cands:
        out.append(f"{label}:")
        for m in members:
            out += _mention_block(m, arts[m["article_id"]])
    return "\n".join(out) + "\n"


def parse(text: str | None, labels: list[str]) -> tuple[dict[str, Decision] | None, list[str]]:
    if not text:
        return None, ["empty answer"]
    try:
        out = Adjudication.model_validate_json(text)
    except ValidationError as e:
        return None, [f"schema: {e.errors()[0]['msg']}"]
    got = [d.candidate for d in out.decisions]
    errs = []
    if sorted(got) != sorted(labels) or len(got) != len(set(got)):
        errs.append(f"decisions must cover exactly {labels} once each, got {got}")
    return ({d.candidate: d for d in out.decisions} if not errs else None), errs


def feedback(errors: list[str]) -> str:
    return ("\n\nYOUR PREVIOUS ANSWER WAS INVALID\n" + "\n".join(f"- {e}" for e in errors) +
            "\nAnswer again: one decision per candidate label, each label exactly once.")


# ---------------------------------------------------------------- cost guard


def price_today() -> dict:
    p = llm.price(SETTINGS["model"], runs.now()[:10], econfig.PRICING[PROVIDER])
    if p is None:
        raise SystemExit(f"no {PROVIDER} price for {SETTINGS['model']}: the budget cannot be enforced")
    return p


def est_input_tokens(prompt: str) -> int:
    return round((len(SYSTEM) + len(prompt)) / BUDGET_RULE["chars_per_token"])


def worst_case_usd(prompt: str, p: dict) -> float:
    tin = est_input_tokens(prompt) * (1 + BUDGET_RULE["input_margin"])
    tout = BUDGET_RULE["worst_output_factor"] * SETTINGS["max_output_tokens"]
    return round((tin * p["input"] + tout * p["output"]) / 1e6, 6)


class GuardedClient:
    """Reserves each request's worst case against the spend ledger before sending it; charges observed usage."""

    def __init__(self, inner, spend: full_llm.Spend, limit: float, p: dict, run_id: str):
        self.inner, self.spend, self.limit, self.p, self.run_id = inner, spend, limit, p, run_id
        self.sent = 0

    def generate(self, system, prompt, schema_, settings):
        worst = worst_case_usd(prompt, self.p)
        spent = self.spend.total()
        if spent + worst > self.limit + 1e-9:
            raise full_llm.BudgetStop(f"402 not sent: spent {spent} USD + worst case {worst} > budget {self.limit}")
        base = {"run_id": self.run_id, "at": runs.now(), "worst_case_usd": worst,
                "request_key": llm.request_key(request(prompt, settings))}
        self.sent += 1
        t0 = time.monotonic()
        try:
            r = self.inner.generate(system, prompt, schema_, settings)
        except Exception as e:
            code = llm._status_code(e)
            usd = 0.0 if code in full_llm.NOT_BILLED else worst
            self.spend.add(base | {"outcome": "error", "code": code, "error": f"{type(e).__name__}: {e}"[:300],
                                   "usd": usd, "basis": "not_billed" if usd == 0 else "unknown_outcome_worst_case"})
            raise
        usd, basis = full_llm.charge(r.get("usage"), worst, self.p)
        self.spend.add(base | {"outcome": "answered", "usd": usd, "basis": basis, "usage": r.get("usage"),
                               "latency_ms": round((time.monotonic() - t0) * 1000)})
        return r


# ---------------------------------------------------------------- the online procedure


def _order(T: pd.DataFrame) -> list[int]:
    return eb.stream_order(T)


def cluster(D: dict, adjudicate, routing: dict = ROUTING) -> dict:
    """Run the online procedure. adjudicate(prompt, labels) -> (decisions | None, call_record | None)."""
    T, X = D["T"], D["E"][routing["variant"]]
    S = X @ X.T
    order = _order(T)
    ids = list(T["mention_id"])
    lab: dict[int, int] = {}
    members: dict[int, list[int]] = {}
    rows, calls, relations = [], [], []
    for pos, i in enumerate(order):
        q = D["by_id"][ids[i]]
        top = sorted(order[:pos], key=lambda j: (-float(S[i, j]), ids[j]))[:routing["k"]]

        def eligible(j):
            return not (routing["same_article"] and any(T.at[m, "article_id"] == T.at[i, "article_id"]
                                                         for m in members[lab[j]]))

        el = [j for j in top if eligible(j)]
        best = float(S[i, el[0]]) if el else None
        rec = {"model_mention_id": ids[i], "article_id": T.at[i, "article_id"], "position": pos,
               "best_cosine": best, "best_candidate": ids[el[0]] if el else None,
               "n_retrieved": len(top), "n_eligible": len(el), "candidate_clusters": [], "relations": [],
               "flags": []}
        choice = None
        if best is not None and best >= routing["accept_hi"]:
            choice, rec["route"], rec["decision_source"] = lab[el[0]], "auto_accept", "encoder"
        else:
            band = [j for j in el if float(S[i, j]) >= routing["reject_lo"]]
            if not band:
                rec["route"], rec["decision_source"] = "auto_new", "encoder"
            else:
                cl = list(dict.fromkeys(lab[j] for j in band))[:routing["max_clusters"]]   # by best cosine
                cands = []
                for n, c in enumerate(cl, 1):
                    ms = sorted(members[c], key=lambda m: (-float(S[i, m]), ids[m]))[:routing["members_shown"]]
                    cands.append((f"C{n}", c, [D["by_id"][ids[m]] for m in ms],
                                  max(float(S[i, m]) for m in members[c])))
                prompt = render(q, [(lbl, ms) for lbl, _, ms, _ in cands], D["arts"])
                labels = [lbl for lbl, _, _, _ in cands]
                dec, call = adjudicate(prompt, labels)
                if call:
                    calls.append(call | {"model_mention_id": ids[i]})
                rec["route"], rec["decision_source"] = "llm", "llm"
                rec["candidate_clusters"] = [{"label": lbl, "members": [m["mention_id"] for m in ms],
                                              "max_cosine": round(s, 6),
                                              "relation": dec[lbl].relation if dec else None,
                                              "reason": dec[lbl].reason if dec else None}
                                             for lbl, _, ms, s in cands]
                if dec is None:
                    rec["flags"].append("llm_unavailable")
                else:
                    same = [(s, c) for lbl, c, _, s in cands if dec[lbl].relation == "SAME_EVENT"]
                    if len(same) > 1:
                        rec["flags"].append("multiple_same_event")
                    if same:
                        choice = sorted(same, key=lambda t: -t[0])[0][1]
                    if any(dec[lbl].relation == "UNCERTAIN" for lbl in labels):
                        rec["flags"].append("uncertain_candidate")
                    rec["relations"] = [(c, dec[lbl].relation) for lbl, c, _, _ in cands
                                        if dec[lbl].relation == "RELATED_EVENT"]
        if choice is None:
            choice = len(members)
            members[choice] = []
        lab[i] = choice
        members[choice].append(i)
        rows.append(rec)
    canon = {c: full_llm.canonical_id([ids[m] for m in ms]) for c, ms in members.items()}
    for r in rows:
        r["canonical_event_id"] = canon[lab[ids.index(r["model_mention_id"])]]
        for c, rel in r.pop("relations"):
            if canon[c] != r["canonical_event_id"]:
                relations.append({"event_a": r["canonical_event_id"], "event_b": canon[c], "relation": rel,
                                  "decided_for": r["model_mention_id"]})
    return {"decisions": rows, "calls": calls, "relations": relations, "clusters": len(members)}


# ---------------------------------------------------------------- adjudicators


def llm_adjudicator(client, cache: llm.Cache, settings: dict = SETTINGS):
    """Gemini through the cache (and the guarded client when live): one request plus at most one repair."""

    def adjudicate(prompt: str, labels: list[str]):
        extra, attempts = "", []
        for attempt in range(1 + REPAIR_ATTEMPTS):
            req = request(prompt + extra, settings)
            key = llm.request_key(req)
            try:
                rec, cached = llm.ask(client, req, Adjudication, cache, CALL)
            except Exception as e:
                attempts.append({"attempt": attempt, "request_key": key, "status": "api_error", "from_cache": False,
                                 "error": f"{type(e).__name__}: {e}"[:300]})
                break
            dec, errs = parse(rec.get("text"), labels)
            if rec.get("finish_reason") == "MAX_TOKENS":
                dec, errs = None, ["finish_reason MAX_TOKENS"] + errs
            u = rec.get("usage") or {}
            attempts.append({"attempt": attempt, "request_key": key, "from_cache": cached,
                             "status": "valid" if dec else "invalid", "errors": errs,
                             "model_version": rec.get("model_version"), "finish_reason": rec.get("finish_reason"),
                             "prompt_tokens": u.get("prompt_tokens"), "output_tokens": u.get("output_tokens"),
                             "thinking_tokens": u.get("thinking_tokens"), "latency_ms": rec.get("latency_ms"),
                             "raw_output": rec.get("text"), "prompt_sha256": _sha(prompt + extra)})
            if dec:
                return dec, {"attempts": attempts, "labels": labels}
            extra = feedback(errs)
        return None, {"attempts": attempts, "labels": labels}

    return adjudicate


def mock_adjudicator(policy: str):
    """Offline stand-in. Policies: all_same, all_different, first_same (C1 SAME, others DIFFERENT)."""

    def adjudicate(prompt: str, labels: list[str]):
        rel = {"all_same": lambda n: "SAME_EVENT", "all_different": lambda n: "DIFFERENT_EVENT",
               "first_same": lambda n: "SAME_EVENT" if n == 0 else "DIFFERENT_EVENT"}[policy]
        dec = {lbl: Decision(candidate=lbl, relation=rel(n), reason="mock") for n, lbl in enumerate(labels)}
        return dec, {"attempts": [{"attempt": 0, "status": "valid", "mock": policy,
                                   "est_input_tokens": est_input_tokens(prompt),
                                   "est_output_tokens": EST_OUTPUT["base"] + EST_OUTPUT["per_candidate"] * len(labels),
                                   "prompt_chars": len(prompt)}], "labels": labels}

    return adjudicate


# ---------------------------------------------------------------- plan (offline, no call)


def plan(data_dir: Path, routing: dict = ROUTING) -> dict:
    D = load(data_dir)
    p = price_today()
    out = {"routing": routing, "settings": SETTINGS, "prompt_version": PROMPT_VERSION, "system_sha256": system_sha(),
           "system_chars": len(SYSTEM), "price_per_1m": p, "budget_usd": BUDGET_USD,
           "mentions": len(D["T"]), "by_policy": {}}
    for pol in ("all_different", "first_same", "all_same"):
        r = cluster(D, mock_adjudicator(pol), routing)
        a = [c["attempts"][0] for c in r["calls"]]
        tin = sum(x["est_input_tokens"] for x in a)
        tout = sum(x["est_output_tokens"] for x in a)
        worst = sum(worst_case_usd("x" * (x["prompt_chars"]), p) for x in a)
        out["by_policy"][pol] = {
            "requests": len(a), "routes": dict(Counter(d["route"] for d in r["decisions"])),
            "candidate_clusters_per_request": dict(Counter(len(c["labels"]) for c in r["calls"])),
            "est_input_tokens": tin, "est_output_tokens": tout,
            "est_cost_usd": round((tin * p["input"] + tout * p["output"]) / 1e6, 6),
            "worst_case_usd_no_repair": round(worst, 6), "worst_case_usd_with_repairs": round(2 * worst, 6),
            "clusters": r["clusters"]}
    reqs = [v["requests"] for v in out["by_policy"].values()]
    out["requests_range"] = [min(reqs), max(reqs)]
    out["max_http_requests_with_repairs_and_retries"] = max(reqs) * (1 + REPAIR_ATTEMPTS) * CALL["api_attempts"]
    return out


# ---------------------------------------------------------------- run and publish


DECISIONS = pa.schema([
    pa.field("model_mention_id", pa.string(), False), pa.field("article_id", pa.string(), False),
    pa.field("position", pa.int32(), False), pa.field("route", pa.string(), False),
    pa.field("decision_source", pa.string(), False), pa.field("best_cosine", pa.float64()),
    pa.field("best_candidate", pa.string()), pa.field("n_retrieved", pa.int32(), False),
    pa.field("n_eligible", pa.int32(), False), pa.field("candidate_clusters_json", pa.string(), False),
    pa.field("flags", pa.list_(pa.string()), False), pa.field("canonical_event_id", pa.string(), False)])
CALLS = pa.schema([
    pa.field("model_mention_id", pa.string(), False), pa.field("attempt", pa.int32(), False),
    pa.field("request_key", pa.string()), pa.field("status", pa.string(), False), pa.field("from_cache", pa.bool_()),
    pa.field("model_version", pa.string()), pa.field("finish_reason", pa.string()),
    pa.field("prompt_tokens", pa.int64()), pa.field("output_tokens", pa.int64()),
    pa.field("thinking_tokens", pa.int64()), pa.field("latency_ms", pa.int64()), pa.field("prompt_sha256", pa.string()),
    pa.field("raw_output", pa.string()), pa.field("error", pa.string())])
RELATIONS = pa.schema([pa.field("event_a", pa.string(), False), pa.field("event_b", pa.string(), False),
                       pa.field("relation", pa.string(), False), pa.field("decided_for", pa.string(), False)])


def paths(data_dir: Path) -> dict:
    o = Path(data_dir) / OUT_REL
    return {"out": o, "cache": o / "llm_cache", "spend": o / "spend_ledger.jsonl"}


def run(data_dir: Path, live: bool = False, budget: float = BUDGET_USD, client_factory=None,
        routing: dict = ROUTING) -> dict:
    data_dir = Path(data_dir)
    if budget > BUDGET_USD:
        raise SystemExit(f"--budget {budget} above the hard cap BUDGET_USD {BUDGET_USD}; change it in code first")
    D = load(data_dir)
    P = paths(data_dir)
    cache, spend, p = llm.Cache(P["cache"]), full_llm.Spend(P["spend"]), price_today()
    run_id = runs.new_run_id()
    client = GuardedClient((client_factory or full_llm.make_client)(), spend, budget, p, run_id) if live else None
    spent_before = spend.total()
    t0 = time.monotonic()
    r = cluster(D, llm_adjudicator(client, cache), routing)
    wall = round(time.monotonic() - t0, 3)
    att = [a | {"model_mention_id": c["model_mention_id"]} for c in r["calls"] for a in c["attempts"]]
    this_run = round(sum(x["usd"] for x in spend.rows() if x["run_id"] == run_id), 6)
    failed = [d["model_mention_id"] for d in r["decisions"] if "llm_unavailable" in d["flags"]]
    if failed:
        # a partial run would be scored as if the method had decided; publish nothing (answers stay cached)
        hint = "pass --live after approval" if not live else "re-run to resume; answered requests are cached"
        raise SystemExit(f"{len(failed)} adjudications without a valid answer ({hint}); nothing published; "
                         f"spent this run {this_run} USD")
    ok = [a for a in att if a["status"] != "api_error"]
    tok = {k: int(sum(a.get(k) or 0 for a in ok)) for k in ("prompt_tokens", "output_tokens", "thinking_tokens")}
    new = {k: int(sum(a.get(k) or 0 for a in ok if not a.get("from_cache")))
           for k in ("prompt_tokens", "output_tokens", "thinking_tokens")}
    versions = sorted({a.get("model_version") for a in ok if a.get("model_version")})
    settings = {"routing": routing, "llm": {"provider": PROVIDER, "location": econfig.LLM["location"], **SETTINGS},
                "call": CALL, "repair_attempts": REPAIR_ATTEMPTS, "prompt_version": PROMPT_VERSION,
                "system_sha256": system_sha(), "schema_sha256": schema_sha(), "rules_sha256": _sha(RULES),
                "max_chunk_chars": MAX_CHUNK_CHARS, "max_chunks": MAX_CHUNKS,
                "encoder": {"model": eb.MODEL["name"], "snapshot": D["E"]["info"].get("snapshot")}}
    cfp = runs.fingerprint(settings)
    fp = runs.fingerprint({"pins": D["inp"]["pins"], "inputs": INPUTS_FINGERPRINT, "embeddings": EMBEDDINGS_SHA256,
                           "settings": settings, "calls": [(a.get("request_key"), a["status"]) for a in att]})
    cur = runs.current(P["out"])
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        return cur[1] | {"kept": True, "cost_this_run_usd": this_run}
    now = pd.Timestamp(datetime.now(timezone.utc))
    sa = []
    for d in r["decisions"]:
        m = D["by_id"][d["model_mention_id"]]
        by_llm = d["decision_source"] == "llm"
        ver = next((a.get("model_version") for a in att if a["model_mention_id"] == d["model_mention_id"]
                    and a.get("model_version")), None)
        sa.append({"run_id": run_id, "extraction_run_id": full_llm.PINS["extraction"]["run_id"],
                   "model_mention_id": d["model_mention_id"], "article_id": d["article_id"],
                   "canonical_event_id": d["canonical_event_id"], "supporting_chunk_ids": m["chunk_ids"],
                   "method": METHOD, "decision_source": "llm" if by_llm else "encoder",
                   "model_name": SETTINGS["model"] if by_llm else eb.MODEL["name"],
                   "model_version": (ver or SETTINGS["model"]) if by_llm else
                   (D["E"]["info"].get("snapshot") or "unknown"),
                   "prompt_version": PROMPT_VERSION if by_llm else None, "config_fingerprint": cfp,
                   "confidence": None, "decided_at_stream_time": pd.Timestamp(m["crawl_time"]), "created_at": now})
    src = econfig.PRICING_SOURCE[PROVIDER]
    n_req = len(r["calls"])
    ledger = [{"stage": "selective_llm_clustering", "run_id": run_id, "model": SETTINGS["model"],
               "n_calls": len(ok), "n_cached_calls": sum(bool(a.get("from_cache")) for a in ok),
               "n_articles": D["inp"]["n_input_articles"], "n_mentions": len(D["T"]),
               "input_tokens": new["prompt_tokens"], "output_tokens": new["output_tokens"],
               "thinking_tokens": new["thinking_tokens"], "compute_seconds": wall, "hardware": None,
               "cost_usd": this_run, "cost_kind": "observed", "pricing_source": src["url"],
               "pricing_checked": src["checked"], "price_input_per_1m": p["input"],
               "price_output_per_1m": p["output"],
               "note": "new spend of this run from the namespace ledger; cached calls cost nothing here"}]
    tmp = runs.begin(P["out"], run_id)
    try:
        outputs = {}

        def write(name, rows, sch):
            df = pd.DataFrame(rows, columns=sch.names)
            pq.write_table(schema.table(df, sch), tmp / name, compression="zstd")
            outputs[name] = {"rows": len(df), "sha256": runs.sha256(tmp / name)}

        write("student_assignments.parquet", sa, contracts.STUDENT_ASSIGNMENTS)
        write("decisions.parquet", [d | {"candidate_clusters_json": json.dumps(d["candidate_clusters"])}
                                    for d in r["decisions"]], DECISIONS)
        write("llm_calls.parquet", [{k: a.get(k) for k in CALLS.names} for a in att], CALLS)
        write("cluster_relations.parquet", r["relations"], RELATIONS)
        write("cost_ledger.parquet", ledger, contracts.COST_LEDGER)
        lat = [a["latency_ms"] for a in ok if a.get("latency_ms") is not None and not a.get("from_cache")]
        manifest = {
            "dataset": "selective_llm_clustering", "method": METHOD, "run_id": run_id, "created_at": runs.now(),
            "code_version": proc.CODE_VERSION,
            "pins": {**D["inp"]["pins"], "embedding_inputs": INPUTS_FINGERPRINT,
                     "embeddings_sha256": EMBEDDINGS_SHA256},
            "settings": settings, "config_fingerprint": cfp, "live": live,
            "pricing": {"source": src, "day": runs.now()[:10], "price_per_1m": p},
            "budget": {"limit_usd": budget, "hard_cap_usd": BUDGET_USD, "rule": BUDGET_RULE,
                       "spent_before_usd": spent_before, "spent_after_usd": spend.total(),
                       "cost_this_run_usd": this_run, "http_requests_sent": client.sent if client else 0},
            "usage": {"requests": n_req, "attempts": len(att), "tokens_all": tok, "tokens_new": new,
                      "model_versions": versions, "latency_ms_new": lat, "wall_seconds": wall},
            "stats": {"mentions": len(r["decisions"]), "clusters": r["clusters"],
                      "routes": dict(Counter(d["route"] for d in r["decisions"])),
                      "flags": dict(Counter(f for d in r["decisions"] for f in d["flags"])),
                      "relations": len(r["relations"])},
            "input_fingerprint": fp, "outputs": outputs}
        runs.publish(P["out"], tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest | {"kept": False, "cost_this_run_usd": this_run}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="selective_llm")
    ap.add_argument("cmd", choices=["plan", "run"])
    ap.add_argument("--live", action="store_true", help="allow paid requests (run)")
    ap.add_argument("--budget", type=float, default=BUDGET_USD, help=f"namespace limit, at most {BUDGET_USD}")
    ap.add_argument("--data-dir", default=str(proc.DATA_DIR))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    dd = Path(a.data_dir)
    r = plan(dd) if a.cmd == "plan" else run(dd, live=a.live, budget=a.budget)
    if a.cmd == "run":
        r = {k: r.get(k) for k in ("run_id", "kept", "cost_this_run_usd", "stats", "usage", "budget")}
    print(json.dumps(r, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
