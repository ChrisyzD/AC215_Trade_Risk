"""Full-LLM baseline stability (Development): the same request with other seeds, and with shuffled article order.

Reuses the baseline unchanged: the pinned inputs (full_llm.load_inputs), the system prompt `cluster-full-llm-v1`,
schema, model settings, validation and the one repair. Two experiments, defined before any run:

- S1 seeds: the baseline prompt byte for byte; only the generation seed differs (216, 217, 218).
- S2 order: the articles in a seeded random order (mentions keep their order within an article), seed 215. The
  prompt's first line says the order is random instead of chronological; the system prompt is unchanged. S2 is a
  separate experiment: it changes the user prompt, not the event definition.

Runs go to their own namespace (events/clustering/full_llm_stability/), with their own spend ledger and budget, so
the baseline's selected run and ledger are untouched. Agreement between runs is measured on the clusterings alone
(ARI and B-cubed between partitions), and each run can be scored with event_eval like any STUDENT_ASSIGNMENTS run.

    python -m trade_risk_processor.event_cluster.full_llm_stability plan | run --live --exp S1 | agreement
"""

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_cluster import full_llm as fl
from trade_risk_processor.event_data import config as econfig
from trade_risk_processor.event_data import llm, schema
from trade_risk_processor.event_protocol import contracts

OUT_REL = "events/clustering/full_llm_stability"
BUDGET_USD = 1.50            # this namespace only; each request first reserves its worst case (32,768 output tokens)
EXPERIMENTS = {
    "S1": [{"seed": 216, "shuffle": None}, {"seed": 217, "shuffle": None}, {"seed": 218, "shuffle": None}],
    "S2": [{"seed": 215, "shuffle": 1}, {"seed": 215, "shuffle": 2}],
}
BASELINE = {"run_id": "20261114T021546347242Z-54749a",
            "observed": {"prompt_tokens": 21783, "output_tokens": 3646, "usd": 0.060020}}   # its first attempt
CHRONO = "ordered by the time each article was first seen"
RANDOM = "in a random order (not chronological)"


def inputs(data_dir: Path, shuffle: int | None) -> tuple[dict, str]:
    inp = fl.load_inputs(data_dir)
    if shuffle is None:
        return inp, fl.render(inp)
    arts = list(inp["articles"])
    random.Random(shuffle).shuffle(arts)
    inp = inp | {"articles": arts, "mentions": [m for a in arts for m in a["mentions"]]}
    prompt = fl.render(inp)
    if CHRONO not in prompt:
        raise SystemExit("the baseline prompt header changed; S2 must be redefined")
    return inp, prompt.replace(CHRONO, RANDOM, 1)


def settings_for(seed: int) -> dict:
    return {**fl.SETTINGS, "seed": seed}


def request(prompt: str, seed: int) -> dict:
    return fl.request(prompt) | {"settings": settings_for(seed)}


class GuardedClient(fl.GuardedClient):
    def generate(self, system, prompt, schema_, settings):
        worst = fl.worst_case_usd(system, prompt, self.p)
        spent = self.spend.total()
        if spent + worst > self.limit + 1e-9:
            raise fl.BudgetStop(f"402 not sent: spent {spent} USD + worst case {worst} > budget {self.limit}")
        base = {"run_id": self.run_id, "at": runs.now(), "worst_case_usd": worst,
                "request_key": llm.request_key(request(prompt, settings["seed"]))}
        self.sent += 1
        t0 = time.monotonic()
        try:
            r = self.inner.generate(system, prompt, schema_, settings)
        except Exception as e:
            code = llm._status_code(e)
            usd = 0.0 if code in fl.NOT_BILLED else worst
            self.spend.add(base | {"outcome": "error", "code": code, "error": f"{type(e).__name__}: {e}"[:300],
                                   "usd": usd, "basis": "not_billed" if usd == 0 else "unknown_outcome_worst_case"})
            raise
        usd, basis = fl.charge(r.get("usage"), worst, self.p)
        self.spend.add(base | {"outcome": "answered", "usd": usd, "basis": basis, "usage": r.get("usage"),
                               "latency_ms": round((time.monotonic() - t0) * 1000)})
        return r


