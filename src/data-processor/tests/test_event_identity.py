"""Event identity reference v2, offline: budget, engine (resume, retries, truncation, malformed answers), candidates,
reconciliation and the whole plan-to-publish flow with fake annotators."""

import json
import multiprocessing
import os
import random
import re
import signal
import threading
import time

import pandas as pd
import pytest

from trade_risk_processor.event_identity import (budget, candidates, cohort, engine, pace, prompts, providers, qa, reconcile,
                                                 reference, supervise)
from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_reference.client import HTTPStatusError, UnknownOutcome

PCFG = {"kind": "vertex-gemini", "family": "f1", "model": "fake-1", "location": "global", "thinking": "HIGH",
        "max_output_tokens": 1000, "timeout_s": 1.0, "price": {"input": 1.0, "output": 1.0}, "price_source": "t"}
USAGE = {"prompt_tokens": 1000, "output_tokens": 500, "thinking_tokens": 500, "cached_tokens": 0, "total_tokens": 2000}
FAST = {"workers": 4, "backoff_s": 0.0, "circuit_pause_s": 0.0}


def resp(obj, fr="STOP", usage=USAGE):
    return {"text": obj if isinstance(obj, str) else json.dumps(obj), "finish_reason": fr, "model_version": "v",
            "response_id": "r", "usage": usage}


class Fake:
    """Answers with fn(body, n); counts calls."""

    def __init__(self, fn):
        self.fn, self.n, self.seen, self.mu = fn, 0, [], threading.Lock()

    def create(self, b):
        with self.mu:
            self.n += 1
            n = self.n
            self.seen.append(b["contents"])
        return self.fn(b, n)


def items(n, validate=lambda x: [] if "ok" in x else ["no ok"], split=None):
    return [{"id": f"i{k}", "system": "s", "contents": f"question {k}", "schema": {"type": "object"},
             "validate": validate, **({"split": split} if split else {})} for k in range(n)]


def eng(tmp_path, client, b, pcfg=PCFG, **s):
    return engine.Engine("fake", tmp_path, b, client=client, pcfg=pcfg, settings=FAST | s, sleep=lambda _: None)


# ---------------------------------------------------------------- budget


def test_budget_never_passes_the_limit_under_concurrency(tmp_path):
    with budget.Budget(tmp_path, "s", 1.0) as b:
        sent = []

        def go():
            for _ in range(50):
                try:
                    rid = b.reserve(0.03)
                except budget.Exhausted:
                    return
                assert b.spent() <= 1.0 + 1e-9
                time.sleep(random.random() / 1000)
                b.settle(rid, 0.02)
                sent.append(1)
        ts = [threading.Thread(target=go) for _ in range(16)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert b.spent() == pytest.approx(0.02 * len(sent)) and b.spent() <= 1.0
    rows = budget.rows(tmp_path / "ledger" / "s.jsonl")
    assert sum(r["event"] == "reserve" for r in rows) == sum(r["event"] == "settle" for r in rows) == len(sent)


def test_budget_orphans_are_charged_and_torn_lines_ignored(tmp_path):
    with budget.Budget(tmp_path, "s", 1.0) as b:
        b.reserve(0.4)
    with (tmp_path / "ledger" / "s.jsonl").open("a") as f:
        f.write('{"event": "reserve", "rid": "x"')
    with budget.Budget(tmp_path, "s", 1.0) as b:
        assert b.spent() == pytest.approx(0.4)
        with pytest.raises(budget.Exhausted):
            b.reserve(0.7)


def _hold(root, q):
    with budget.Budget(root, "s", 1.0):
        q.put("held")
        time.sleep(30)


def test_budget_one_process_per_scope_and_lock_survives_no_crash(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    p = ctx.Process(target=_hold, args=(tmp_path, q))
    p.start()
    assert q.get(timeout=30) == "held"
    with pytest.raises(SystemExit), budget.Budget(tmp_path, "s", 1.0):
        pass
    os.kill(p.pid, signal.SIGKILL)
    p.join()
    with budget.Budget(tmp_path, "s", 1.0) as b:      # the kernel released the killed process's lock
        assert b.spent() == 0


# ---------------------------------------------------------------- engine


def test_resume_after_interruption_repeats_no_answered_request(tmp_path):
    def stop_after_five(b, n):
        if n == 5:
            (tmp_path / "STOP").write_text("")
        return resp({"ok": 1})
    c1 = Fake(stop_after_five)
    with budget.Budget(tmp_path, "s", 10.0) as b:
        r = eng(tmp_path, c1, b, workers=1).run(items(20), "t")
        spent1 = b.spent()
    assert not r["complete"] and r["stop_reason"] == "stop requested" and c1.n == 5
    assert {f["status"] for f in r["failed"]} == {"stopped"} and len(r["failed"]) == 15
    (tmp_path / "STOP").unlink()
    c2 = Fake(lambda b, n: resp({"ok": 1}))
    with budget.Budget(tmp_path, "s", 10.0) as b:
        r = eng(tmp_path, c2, b).run(items(20), "t")
        assert b.spent() == pytest.approx(spent1 * 4)
    assert r["complete"] and c2.n == 15 and not set(c1.seen) & set(c2.seen)
    c3 = Fake(lambda b, n: resp({"ok": 1}))
    with budget.Budget(tmp_path, "s", 10.0) as b:
        assert eng(tmp_path, c3, b).run(items(20), "t")["complete"] and c3.n == 0


def test_killed_process_resumes_from_the_cache(tmp_path):
    """SIGKILL mid-run: answered requests stay cached, the one in flight is charged at its worst case."""
    ctx = multiprocessing.get_context("spawn")
    p = ctx.Process(target=_run_slow, args=(tmp_path,))
    p.start()
    cache = tmp_path / "cache" / "fake" / "responses"
    t0 = time.time()
    while time.time() - t0 < 60 and (not cache.exists() or len(list(cache.glob("*.json"))) < 3):
        time.sleep(0.05)
    os.kill(p.pid, signal.SIGKILL)
    p.join()
    had = len(list(cache.glob("*.json")))
    left = budget.rows(tmp_path / "ledger" / "s.jsonl")
    open_ = {x["rid"] for x in left if x["event"] == "reserve"} - {x["rid"] for x in left if x["event"] == "settle"}
    assert had >= 3 and len(open_) <= 1                 # 0 only when the kill fell between two requests
    c = Fake(lambda b, n: resp({"ok": 1}))
    with budget.Budget(tmp_path, "s", 10.0) as b:
        r = eng(tmp_path, c, b).run(items(10), "t")
    assert r["complete"] and c.n == 10 - had
    kinds = [x.get("kind") for x in budget.rows(tmp_path / "ledger" / "s.jsonl")]
    assert kinds.count("orphan_worst_case") == len(open_)


def test_a_crash_after_the_answer_never_loses_it(tmp_path, monkeypatch):
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, Fake(lambda b, n: resp({"ok": 1})), b, workers=1)

        def die(*a, **k):
            raise KeyboardInterrupt
        monkeypatch.setattr(b, "settle", die)
        with pytest.raises(KeyboardInterrupt):
            e.ask(providers.body(PCFG, "s", "question 0", {"type": "object"}), "i0", 0)
    c = Fake(lambda b, n: resp({"ok": 1}))
    with budget.Budget(tmp_path, "s", 10.0) as b:
        assert b.spent() > 0 and eng(tmp_path, c, b).run(items(1), "t")["complete"] and c.n == 0


def _run_slow(root):
    def slow(b, n):
        time.sleep(0.3)
        return resp({"ok": 1})
    with budget.Budget(root, "s", 10.0) as b:
        engine.Engine("fake", root, b, client=Fake(slow), pcfg=PCFG, settings=FAST | {"workers": 1}).run(items(10), "t")


def test_cache_key_covers_provider_model_prompt_schema_and_settings(tmp_path):
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, None, b)
        base = providers.body(PCFG, "sys", "q", {"a": 1})
        keys = {e.key(base)} | {e.key(providers.body(p, s, q, sc)) for p, s, q, sc in [
            (PCFG | {"model": "m2"}, "sys", "q", {"a": 1}), (PCFG | {"thinking": "LOW"}, "sys", "q", {"a": 1}),
            (PCFG | {"max_output_tokens": 5}, "sys", "q", {"a": 1}), (PCFG, "sys2", "q", {"a": 1}),
            (PCFG, "sys", "q2", {"a": 1}), (PCFG, "sys", "q", {"a": 2})]}
        k2 = eng(tmp_path, None, b, pcfg=PCFG | {"kind": "vertex-openapi"}).key(base)
    assert len(keys | {k2}) == 8


