"""B1 selective LLM: routing, same-article rule, adjudication parsing, repair, budget and caching. Synthetic mentions,
a fake Gemini client; no data, no network, no model call."""

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trade_risk_processor.event_cluster import full_llm
from trade_risk_processor.event_cluster import selective_llm as sl
from trade_risk_processor.event_data import llm

R = {**sl.ROUTING, "accept_hi": 0.9, "reject_lo": 0.6, "k": 10}


def _D(vecs: list[list[float]], arts: list[str]) -> dict:
    n = len(vecs)
    X = np.array(vecs, dtype="float32")
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    ids = [f"{a}:m{sum(1 for b in arts[:i] if b == a):02d}" for i, a in enumerate(arts)]
    T = pd.DataFrame({"mention_id": ids, "article_id": arts,
                      "mention_index": [int(x.split(":m")[1]) for x in ids],
                      "crawl_time": [f"2026-10-12T{i:02d}:00:00Z" for i in range(n)]})
    by_id = {m: {"mention_id": m, "article_id": a, "description": f"desc {m}", "modality": "actual",
                 "event_date": None, "effective_date": None, "chunk_ids": [f"{a}:000"]} for m, a in zip(ids, arts)}
    A = {a: {"article_id": a, "title": f"title {a}", "source": "s", "first_seen": "t", "page_date": None,
             "evidence": [(f"{a}:000", f"text of {a}")]} for a in set(arts)}
    return {"T": T, "E": {"desc": X, "info": {"snapshot": "snap"}}, "by_id": by_id, "arts": A}


def _cos(c: float) -> list[float]:
    return [c, float(np.sqrt(1 - c * c))]


def test_routes_auto_accept_auto_new_and_llm():
    # a: base; b: cos 0.95 to a (auto accept); c: cos 0.3 to all (auto new); d: cos 0.75 to a (LLM)
    d = [0.75, -float(np.sqrt(1 - 0.75 ** 2))]          # the other side of a: cos 0.75 to a, ~0.51 to b
    D = _D([[1, 0], _cos(0.95), [-0.3, -0.95], d], ["a", "b", "c", "d"])
    r = sl.cluster(D, sl.mock_adjudicator("all_different"), R)
    route = {x["model_mention_id"]: x["route"] for x in r["decisions"]}
    assert route == {"a:m00": "auto_new", "b:m00": "auto_accept", "c:m00": "auto_new", "d:m00": "llm"}
    ev = {x["model_mention_id"]: x["canonical_event_id"] for x in r["decisions"]}
    assert ev["a:m00"] == ev["b:m00"] and ev["d:m00"] != ev["a:m00"]
    assert len(r["calls"]) == 1
    r2 = sl.cluster(D, sl.mock_adjudicator("all_same"), R)
    ev2 = {x["model_mention_id"]: x["canonical_event_id"] for x in r2["decisions"]}
    assert ev2["d:m00"] == ev2["a:m00"]


def test_same_article_candidates_are_ineligible_even_when_identical():
    D = _D([[1, 0], [1, 0]], ["a", "a"])
    r = sl.cluster(D, sl.mock_adjudicator("all_same"), R)
    ev = [x["canonical_event_id"] for x in r["decisions"]]
    assert ev[0] != ev[1] and r["calls"] == []
    assert r["decisions"][1]["n_eligible"] == 0


def test_candidate_order_is_deterministic():
    D = _D([[1, 0], _cos(0.7), _cos(0.7), _cos(0.72)], ["a", "b", "c", "d"])
    r1 = sl.cluster(D, sl.mock_adjudicator("first_same"), R)
    r2 = sl.cluster(D, sl.mock_adjudicator("first_same"), R)
    assert r1["decisions"] == r2["decisions"]


def test_related_event_is_kept_as_relation_not_merge():
    D = _D([[1, 0], _cos(0.75)], ["a", "b"])

    def related(prompt, labels):
        return {lb: sl.Decision(candidate=lb, relation="RELATED_EVENT", reason="r") for lb in labels}, None

    r = sl.cluster(D, related, R)
    assert r["clusters"] == 2 and len(r["relations"]) == 1 and r["relations"][0]["relation"] == "RELATED_EVENT"