def paths(data_dir: Path) -> dict:
    o = Path(data_dir) / OUT_REL
    return {"out": o, "cache": o / "llm_cache", "spend": o / "spend_ledger.jsonl"}


def plan(data_dir: Path) -> dict:
    P = paths(data_dir)
    cache, p = llm.Cache(P["cache"]), fl.price_today()
    rows = []
    for exp, cfgs in EXPERIMENTS.items():
        for c in cfgs:
            inp, prompt = inputs(data_dir, c["shuffle"])
            rows.append({"experiment": exp, **c, "prompt_sha256": fl._sha(prompt),
                         "same_prompt_as_baseline": prompt == fl.render(fl.load_inputs(data_dir)),
                         "est_input_tokens": fl.est_input_tokens(fl.SYSTEM, prompt),
                         "worst_case_usd": fl.worst_case_usd(fl.SYSTEM, prompt, p),
                         "cached": cache.get(llm.request_key(request(prompt, c["seed"]))) is not None})
    n = len(rows)
    obs = BASELINE["observed"]["usd"]
    spent = fl.Spend(P["spend"]).total()
    return {"requests": n, "max_requests_with_repair": 2 * n, "runs": rows, "price_per_1m": p,
            "expected_usd": {"no_repair": round(n * obs, 4), "every_run_repaired": round(2 * n * obs, 4)},
            "basis": f"baseline run {BASELINE['run_id']} first attempt: {BASELINE['observed']}",
            "budget_usd": BUDGET_USD, "spent_usd": spent,
            "note": "each request reserves its worst case (2 x 32,768 output tokens) before it is sent; the run "
                    "stops before a request that could pass the budget"}


def _published(data_dir: Path, exp: str, cfg: dict) -> Path | None:
    out = paths(data_dir)["out"]
    for rid in runs.history(out):
        m = json.loads((runs.run_dir(out, rid) / runs.MANIFEST).read_text())
        if m.get("experiment") == exp and m.get("config") == cfg:
            return runs.run_dir(out, rid)
    return None