def test_partial_failures_recover_and_permanent_ones_are_listed(tmp_path):
    tries = {}

    def flaky(b, n):
        k = b["contents"]
        tries[k] = tries.get(k, 0) + 1
        if k == "question 1" and tries[k] < 3:
            raise HTTPStatusError(429, "busy")
        if k == "question 2" and tries[k] < 2:
            raise UnknownOutcome("timeout")
        if k == "question 3":
            raise HTTPStatusError(400, "bad request")
        return resp({"ok": 1})
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, Fake(flaky), b)
        r = e.run(items(5), "t")
    assert len(r["results"]) == 4 and [f["id"] for f in r["failed"]] == ["i3"] and e.stats["retries"] == 3
    kinds = [x.get("kind") for x in budget.rows(tmp_path / "ledger" / "s.jsonl") if x["event"] == "settle"]
    assert kinds.count("http_error") == 3 and kinds.count("unknown_outcome") == 1 and kinds.count("observed") == 4
    unk = [x for x in budget.rows(tmp_path / "ledger" / "s.jsonl") if x.get("kind") == "unknown_outcome"]
    assert unk[0]["usd"] == engine.worst_case(providers.body(PCFG, "s", "question 2", {"type": "object"}), PCFG) > 0
    assert json.loads((tmp_path / "failed_items.fake.t.jsonl").read_text())["status"] == "api_error"


def test_circuit_breaker_stops_a_dead_provider(tmp_path):
    def dead(b, n):
        raise HTTPStatusError(429, "exhausted")
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, Fake(dead), b, api_attempts=2, circuit_failures=2, circuit_max_pauses=1, workers=1)
        r = e.run(items(30), "t")
        assert b.spent() == 0
    assert r["stop_reason"].startswith("circuit breaker") and e.client.n < 20


def test_malformed_answer_is_reasked_once_then_failed(tmp_path):
    def fn(b, n):
        if "question 0" in b["contents"]:
            return resp({"ok": 1} if "not valid" in b["contents"] else "{broken")
        if "question 1" in b["contents"]:
            return resp({"wrong": 1})
        return resp("[1]" if "not valid" not in b["contents"] else '```json\n{"ok": 1}\n```')
    c = Fake(fn)
    with budget.Budget(tmp_path, "s", 10.0) as b:
        r = eng(tmp_path, c, b).run(items(3), "t")
    assert c.n == 6 and sorted(x["id"] for x in r["results"]) == ["i0", "i2"]
    assert r["failed"][0]["status"] == "invalid_output" and "no ok" in r["failed"][0]["error"]


def test_truncated_answer_splits_then_fails_when_it_cannot(tmp_path):
    M = [men(f"a{i}", 0) for i in range(5)]
    its = reference.pair_items(M, [("a4:m00", f"a{i}:m00") for i in range(4)], [], "pair")

    def fn(b, n):
        labs = re.findall(r"^C(\d+)", b["contents"], re.M)
        if len(labs) > 1:
            return resp("{", fr="MAX_TOKENS")
        return resp(pair_answer(labs, lambda i: "UNRELATED"))
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, Fake(fn), b)
        r = e.run(its, "pair")
        rel, _, _ = reference.read_pairs(r["results"])
        assert r["complete"] and len(rel) == 4 and e.stats["split"] == 3
        r = eng(tmp_path / "x", Fake(lambda b, n: resp("{", fr="MAX_TOKENS")), b).run(its, "pair")
    assert {f["status"] for f in r["failed"]} == {"truncated"} and len(r["failed"]) == 4


def test_budget_exhaustion_stops_new_requests(tmp_path):
    c = Fake(lambda b, n: resp({"ok": 1}))
    with budget.Budget(tmp_path, "s", 0.02) as b:
        r = eng(tmp_path, c, b, workers=8).run(items(50), "t")
        assert b.spent() <= 0.02
    assert 0 < c.n < 50 and r["stop_reason"].startswith("budget") and not r["complete"]


def test_offline_replay_writes_no_file_but_reads_the_cache(tmp_path):
    with budget.Budget(tmp_path, "s", 10.0) as b:
        eng(tmp_path, Fake(lambda b, n: resp({"ok": 1})), b).run(items(3), "t")
    before = {f: f.stat().st_mtime_ns for f in tmp_path.rglob("*") if f.is_file()}
    assert eng(tmp_path, None, reference.NoBudget()).run(items(4), "t")["failed"][0]["status"] == "offline"
    assert {f: f.stat().st_mtime_ns for f in tmp_path.rglob("*") if f.is_file()} == before


def test_auth_failure_and_unexpected_errors_stop_at_once(tmp_path):
    def denied(b, n):
        raise HTTPStatusError(401, "expired")
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, Fake(denied), b, workers=1)
        assert e.run(items(20), "t")["stop_reason"].startswith("auth") and e.client.n == 1 and b.spent() == 0

    def broken(b, n):
        raise RuntimeError("bug")
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = eng(tmp_path, Fake(broken), b, workers=1)
        r = e.run(items(20), "u")
        assert r["stop_reason"] == "unexpected RuntimeError" and e.client.n == 1 and not r["complete"]


def test_a_plan_limit_stops_at_once_without_retries(tmp_path):
    n = [0]

    def limited(b, k):
        n[0] += 1
        return providers.claude_response(json.dumps({"is_error": True, "result": "You've hit your 5-hour limit · resets 2:40am"}))
    with budget.Budget(tmp_path, "s", 10.0) as b:
        r = eng(tmp_path, Fake(limited), b, workers=1).run(items(20), "t")
        assert b.spent() == 0
    assert n[0] == 1 and r["stop_reason"].startswith("circuit: plan limit") and {f["status"] for f in r["failed"]} == {"stopped"}