def test_uncertain_never_merges_and_is_flagged():
    D = _D([[1, 0], _cos(0.75)], ["a", "b"])

    def unsure(prompt, labels):
        return {lb: sl.Decision(candidate=lb, relation="UNCERTAIN", reason="u") for lb in labels}, None

    r = sl.cluster(D, unsure, R)
    assert r["clusters"] == 2 and "uncertain_candidate" in r["decisions"][1]["flags"]


def test_parse_requires_every_label_once():
    ok = json.dumps({"decisions": [{"candidate": "C1", "relation": "SAME_EVENT", "reason": "x"}]})
    assert sl.parse(ok, ["C1"])[0] is not None
    dup = json.dumps({"decisions": [{"candidate": "C1", "relation": "SAME_EVENT", "reason": "x"}] * 2})
    assert sl.parse(dup, ["C1"])[0] is None
    assert sl.parse(json.dumps({"decisions": [{"candidate": "C1", "relation": "MAYBE", "reason": "x"}]}),
                    ["C1"])[0] is None


class FakeClient:
    """Answers with queued texts; records every call."""

    def __init__(self, texts):
        self.texts, self.calls = list(texts), []

    def generate(self, system, prompt, schema_, settings):
        self.calls.append(prompt)
        return {"text": self.texts.pop(0), "model_version": "gemini-3.8-flash-test", "finish_reason": "STOP",
                "usage": {"prompt_tokens": 1000, "output_tokens": 100, "thinking_tokens": 0, "total_tokens": 1100}}


def _guarded(fake, tmp_path, limit=1.0):
    p = {"input": 1.5, "output": 7.5}
    return sl.GuardedClient(fake, full_llm.Spend(tmp_path / "spend.jsonl"), limit, p, "run-test")


def test_llm_adjudicator_repairs_once_then_caches(tmp_path):
    bad = json.dumps({"decisions": []})
    good = json.dumps({"decisions": [{"candidate": "C1", "relation": "SAME_EVENT", "reason": "same"}]})
    fake = FakeClient([bad, good])
    client = _guarded(fake, tmp_path)
    cache = llm.Cache(tmp_path / "cache")
    adj = sl.llm_adjudicator(client, cache)
    dec, call = adj("PROMPT", ["C1"])
    assert dec["C1"].relation == "SAME_EVENT" and [a["status"] for a in call["attempts"]] == ["invalid", "valid"]
    assert "YOUR PREVIOUS ANSWER WAS INVALID" in fake.calls[1]
    spent = client.spend.total()
    assert spent == pytest.approx(2 * (1000 * 1.5 + 100 * 7.5) / 1e6)
    # replay offline: from the cache, no client, no spend
    dec2, call2 = sl.llm_adjudicator(None, cache)("PROMPT", ["C1"])
    assert dec2["C1"].relation == "SAME_EVENT" and all(a["from_cache"] for a in call2["attempts"])


def test_budget_stop_sends_nothing_and_leaves_no_merge(tmp_path):
    fake = FakeClient([])
    client = _guarded(fake, tmp_path, limit=0.0)
    D = _D([[1, 0], _cos(0.75)], ["a", "b"])
    r = sl.cluster(D, sl.llm_adjudicator(client, llm.Cache(tmp_path / "c")), R)
    assert fake.calls == [] and r["clusters"] == 2
    assert "llm_unavailable" in r["decisions"][1]["flags"]


def test_rules_are_the_full_llm_event_definitions():
    assert sl.RULES in full_llm.SYSTEM and sl.RULES in sl.SYSTEM
    assert sl.RULES.startswith("SAME EVENT") and "RELATED_EVENT" in sl.RULES


def test_no_reference_or_locked_access_in_inference_code():
    src = Path(sl.__file__).read_text()
    imported = {n.module for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)}
    assert not any(m and ("event_eval" in m or "event_reference" in m) for m in imported)
    assert "reference_annotation" not in src and "locked_evaluation" not in src


def test_hard_cap_cannot_be_raised_from_the_cli(tmp_path):
    with pytest.raises(SystemExit):
        sl.run(tmp_path, live=False, budget=sl.BUDGET_USD + 1)