def run_one(data_dir: Path, exp: str, cfg: dict, live: bool, client_factory=None) -> dict:
    P = paths(data_dir)
    done = _published(data_dir, exp, cfg)
    if done is not None:               # one published run per configuration; replays go through `verify`
        return {"experiment": exp, **cfg, "published": True, "kept": True, "run_id": done.name,
                "cost_this_run_usd": 0.0}
    inp, prompt = inputs(data_dir, cfg["shuffle"])
    cache, spend, p = llm.Cache(P["cache"]), fl.Spend(P["spend"]), fl.price_today()
    run_id = runs.new_run_id()
    first = cache.get(llm.request_key(request(prompt, cfg["seed"])))
    if not live and first is None:
        raise SystemExit(f"{exp} {cfg}: not cached; pass --live after approval")
    client = GuardedClient((client_factory or fl.make_client)(), spend, BUDGET_USD, p, run_id) if live else None
    attempts, extra, final, t0 = [], "", None, time.monotonic()
    for attempt in range(1 + fl.REPAIR_ATTEMPTS):
        req = request(prompt + extra, cfg["seed"])
        try:
            rec, cached = llm.ask(client, req, fl.LLMClustering, cache, fl.CALL)
        except Exception as e:
            attempts.append({"attempt": attempt, "status": "api_error", "error": f"{type(e).__name__}: {e}"[:300]})
            if isinstance(e, fl.BudgetStop):
                break
            continue
        out, errs = fl.parse(rec.get("text"))
        flags = {}
        if out is not None:
            errs, _, flags = fl.validate(out, inp["mentions"])
        if rec.get("finish_reason") == "MAX_TOKENS":
            errs = ["finish_reason MAX_TOKENS"] + errs
        u = rec.get("usage") or {}
        attempts.append({"attempt": attempt, "status": "invalid" if errs else "valid", "from_cache": cached,
                         "errors": errs, "request_key": llm.request_key(req), "model_version": rec.get("model_version"),
                         "prompt_tokens": u.get("prompt_tokens"), "output_tokens": u.get("output_tokens"),
                         "thinking_tokens": u.get("thinking_tokens"), "latency_ms": rec.get("latency_ms")})
        if not errs:
            final = (out, flags, rec)
            break
        extra = fl.feedback(errs)
    this_run = round(sum(r["usd"] for r in spend.rows() if r["run_id"] == run_id), 6)
    if final is None:
        return {"experiment": exp, **cfg, "published": False, "attempts": attempts, "cost_this_run_usd": this_run}
    out, flags, rec = final
    b = fl.build(out, inp, flags)
    by_id = {m["mention_id"]: m for m in inp["mentions"]}
    st = {**cfg, "experiment": exp}
    cfp = runs.fingerprint({"settings": settings_for(cfg["seed"]), "shuffle": cfg["shuffle"],
                            "system_sha256": fl.system_sha(), "schema_sha256": fl.schema_sha()})
    now = pd.Timestamp(datetime.now(timezone.utc))
    sa = [{"run_id": run_id, "extraction_run_id": fl.PINS["extraction"]["run_id"],
           "model_mention_id": d["model_mention_id"], "article_id": d["article_id"],
           "canonical_event_id": d["canonical_event_id"],
           "supporting_chunk_ids": by_id[d["model_mention_id"]]["chunk_ids"],
           "method": fl.METHOD, "decision_source": "llm", "model_name": fl.SETTINGS["model"],
           "model_version": rec.get("model_version") or fl.SETTINGS["model"], "prompt_version": fl.PROMPT_VERSION,
           "config_fingerprint": cfp, "confidence": None,
           "decided_at_stream_time": pd.Timestamp(by_id[d["model_mention_id"]]["crawl_time"]), "created_at": now}
          for d in b["decisions"]]
    tmp = runs.begin(P["out"], run_id)
    try:
        df = pd.DataFrame(sa, columns=contracts.STUDENT_ASSIGNMENTS.names)
        pq.write_table(schema.table(df, contracts.STUDENT_ASSIGNMENTS), tmp / "student_assignments.parquet")
        outputs = {"student_assignments.parquet": {"rows": len(df),
                                                   "sha256": runs.sha256(tmp / "student_assignments.parquet")}}
        ok = [a for a in attempts if a["status"] != "api_error"]
        manifest = {"dataset": "full_llm_stability", "method": fl.METHOD, "run_id": run_id, "created_at": runs.now(),
                    "code_version": proc.CODE_VERSION, "pins": inp["pins"], "experiment": exp, "config": cfg,
                    "baseline_run": BASELINE["run_id"], "settings": settings_for(cfg["seed"]),
                    "prompt_version": fl.PROMPT_VERSION, "system_sha256": fl.system_sha(),
                    "schema_sha256": fl.schema_sha(), "prompt_sha256": fl._sha(prompt),
                    "same_prompt_as_baseline": cfg["shuffle"] is None, "config_fingerprint": cfp, "live": live,
                    "attempts": attempts, "cost_this_run_usd": this_run,
                    "usage": {k: int(sum(a.get(k) or 0 for a in ok))
                              for k in ("prompt_tokens", "output_tokens", "thinking_tokens")},
                    "latency_ms": [a["latency_ms"] for a in ok if a.get("latency_ms") is not None],
                    "wall_seconds": round(time.monotonic() - t0, 3),
                    "stats": fl.stats(b["clusters"], b["decisions"], b["relations"]) | st, "outputs": outputs}
        runs.publish(P["out"], tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return {"experiment": exp, **cfg, "published": True, "run_id": run_id, "cost_this_run_usd": this_run,
            "clusters": manifest["stats"]["clusters"]}


def verify(data_dir: Path) -> dict:
    """Offline: each published run against its manifest, and its assignments rebuilt from the cached valid answer."""
    P = paths(data_dir)
    cache = llm.Cache(P["cache"])
    out = []
    for rid in runs.history(P["out"]):
        d = runs.run_dir(P["out"], rid)
        m = json.loads((d / runs.MANIFEST).read_text())
        inp, prompt = inputs(data_dir, m["config"]["shuffle"])
        last = [a for a in m["attempts"] if a["status"] == "valid"][-1]
        rec = cache.get(last["request_key"])
        parsed, errs = fl.parse(rec.get("text") if rec else None)
        flags = {}
        if parsed is not None:
            errs, _, flags = fl.validate(parsed, inp["mentions"])
        S = pd.read_parquet(d / "student_assignments.parquet")
        rebuilt = {x["model_mention_id"]: x["canonical_event_id"] for x in fl.build(parsed, inp, flags)["decisions"]} \
            if parsed is not None and not errs else None
        out.append({"run_id": rid, "experiment": m["experiment"], "config": m["config"],
                    "outputs_valid": runs.valid(d, m), "prompt_unchanged": fl._sha(prompt) == m["prompt_sha256"],
                    "cached_answer_revalidates": rebuilt is not None,
                    "assignments_rebuild": rebuilt == dict(zip(S["model_mention_id"], S["canonical_event_id"])),
                    "pins_unchanged": inp["pins"] == m["pins"]})
    spend = fl.Spend(P["spend"])
    return {"runs": out, "ledger_requests": len(spend.rows()), "spent_usd": spend.total(),
            "within_budget": spend.total() <= BUDGET_USD + 1e-9,
            "failed": [r["run_id"] for r in out if not all(v for k, v in r.items() if isinstance(v, bool))]}


def agreement(data_dir: Path) -> dict:
    """Pairwise partition agreement between the baseline and every stability run (no reference labels)."""
    from trade_risk_processor.event_eval import metrics
    base = Path(data_dir) / "events/clustering/full_llm/runs" / BASELINE["run_id"]
    parts = {"baseline": base}
    out = paths(data_dir)["out"]
    for rid in runs.history(out):
        m = json.loads((runs.run_dir(out, rid) / runs.MANIFEST).read_text())
        parts[f"{m['experiment']}:seed{m['config']['seed']}:shuffle{m['config']['shuffle']}"] = runs.run_dir(out, rid)
    lab = {k: dict(pd.read_parquet(v / "student_assignments.parquet")[["model_mention_id", "canonical_event_id"]]
                   .itertuples(index=False)) for k, v in parts.items()}
    names = list(lab)
    pairs = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = lab[names[i]], lab[names[j]]
            pairs.append({"a": names[i], "b": names[j], "ari": metrics.ari(a, b),
                          "bcubed_f1": metrics.bcubed(a, b)["f1"], "identical": a == b})
    return {"runs": {k: len(set(v.values())) for k, v in lab.items()}, "pairs": pairs}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="full_llm_stability")
    ap.add_argument("cmd", choices=["plan", "run", "agreement", "verify"])
    ap.add_argument("--exp", choices=list(EXPERIMENTS), action="append")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--data-dir", default=str(proc.DATA_DIR))
    a = ap.parse_args(argv)
    dd = Path(a.data_dir)
    if a.cmd == "plan":
        r = plan(dd)
    elif a.cmd == "agreement":
        r = agreement(dd)
    elif a.cmd == "verify":
        r = verify(dd)
    else:
        r = [run_one(dd, e, c, a.live) for e in (a.exp or list(EXPERIMENTS)) for c in EXPERIMENTS[e]]
    print(json.dumps(r, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