def test_duplicate_work_items_are_refused(tmp_path):
    with budget.Budget(tmp_path, "s", 1) as b, pytest.raises(ValueError):
        eng(tmp_path, None, b).run(items(1) + items(1), "t")


# ---------------------------------------------------------------- providers


def test_openapi_usage_counts_reasoning_apart():
    r = providers.openapi_response({"model": "xai/g", "id": "1", "choices": [{"finish_reason": "length", "message": {
        "content": "{}"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 366,
                                      "completion_tokens_details": {"reasoning_tokens": 351}}})
    assert r["finish_reason"] == "MAX_TOKENS" and r["usage"]["thinking_tokens"] == 351
    assert engine.usage_cost(r["usage"], {"input": 1, "output": 1}) == pytest.approx(366e-6)


def test_claude_cli_response_and_limits():
    ok = {"is_error": False, "stop_reason": "end_turn", "structured_output": {"a": 1}, "modelUsage": {"claude-opus-5-5": {}},
          "usage": {"input_tokens": 2, "cache_creation_input_tokens": 8, "cache_read_input_tokens": 90, "output_tokens": 50,
                    "output_tokens_details": {"thinking_tokens": 40}}, "total_cost_usd": 0.01}
    r = providers.claude_response(json.dumps(ok))
    assert json.loads(r["text"]) == {"a": 1} and r["usage"]["prompt_tokens"] == 100
    assert (r["usage"]["output_tokens"], r["usage"]["thinking_tokens"]) == (10, 40)
    with pytest.raises(HTTPStatusError) as e:
        providers.claude_response(json.dumps({"is_error": True, "result": "usage limit reached"}))
    assert e.value.status == 429
    with pytest.raises(HTTPStatusError):
        providers.claude_response("not json", "boom", 1)


# ---------------------------------------------------------------- prompts


def test_pair_validation():
    good = pair_answer(["1", "2"], lambda i: "SAME_EVENT")
    assert prompts.check_pair(good, 2) == []
    assert prompts.check_pair({**good, "anchor_validity": "YES"}, 2)
    assert any("missing" in e for e in prompts.check_pair(good, 3))
    assert any("unknown" in e for e in prompts.check_pair(good, 1))
    two = {**good, "decisions": good["decisions"] + good["decisions"][:1]}
    assert any("more than one" in e for e in prompts.check_pair(two, 2))


def test_prompts_carry_no_hidden_field():
    m = men("a1", 0, partition="test", l3_instrument="import_barrier", l3_implementers=["US"], in_s1=True)
    m |= {"partition": "SECRET_PARTITION", "l3_instrument": "SECRET_L3", "extraction": "SECRET_RUN"}
    txt = prompts.pair(m, [m]) + prompts.catalog([m]) + prompts.adjudicate([("U1", [m])], [])
    assert "SECRET" not in txt and m["mention_id"] not in txt


def test_passage_picks_the_supporting_sentences_whole():
    c = ("The weather was fine. " * 40) + "The ministry raised duties on tiles to 30 percent. Buyers were surprised. " + "Filler text here. " * 40
    x = prompts.passage("The ministry raised duties on tiles to 30 percent", ["An unrelated first chunk about tourism.", c], 200)
    assert "raised duties on tiles to 30 percent." in x and len(x) <= 200 and not x.startswith("he ")
    assert prompts.passage("d", ["short chunk"], 200) == "short chunk"
    m = men("a", 0, desc="The ministry raised duties on tiles") | {"evidence": ["Intro about tourism. " * 60 + "The ministry raised duties on tiles."]}
    assert "raised duties on tiles." in prompts.mention(m, cfg.CANDIDATE_EVIDENCE).split("evidence:")[1]


# ---------------------------------------------------------------- candidates


def men(aid, idx, desc=None, day="20261026", partition="validation", title=None, **kw):
    r = {"mention_id": f"{aid}:m{idx:02d}", "id": f"{aid}:m{idx:02d}", "article_id": aid, "mention_index": idx,
         "partition": partition, "day": day, "in_s1": False, "description": desc or f"Country {aid} imposes duty {idx}",
         "modality": "actual", "is_primary": idx == 0, "salience_score": 3, "evidence_confidence": "high", "event_date": None,
         "effective_date": None, "chunk_ids": ["c"], "evidence": [f"evidence of {aid}"], "title": title or f"Title {aid}",
         "source_name": "s.com", "crawl_time": f"{day[:4]}-{day[4:6]}-{day[6:]}T00:00:00Z", "page_date": None,
         "gkg_record_id": "g", "extraction": "x", "l3_implementers": [], "l3_affected": [], "l3_instrument": None}
    return r | kw


def pair_answer(labels, rel, validity="VALID"):
    return {"anchor_validity": validity, "anchor_reason": "r",
            "decisions": [{"candidate": f"C{i}", "relation": rel(i), "reason": "why"} for i in labels]}


def test_mandatory_candidates_survive_any_soft_cap(monkeypatch):
    monkeypatch.setitem(cfg.CANDIDATES, "soft_cap", 1)
    M = [men("big", i, desc=f"shared words about steel tariffs number {i}") for i in range(6)]
    M += [men(f"x{i}", 0, desc=f"unrelated wheat quota {i}", day="20261116", partition="test") for i in range(6)]
    extra = {"catalog:a": [("big:m00", "x5:m00")]}
    C, D, rep = candidates.build(M, extra=extra)
    have = {tuple(sorted(p)) for p in zip(C["anchor"], C["candidate"])}
    for i in range(6):
        for j in range(i + 1, 6):
            assert tuple(sorted((f"big:m{i:02d}", f"big:m{j:02d}"))) in have
    assert ("big:m00", "x5:m00") in have
    row = C[(C["anchor"] == "x5:m00") & (C["candidate"] == "big:m00")].iloc[0]
    assert "catalog:a" in row["mandatory"] and row["cross_day"] and row["cross_partition"]
    assert rep["soft_dropped"] == len(D) > 0 and D["signals"].ne("").all()      # every truncation has its provenance


def test_candidates_are_deterministic_unique_and_anchor_is_later():
    M = [men(f"a{i}", 0, desc=f"EU duty on steel {i % 3}", day=d) for i, d in enumerate(["20261026"] * 6 + ["20261109"] * 6)]
    C1, _, _ = candidates.build(M)
    C2, _, _ = candidates.build(M)
    assert C1.equals(C2) and not C1.duplicated(["anchor", "candidate"]).any()
    pos = {m["id"]: i for i, m in enumerate(M)}
    assert all(pos[a] > pos[c] for a, c in zip(C1["anchor"], C1["candidate"]))


def test_audit_never_repeats_a_candidate():
    M = [men(f"a{i}", 0, desc=f"measure {i} on goods {i % 7}") for i in range(60)]
    C, _, _ = candidates.build(M)
    A = candidates.audit_sample(M, C, 10, 10, 10, "s")
    have = {tuple(sorted(p)) for p in zip(C["anchor"], C["candidate"])}
    assert len(A) and not {tuple(sorted(p)) for p in zip(A["anchor"], A["candidate"])} & have


# ---------------------------------------------------------------- reconciliation


def votes(**kw):
    """votes(A={("a","b"): "S"}, B=...) with S/R/T/U/? shorthand."""
    full = {"S": "SAME_EVENT", "R": "RELATED_EVENT", "T": "SAME_TOPIC", "U": "UNRELATED", "?": "UNCERTAIN"}
    return {n: {reconcile.key(*k): full[v] for k, v in d.items()} for n, d in kw.items()}


def test_consensus_needs_agreement_and_never_drops_a_missing_answer():
    j = votes(A={("a", "b"): "S", ("a", "c"): "S", ("b", "c"): "R", ("c", "d"): "?", ("d", "e"): "S"},
              B={("a", "b"): "S", ("a", "c"): "R", ("b", "c"): "T", ("c", "d"): "U"})
    exp = {k: {"A", "B"} for k in j["A"]}
    p = reconcile.consensus(j, exp)
    assert {k: v["decision"] for k, v in p.items()} == {
        ("a", "b"): "SAME", ("a", "c"): "CONTESTED", ("b", "c"): "DIFFERENT", ("c", "d"): "CONTESTED",
        ("d", "e"): "CONTESTED"}
    assert p[("d", "e")]["why"] == "missing:B" and p[("b", "c")]["relation"] == "RELATED_EVENT"


def test_contradictory_relations_are_detected_and_not_closed_transitively():
    ids = ["a", "b", "c", "d"]
    j = votes(A={("a", "b"): "S", ("b", "c"): "S", ("a", "c"): "R", ("c", "d"): "U"})
    p = reconcile.consensus(j, {k: {"A"} for k in j["A"]})
    tri = reconcile.contradictions(ids, p)
    assert [(t["pivot"], t["a"], t["c"]) for t in tri] == [("b", "a", "c")]
    U, cs = reconcile.cases(ids, p)
    assert ["a"] in U and ["b"] in U and ["c"] in U and len(cs) == 1
    g, st, un = reconcile.assign(U, cs, {})                      # no adjudication: kept apart, explicit
    assert len({g["a"], g["b"], g["c"]}) == 3 and st["a"] == "unresolved" and st["d"] == "agreed" and len(un) == 1
    assert reconcile.check(ids, g, st, p) == []
    ix = {tuple(u): i for i, u in enumerate(U)}
    ans = {0: {"groups": [[ix[("a",)], ix[("b",)]], [ix[("c",)]]], "uncertain": {ix[("c",)]}}}
    g, st, un = reconcile.assign(U, cs, ans)
    assert g["a"] == g["b"] != g["c"] and st["c"] == "ambiguous" and not un and reconcile.check(ids, g, st, p) == []


def test_every_pivot_of_a_contradiction_stands_alone():
    ids = list("abcde")
    j = votes(A={("a", "b"): "S", ("b", "c"): "S", ("a", "c"): "R", ("c", "d"): "S", ("d", "e"): "S", ("c", "e"): "R",
                 ("b", "d"): "U"})
    p = reconcile.consensus(j, {k: {"A"} for k in j["A"]})
    assert {t["pivot"] for t in reconcile.contradictions(ids, p)} >= {"b", "c", "d"}
    assert reconcile.units(ids, p) == [["a"], ["b"], ["c"], ["d"], ["e"]]


def test_units_do_not_depend_on_order():
    ids = [f"m{i}" for i in range(8)]
    rnd = random.Random(1)
    j = {reconcile.key(a, b): rnd.choice(["SAME_EVENT", "SAME_EVENT", "RELATED_EVENT"])
         for i, a in enumerate(ids) for b in ids[i + 1:] if rnd.random() < .6}
    p = reconcile.consensus({"A": j}, {k: {"A"} for k in j})
    ref = reconcile.units(ids, p)
    for s in range(5):
        x = ids[:]
        random.Random(s).shuffle(x)
        q = dict(sorted(p.items(), key=lambda kv: random.Random(s).random()))
        assert reconcile.units(sorted(x), q) == ref


def test_every_mention_ends_in_exactly_one_event_or_explicitly_unresolved():
    for seed in range(30):
        rnd = random.Random(seed)
        ids = [f"m{i:02d}" for i in range(14)]
        lab = ["SAME_EVENT", "RELATED_EVENT", "UNRELATED", "UNCERTAIN"]
        j = {n: {reconcile.key(a, b): rnd.choices(lab, [3, 3, 4, 1])[0] for i, a in enumerate(ids) for b in ids[i + 1:]
                 if rnd.random() < .35} for n in "AB"}
        p = reconcile.consensus(j, {k: {"A", "B"} for x in j.values() for k in x})
        U, cs = reconcile.cases(ids, p)
        assert sorted(m for u in U for m in u) == ids
        ans = {i: {"groups": [c["units"]], "uncertain": set()} for i, c in enumerate(cs) if rnd.random() < .5}
        g, st, un = reconcile.assign(U, cs, ans)
        assert set(g) == set(st) == set(ids) and reconcile.check(ids, g, st, p) == []
        assert {m for m, s in st.items() if s == "unresolved"} == {m for u in un for x in u["units"] for m in x}


def test_check_catches_broken_tables():
    ids = ["a", "b", "c"]
    p = reconcile.consensus(votes(A={("a", "b"): "S", ("b", "c"): "R"}), {("a", "b"): {"A"}, ("b", "c"): {"A"}})
    ok = dict.fromkeys(ids, "agreed")
    assert reconcile.check(ids, {"a": 0, "b": 0, "c": 1}, ok, p) == []
    assert reconcile.check(ids, {"a": 0, "b": 0}, ok, p)                          # a mention without an event
    assert reconcile.check(ids, {"a": 0, "b": 1, "c": 2}, ok, p)                  # a SAME pair lost
    assert reconcile.check(ids, {"a": 0, "b": 0, "c": 0}, ok, p)                  # a DIFFERENT pair merged


def test_oversize_case_is_unresolved_not_merged(monkeypatch):
    monkeypatch.setattr(cfg, "MAX_UNITS_PER_ADJUDICATION", 3)
    ids = [f"m{i}" for i in range(6)]
    j = votes(A={(ids[i], ids[i + 1]): "S" for i in range(5)}, B={(ids[i], ids[i + 1]): "R" for i in range(5)})
    p = reconcile.consensus(j, {k: {"A", "B"} for k in j["A"]})
    U, cs = reconcile.cases(ids, p)
    assert cs[0]["oversize"]
    g, st, un = reconcile.assign(U, cs, {0: {"groups": [cs[0]["units"]], "uncertain": set()}})
    assert len(set(g.values())) == 6 and set(st.values()) == {"unresolved"} and un[0]["why"] == "oversize"


def test_agreement_numbers():
    j = votes(A={("a", "b"): "S", ("a", "c"): "S", ("b", "c"): "R", ("a", "d"): "U"},
              B={("a", "b"): "S", ("a", "c"): "R", ("b", "c"): "R", ("a", "d"): "T"})
    g = reconcile.agreement(j["A"], j["B"])
    assert (g["same_x"], g["same_y"], g["same_both"]) == (2, 1, 1) and g["positive_agreement"] == pytest.approx(2 / 3)
    assert g["kappa_same"] == pytest.approx(0.5) and g["label_agreement"] == pytest.approx(.5)


# ---------------------------------------------------------------- whole flow


class Oracle:
    """A fake annotator that knows the truth, with a set of descriptions it gets wrong."""

    def __init__(self, truth, wrong=()):
        self.truth, self.wrong, self.n = truth, set(wrong), 0

    def create(self, b):
        self.n += 1
        t = b["contents"]
        if t.startswith("1. ["):
            rows = re.findall(r"^(\d+)\. \[.*?\] (.*?) \(title", t, re.M)
            g = {}
            for k, d in rows:
                g.setdefault(self.truth[d], []).append(int(k))
            return resp({"groups": [{"mentions": v, "event": "e"} for v in g.values() if len(v) > 1]})
        if t.startswith("UNITS"):
            us = re.split(r"^(U\d+) \(", t.split("\nCONFLICTING")[0], flags=re.M)[1:]
            g = {}
            for lab, txt in zip(us[::2], us[1::2]):
                g.setdefault(self.truth[re.search(r"description: (.*)", txt)[1]], []).append(lab)
            return resp({"groups": list(g.values()), "uncertain_units": [], "rationale": "r"})
        a = re.search(r"description: (.*)", t)[1]
        cs = re.findall(r"^C(\d+)(?: \[same article as the anchor\])?\ndescription: (.*)", t, re.M)
        same = lambda d: (self.truth[a] == self.truth[d]) != (frozenset((a, d)) in self.wrong)  # noqa: E731
        return resp({"anchor_validity": "VALID", "anchor_reason": "", "decisions": [
            {"candidate": f"C{i}", "relation": "SAME_EVENT" if same(d) else "RELATED_EVENT", "reason": "x"}
            for i, d in cs]})


@pytest.fixture
def flow(tmp_path, monkeypatch):
    truth, M = {}, []
    for i in range(24):
        e = i % 9
        day = ["20261012", "20261026", "20261109", "20261116"][i % 4]
        d = f"Country{e} imposes {10 + e} percent duty on product{e} report {i}"
        truth[d] = e
        M.append(men(f"a{i:02d}", 0, d, day, cfg.PARTITION_OF_DAY[day], title=f"Product{e} duty news {i}"))
    M.sort(key=lambda m: (m["crawl_time"], m["article_id"]))
    monkeypatch.setattr(reference.mentions, "load", lambda root=None: (M, {"run_id": "r"}))
    P = {"a1": PCFG | {"family": "x", "model": "m1"}, "a2": PCFG | {"family": "y", "model": "m2"},
         "adj": PCFG | {"family": "z", "model": "m3"}}
    monkeypatch.setattr(cfg, "PROVIDERS", P)
    ids = [m["id"] for m in M]
    plan = reference.make_plan("t", ids, ids, {"a1": {"cap_usd": 5.0, "role": "full"}, "a2": {"cap_usd": 5.0,
                               "role": "dual"}}, ["adj"], 0.2, "test", tmp_path, {"run_id": "r"})
    return tmp_path, M, truth, plan


def drive(root, M, plan, clients):
    out = {}
    for a, c in clients.items():
        with reference.scope_budget(plan, a, root) as b:
            assert reference.make_engine(plan, a, root, True, b, c).run(reference.catalog_items(M), "catalog")["complete"]
    rep = reference.freeze_candidates("t", root)["report"]
    for a, c in clients.items():
        with reference.scope_budget(plan, a, root) as b:
            out[a] = reference.annotate(plan, a, M, reference.candidate_table("t", root),
                                        reference.make_engine(plan, a, root, True, b, c))
    return rep, out


def test_flow_recovers_the_truth_and_adjudicates_disagreement(flow):
    root, M, truth, plan = flow
    ds = sorted(truth)
    e0 = [d for d in ds if truth[d] == 0]
    wrong = [frozenset((e0[0], e0[1])), frozenset((e0[0], [d for d in ds if truth[d] == 1][0]))]
    clients = {"a1": Oracle(truth), "a2": Oracle(truth, wrong)}
    rep, out = drive(root, M, plan, clients)
    assert rep["cross_day_pairs"] > 0 and out["a1"]["complete"] and out["a2"]["complete"]
    s = reference.state("t", root)
    assert s["cases"], "the planted disagreement must reach the adjudicator"
    with reference.Budget(reference.home("t", root), "adj", 5.0) as b:
        assert reference.adjudicate("t", root, True, b, clients["a1"])["complete"]
    m = reference.publish("t", root)
    A = pd.read_parquet(reference.home("t", root) / "published" / "runs" / m["run_id"] / "assignments.parquet")
    by = {x["id"]: x for x in M}
    got = dict(zip(A["mention_id"], A["reference_event_id"]))
    for i in got:
        for j in got:
            assert (got[i] == got[j]) == (truth[by[i]["description"]] == truth[by[j]["description"]])
    assert A["mention_id"].is_unique and set(A["mention_id"]) == {x["id"] for x in M} and not A["human_approved"].any()
    assert m["stats"]["cross_partition_events"] > 0 and m["stats"]["agreement"]["pairs"] > 0
    assert "adjudicated" in m["stats"]["status"] and m["stats"]["unresolved_cases"] == 0
    n = {a: c.n for a, c in clients.items()}
    assert reference.publish("t", root)["kept"] and {a: c.n for a, c in clients.items()} == n


def test_one_vote_never_decides_a_pair_two_annotators_cover(flow, monkeypatch):
    """a2 calls events 0 and 1 the same: its closure judges pairs a1 never saw. They stay unfinished until `cross`."""
    root, M, truth, plan = flow
    wrong = [frozenset((x, y)) for x in truth for y in truth if {truth[x], truth[y]} == {0, 1}]
    class Linker(Oracle):                    # its catalogue proposes one pair across events 0 and 1
        def create(self, b):
            r = super().create(b)
            if b["contents"].startswith("1. ["):
                ks = {self.truth[d]: int(k) for k, d in re.findall(r"^(\d+)\. \[.*?\] (.*?) \(title", b["contents"], re.M)}
                if 0 in ks and 1 in ks:
                    x = json.loads(r["text"])
                    x["groups"].append({"mentions": [ks[0], ks[1]], "event": "link"})
                    r["text"] = json.dumps(x)
            return r
    clients = {"a1": Linker(truth), "a2": Oracle(truth, wrong)}
    for k in ("lex_word", "char", "entity", "block", "embed"):
        monkeypatch.setitem(cfg.CANDIDATES, k, 0)
    _, base = drive(root, M, plan, clients)
    need = {a: reference.cross_pairs(plan, a, M, base) for a in base}
    assert need["a1"], "the fixture must create closure pairs only a2 judged"
    s = reference.state("t", root)
    assert s["unfinished"].get("a1")
    with pytest.raises(SystemExit, match="not complete"):
        reference.publish("t", root)
    for a, c in clients.items():
        with reference.scope_budget(plan, a, root) as b:
            assert reference.cross(plan, a, M, base, reference.make_engine(plan, a, root, True, b, c))["complete"]
    s = reference.state("t", root)
    assert not s["unfinished"]
    for k, p in s["pairs"].items():
        if p["decision"] == "SAME":
            assert len(p["votes"]) == p["n_expected"]
        assert p["why"][:7] != "missing"


def test_pace_spaces_requests_across_engines_and_honours_retry_after(tmp_path):
    clock = [1000.0]
    P = lambda: pace.Pace(tmp_path / "p.json", 3, now=lambda: clock[0])  # noqa: E731
    a, b_ = P(), P()
    assert [round(x) for x in (a.take(), b_.take(), a.take())] == [0, 20, 40]     # one quota, two processes
    b_.throttled(90)
    assert round(a.take()) == 90
    clock[0] += 500
    assert a.take() == 0 and a.throttled() == 30 and a.throttled() == 60
    a.ok()
    assert a.throttled() == 30
    q = pace.Pace(tmp_path / "q.json", 3, now=lambda: 0.0, tpm=16000, chars_per_token=4.0)
    assert [round(q.take(c)) for c in (40000, 8000, 0)] == [0, 38, 58]          # 10,000 tokens take 37.5 s, 2,000 the 20 s of 3 a minute
    waits = []
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = engine.Engine("fake", tmp_path, b, client=Fake(lambda b, n: resp({"ok": 1})), pcfg=PCFG | {"rpm": 60},
                          settings=FAST | {"workers": 1}, sleep=waits.append)
        assert e.run(items(4), "t")["complete"] and e.stats["attempts"] == 4
    assert len(waits) == 3 and sum(waits) > 1.5


def test_throttled_request_moves_the_shared_slot_by_retry_after(tmp_path):
    n = [0]

    def busy_once(b, k):
        n[0] += 1
        if n[0] == 1:
            raise providers.status_error(429, "busy", "77")
        return resp({"ok": 1})
    waits = []
    with budget.Budget(tmp_path, "s", 10.0) as b:
        e = engine.Engine("fake", tmp_path, b, client=Fake(busy_once), pcfg=PCFG | {"rpm": 60},
                          settings=FAST | {"workers": 1}, sleep=waits.append)
        assert e.run(items(1), "t")["complete"] and e.stats["attempts"] == 2 and e.stats["sent"] == 1
    assert 75 < sum(waits) < 80 and max(waits) <= 5.0


def test_answers_of_another_transport_count_and_keep_their_provenance(tmp_path):
    cli, api = PCFG | {"kind": "claude-cli", "effort": "xhigh"}, PCFG | {"kind": "anthropic-api", "effort": "xhigh"}
    with budget.Budget(tmp_path, "s", 10.0) as b:
        c1 = Fake(lambda b, n: resp({"ok": 1}))
        assert engine.Engine("opus", tmp_path, b, client=c1, pcfg=cli, settings=FAST).run(items(3), "t")["complete"]
        c2 = Fake(lambda b, n: resp({"ok": 1}))
        r = engine.Engine("opus", tmp_path, b, client=c2, pcfg=api, alts=[cli], settings=FAST).run(items(5), "t")
    assert r["complete"] and (c1.n, c2.n) == (3, 2)
    kinds = [json.loads(f.read_text())["transport"] for f in (tmp_path / "cache" / "opus" / "responses").glob("*.json")]
    assert sorted(kinds) == ["anthropic-api"] * 2 + ["claude-cli"] * 3
    with budget.Budget(tmp_path, "s", 10.0) as b:      # another effort is another annotator: nothing is reused
        c3 = Fake(lambda b, n: resp({"ok": 1}))
        engine.Engine("opus", tmp_path, b, client=c3, pcfg=api | {"effort": "low"}, alts=[cli | {"effort": "low"}],
                      settings=FAST).run(items(5), "t")
    assert c3.n == 5


def test_anthropic_adapter(tmp_path, monkeypatch):
    from types import SimpleNamespace as N
    msg = N(content=[N(type="thinking", thinking=""), N(type="text", text='{"ok": 1}')], stop_reason="end_turn",
            model="claude-opus-5-5", id="m", usage=N(input_tokens=5, cache_creation_input_tokens=10,
                                                     cache_read_input_tokens=85, output_tokens=50,
                                                     output_tokens_details=N(thinking_tokens=30)))
    seen = {}

    class Stream:
        def __init__(self, **kw):
            seen.update(kw)

        def __enter__(self):
            return N(get_final_message=lambda: msg)

        def __exit__(self, *a):
            return False
    c = providers.AnthropicAPI(1.0, client=N(messages=N(stream=Stream)))
    p = cfg.PROVIDERS["opus"]
    r = c.create(providers.body(p, "sys", "q", {"type": "object"}))
    assert r["text"] == '{"ok": 1}' and r["usage"]["prompt_tokens"] == 100 and r["usage"]["thinking_tokens"] == 30
    assert seen["output_config"]["effort"] == "xhigh" and seen["thinking"] == {"type": "adaptive"} and "fallbacks" not in seen
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    f = tmp_path / "k"
    f.write_text("secret\n")
    f.chmod(0o644)
    monkeypatch.setenv("ANTHROPIC_API_KEY_FILE", str(f))
    with pytest.raises(SystemExit, match="chmod"):
        providers.anthropic_key()
    f.chmod(0o600)
    assert providers.anthropic_key() == "secret"
    monkeypatch.setenv("ANTHROPIC_API_KEY_FILE", str(tmp_path / "none"))
    with pytest.raises(SystemExit, match="no Anthropic credential"):
        providers.AnthropicAPI(1.0)


def test_flow_refuses_to_publish_before_everything_is_answered(flow):
    root, M, truth, plan = flow
    for a in ("a1", "a2"):
        with reference.scope_budget(plan, a, root) as b:
            reference.make_engine(plan, a, root, True, b, Oracle(truth)).run(reference.catalog_items(M), "catalog")
    reference.freeze_candidates("t", root)
    with pytest.raises(SystemExit, match="not complete"):
        reference.publish("t", root)


def _drive_supervisors(root, clients, hours=1.0):
    out, errs = {}, []

    def go(a):
        try:
            out[a] = supervise.run("t", a, root, freezer=a == "a1", client=clients[a], hours=hours,
                                   sleep=lambda s: time.sleep(0.02), settings=FAST)
        except BaseException as e:  # noqa: BLE001
            errs.append((a, e))
    ts = [threading.Thread(target=go, args=(a,)) for a in clients]
    [t.start() for t in ts]
    [t.join(120) for t in ts]
    assert not errs, errs
    return out


def test_supervisors_finish_every_partition_and_publish_each_alone(flow):
    root, M, truth, plan = flow
    e0 = sorted(d for d in truth if truth[d] == 0)
    clients = {"a1": Oracle(truth), "a2": Oracle(truth, [frozenset(e0[:2])])}
    out = _drive_supervisors(root, clients)
    assert all(r["complete"] for r in out.values())
    by = {m["id"]: m for m in M}
    seen = set()
    for part in reference.PARTS:
        with reference.Budget(reference.home("t", root), "adjudicator", 5.0) as b:
            assert reference.adjudicate("t", root, True, b, Oracle(truth), part=part)["complete"]
        m = reference.publish("t", root, part=part)
        A = pd.read_parquet(reference.out_dir("t", root, part) / "runs" / m["run_id"] / "assignments.parquet")
        ids = {x["id"] for x in M if x["partition"] == part}
        assert set(A["mention_id"]) == ids and A["mention_id"].is_unique and not seen & ids
        seen |= ids
        got = dict(zip(A["mention_id"], A["reference_event_id"]))
        for i in got:
            for j in got:
                assert (got[i] == got[j]) == (truth[by[i]["description"]] == truth[by[j]["description"]])
        Pq = pd.read_parquet(reference.out_dir("t", root, part) / "runs" / m["run_id"] / "pairs.parquet")
        assert {by[x]["partition"] for c in ("mention_a", "mention_b") for x in Pq[c]} <= {part}
        S = Pq[Pq["decision"] == "SAME"]
        assert S["vote_a1"].eq("SAME_EVENT").all() and S["vote_a2"].eq("SAME_EVENT").all()      # train too
        assert m["stats"]["same_by_votes"].get("1", 0) == 0 and m["provenance"]["a1"]
    assert seen == {x["id"] for x in M}


def test_partition_reference_needs_no_other_partition(flow):
    """Validation is published while test has not been annotated at all."""
    root, M, truth, plan = flow
    cl = {"a1": Oracle(truth), "a2": Oracle(truth)}
    for a, c in cl.items():
        with reference.scope_budget(plan, a, root) as b:
            reference.make_engine(plan, a, root, True, b, c).run(reference.catalog_items(M), "catalog")
    reference.freeze_candidates("t", root)
    C = reference.candidate_table("t", root)
    for a, c in cl.items():
        with reference.scope_budget(plan, a, root) as b:
            assert reference.annotate(plan, a, M, C, reference.make_engine(plan, a, root, True, b, c),
                                      part="validation")["complete"]
    assert reference.publish("t", root, part="validation")["stats"]["mentions"] == 12
    with pytest.raises(SystemExit, match="not complete"):
        reference.publish("t", root, part="test")


def test_review_packet_hides_names_and_covers_its_kinds(flow):
    root, M, truth, plan = flow
    e0 = sorted(d for d in truth if truth[d] == 0)
    _drive_supervisors(root, {"a1": Oracle(truth), "a2": Oracle(truth, [frozenset(e0[:2])])})
    with reference.Budget(reference.home("t", root), "adjudicator", 5.0) as b:
        reference.adjudicate("t", root, True, b, Oracle(truth), part="validation")
    reference.publish("t", root, part="validation")
    d = qa.export("t", root=root)
    txt, key = (d / "packet.md").read_text(), json.loads((d / "key.json").read_text())
    assert "a1" not in re.findall(r"- ([a-z]\d):", txt) and "Same event" in txt and "evidence of" in txt
    arts = [a for v in key["selection"].values() for a in v]
    assert len(arts) == len(set(arts)) and key["selection"]["largest_event"]
    assert len((d / "answers.csv").read_text().splitlines()) == len(arts) + 1
    with pytest.raises(SystemExit, match="sealed"):
        qa.export("t", "test", root)


def test_supervisor_stops_on_the_stop_file_and_resumes(flow):
    root, M, truth, plan = flow
    H = reference.home("t", root)

    class Stopper(Oracle):
        def create(self, b):
            r = super().create(b)
            if self.n == 4:
                (H / "STOP").write_text("")
            return r
    c1 = {"a1": Stopper(truth), "a2": Oracle(truth)}
    out = _drive_supervisors(root, c1)
    assert not any(r["complete"] for r in out.values())
    (H / "STOP").unlink()
    c2 = {"a1": Oracle(truth), "a2": Oracle(truth)}
    out = _drive_supervisors(root, c2)
    assert all(r["complete"] for r in out.values())
    total = {a: len(list((H / "cache" / a / "responses").glob("*.json"))) for a in c1}
    assert {a: c1[a].n + c2[a].n for a in c1} == total                    # nothing was asked twice
    st = supervise.status("t", root)
    assert st["a1"]["ledger"]["answers"] == total["a1"] and st["a1"]["ledger"]["open"] == 0


def test_running_code_must_match_the_plans_prompts(flow, monkeypatch):
    root, M, truth, plan = flow
    monkeypatch.setattr(prompts, "PAIR", prompts.PAIR + " edited")
    with pytest.raises(SystemExit, match="not the ones of plan"):
        reference.make_engine(plan, "a1", root, False, reference.NoBudget())


def test_plan_is_frozen_and_families_must_differ(flow):
    root, M, truth, plan = flow
    ids = [m["id"] for m in M]
    with pytest.raises(SystemExit, match="other contents"):
        reference.make_plan("t", ids[:-1], ids[:-1], plan["annotators"], ["adj"], 0.2, "x", root, {"run_id": "r"})
    cfg.PROVIDERS["a2"] = cfg.PROVIDERS["a2"] | {"family": "x"}
    with pytest.raises(SystemExit, match="family"):
        reference.make_plan("u", ids, ids, plan["annotators"], ["adj"], 0.2, "x", root)
    cfg.PROVIDERS["a2"] = cfg.PROVIDERS["a2"] | {"family": "y", "model": "gemini-3.8-flash"}
    with pytest.raises(SystemExit, match="evaluated model"):
        reference.make_plan("u", ids, ids, plan["annotators"], ["adj"], 0.2, "x", root)


def test_scope_dual_annotator_skips_most_train_pairs(flow):
    root, M, truth, plan = flow
    tr = [men(f"t{i}", 0, partition="train") for i in range(200)]
    n = sum(reference.in_scope(plan, "a2", tr[0], b) for b in tr[1:])
    assert 15 < n < 65 and all(reference.in_scope(plan, "a1", tr[0], b) for b in tr)
    assert all(reference.in_scope(plan, "a2", tr[0], men(f"v{i}", 0)) for i in range(20))


def _amend(plan, **kw):
    a = {"amendment_id": "A1", "parent_plan_sha256": plan["plan_sha256"], "rationale": "r"} | kw
    return a | {"amendment_sha256": reference.amendment_sha(a)}


def test_amendment_is_hashed_bound_to_its_plan_and_never_edits_it(flow):
    root, M, truth, plan = flow
    H = reference.home("t", root)
    before = (H / "plan.json").read_bytes()
    a = _amend(plan, annotators={"a2": {"cap_usd": 9.0}}, scope={"a2": {"train": "all"}})
    (H / "amendments").mkdir()
    (H / "amendments" / "A1.json").write_text(json.dumps(a))
    assert reference.load_plan("t", root) == plan                       # not active until named
    (H / "amendments" / "ACTIVE").write_text("A1\n")
    p = reference.load_plan("t", root)
    assert p["plan_sha256"] == plan["plan_sha256"] and p["annotators"]["a2"]["cap_usd"] == 9.0
    assert p["amendment"]["sha256"] == a["amendment_sha256"] and (H / "plan.json").read_bytes() == before
    (H / "amendments" / "A1.json").write_text(json.dumps(a | {"rationale": "edited"}))
    with pytest.raises(SystemExit, match="hash"):
        reference.load_plan("t", root)
    for bad, msg in [(_amend(plan | {"plan_sha256": "x"}), "another plan"), (_amend(plan, ids=[]), "may not change"),
                     (_amend(plan, annotators={"zz": {"cap_usd": 1.0}}), "add annotators"),
                     (_amend(plan, annotators={"a2": {"role": "full"}}), "cap only"),
                     (_amend(plan, scope={"a2": {"train": "some"}}), "invalid scope")]:
        with pytest.raises(SystemExit, match=msg):
            reference.apply_amendment(plan, bad)


def test_amendment_scope_rules(flow):
    root, M, truth, plan = flow
    tr = [men(f"t{i}", 0, partition="train") for i in range(30)]
    te = [men(f"e{i}", 0, partition="test") for i in range(30)]
    va = men("v0", 0)
    sc = {"a1": {"train": {"anchor_articles": ["t3"]}, "test": {"mentions": ["e4:m00"]}, "validation": "none"},
          "a2": {"train": "all", "test": "within"}}
    p = reference.apply_amendment(plan, _amend(plan, scope=sc))
    assert all(reference.in_scope(p, "a2", tr[0], b) for b in tr[1:])           # "all" replaces the seeded share
    assert reference.in_scope(p, "a2", te[0], te[1]) and not reference.in_scope(p, "a2", va, te[1])
    assert reference.in_scope(p, "a2", va, men("v1", 0))                        # partition without a rule: the role
    q = reference.apply_amendment(plan, _amend(plan, scope={"a2": {"test": "within"}}))
    assert [reference.in_scope(q, "a2", tr[0], b) for b in tr[1:]] == [reference.in_scope(plan, "a2", tr[0], b)
                                                                        for b in tr[1:]]
    assert reference.in_scope(p, "a1", tr[0], tr[3]) and not reference.in_scope(p, "a1", tr[3], tr[5])
    assert reference.in_scope(p, "a1", te[4], te[9]) and reference.in_scope(p, "a1", te[9], te[4])
    assert not reference.in_scope(p, "a1", te[5], te[9]) and not reference.in_scope(p, "a1", va, te[4])
    assert not reference.in_scope(p, "a1", va, men("v1", 0))
    # cross still asks for every SAME/UNCERTAIN of the other annotator, also outside the sample
    assert reference.needed(p, "a1", te[5], te[9], ["SAME_EVENT"]) and not reference.needed(p, "a1", te[5], te[9], ["UNRELATED"])


def test_amendment_keeps_request_bodies_and_so_reuses_paid_answers(flow):
    """A partition whose scope is unchanged, or widened to everything, packs exactly the bodies the plan packs."""
    root, M, truth, plan = flow
    C, _, _ = candidates.build(M)
    by = {m["id"]: m for m in M}

    def bodies(pl, name):
        pairs = [(a, c) for a, c in zip(C.anchor, C.candidate) if reference.in_scope(pl, name, by[c], by[a])]
        return sorted(i["contents"] for i in reference.pair_items(M, pairs, [], "pair"))
    p = reference.apply_amendment(plan, _amend(plan, scope={"a2": {"validation": "all", "train": "all"}}))
    assert bodies(p, "a2") == bodies(plan, "a1") and bodies(p, "a1") == bodies(plan, "a1")


# ---------------------------------------------------------------- train shards


def test_train_shards_assign_every_remaining_pair_to_exactly_one_provider(flow):
    from trade_risk_processor.event_identity import shards
    shards.TAG = "t"
    root, M, truth, plan = flow
    drive(root, M, plan, {"a1": Oracle(truth), "a2": Oracle(truth)})
    # nothing of train is labeled by a2 beyond its share; wipe a1's train answers to leave real work: use caches as they are
    m = shards.build(root, {"a1": 0.5, "a2": 0.5}, "t1")
    again = shards.build(root, {"a1": 0.5, "a2": 0.5}, "t1")                          # deterministic and idempotent
    assert again["manifest_sha256"] == m["manifest_sha256"]
    pairs = [reconcile.key(x["anchor"], c) for s in m["shards"].values() for x in s["items"] for c in x["candidates"]]
    assert len(pairs) == len(set(pairs)) == m["pairs_assigned"]
    assert m["pairs_assigned"] + m["already_labeled"] == m["required_train_pairs"]
    by = {x["id"]: x for x in M}
    assert all(by[a]["partition"] == "train" for k in pairs for a in k)                 # never validation or test
    owner = {}
    for n, s in m["shards"].items():
        for x in s["items"]:
            assert owner.setdefault(x["anchor"], n) == n                              # an anchor's chunks stay together
    for n in m["shards"]:
        its = shards.shard_items(plan, M, shards.load_manifest(root, "t1"), n)
        assert [i["id"] for i in its] == [x["id"] for x in m["shards"][n]["items"]]
    with pytest.raises(SystemExit, match="frozen"):
        shards.build(root, {"a1": 0.9, "a2": 0.1}, "t1")
    p = shards.shards_home(root, "t1") / "manifest.json"
    p.chmod(0o644)
    p.write_text(p.read_text().replace('"t1"', '"t2"', 1))
    with pytest.raises(SystemExit, match="edited"):
        shards.load_manifest(root, "t1")
    shards.TAG = "v2"


# ---------------------------------------------------------------- partitions


def test_proxy_pairs_read_no_label_and_find_overlap():
    def art(i, title, measure=None, imp=None, text=None):
        return {"article_id": i, "title": title, "l3_measure_name": measure, "l3_implementers": imp, "text": text or f"text of {i} " * 20,
                "text_sha256": i}
    body = " ".join(f"w{k}" for k in range(200))
    L = pd.DataFrame([art("l1", "EU sets steel import quota for next year"), art("l2", "x y", "Steel safeguard quota", "EU"),
                      art("l3", "copy", text=body), art("l4", "nothing in common here at all")])
    R = pd.DataFrame([art("r1", "EU sets steel import quota for the next year"),
                      art("r2", "z", "steel safeguard quota", "EU"), art("r3", "other", text=body + " tail"),
                      art("r4", "z", "steel safeguard quota", "US")])
    P = cohort.proxy_pairs(L, R)
    assert {(a, b, r) for a, b, r in zip(P["a"], P["b"], P["rule"])} >= {
        ("l1", "r1", "title"), ("l2", "r2", "same_implementers_and_measure"), ("l3", "r3", "near_duplicate_text")}
    assert "l4" not in set(P["a"]) and "r4" not in set(P["b"])
