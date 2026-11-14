"""Offline tests of the full-LLM clustering baseline (no model call, no pinned data: synthetic inputs, fake clients)."""

import json

import pandas as pd
import pytest

from trade_risk_processor import runs
from trade_risk_processor.event_cluster import full_llm as F


def _m(aid, i, desc, modality="actual", date=None, t="2026-10-12T01:00:00Z"):
    return {"mention_id": f"{aid}:m{i:02d}", "article_id": aid, "mention_index": i, "description": desc,
            "modality": modality, "is_primary": i == 0, "evidence_confidence": "high", "event_date": date,
            "effective_date": None, "chunk_ids": [f"{aid}:c000"], "crawl_time": t}


def fake_inputs():
    ms = [_m("aaaa", 0, "US imposes 25% tariff on steel", t="2026-10-12T01:00:00Z"),
          _m("aaaa", 1, "Canada retaliates with duties on US whiskey", t="2026-10-12T01:00:00Z"),
          _m("bbbb", 0, "Washington sets 25% steel tariff", t="2026-10-12T02:00:00Z"),
          _m("cccc", 0, "India bans rice exports", t="2026-10-12T03:00:00Z"),
          _m("dddd", 0, "US may extend steel tariff to aluminium", modality="speculative", t="2026-10-12T04:00:00Z")]
    arts = []
    for aid in dict.fromkeys(m["article_id"] for m in ms):
        arts.append({"article_id": aid, "title": f"title {aid}", "source": "example.com",
                     "first_seen": [m for m in ms if m["article_id"] == aid][0]["crawl_time"], "page_date": None,
                     "mentions": [m for m in ms if m["article_id"] == aid], "evidence": [(f"{aid}:c000", "text")]})
    pins = {"protocol": {"run_id": "p"}, "extraction": {"run_id": "x"}}
    return {"articles": arts, "mentions": ms, "n_input_articles": 6, "n_no_event_articles": 2, "pins": pins,
            "risk_reasons": {}, "mention_ids_sha256": F._sha("\n".join(m["mention_id"] for m in ms))}


GOOD = {"clusters": [
    {"cluster_key": "E1", "label": "US steel tariff", "mention_ids": ["aaaa:m00", "bbbb:m00"], "rationale": "same",
     "uncertain": False},
    {"cluster_key": "E2", "label": "Canada retaliation", "mention_ids": ["aaaa:m01"], "rationale": "x",
     "uncertain": False},
    {"cluster_key": "E3", "label": "India rice ban", "mention_ids": ["cccc:m00"], "rationale": "x", "uncertain": False},
    {"cluster_key": "E4", "label": "US aluminium", "mention_ids": ["dddd:m00"], "rationale": "x", "uncertain": True}],
    "uncertain_mentions": [{"mention_id": "dddd:m00", "reason": "could be E1", "alternative_cluster_key": "E1"}],
    "cluster_relations": [{"cluster_a": "E1", "cluster_b": "E2", "relation": "RELATED_EVENT", "reason": "retaliation"}]}


def parsed(d):
    return F.LLMClustering.model_validate(d)


def errors_of(d):
    return F.validate(parsed(d), fake_inputs()["mentions"])[0]


# ---------------------------------------------------------------- prompt


def test_render_is_deterministic_and_lists_every_mention():
    inp = fake_inputs()
    p1, p2 = F.render(inp), F.render(fake_inputs())
    assert p1 == p2
    for m in inp["mentions"]:
        assert m["mention_id"] in p1 and m["description"] in p1
    assert p1.index("aaaa:m00") < p1.index("bbbb:m00") < p1.index("dddd:m00")
    assert F.request(p1) == F.request(p2)


# ---------------------------------------------------------------- validation


def test_valid_answer_has_no_errors():
    errs, warns, flags = F.validate(parsed(GOOD), fake_inputs()["mentions"])
    assert errs == [] and warns == [] and flags == {}


def test_missing_unknown_and_duplicate_ids_are_errors():
    d = json.loads(json.dumps(GOOD))
    d["clusters"][2]["mention_ids"] = ["cccc:m0"]               # typo: unknown, and cccc:m00 missing
    d["clusters"][3]["mention_ids"] = ["dddd:m00", "bbbb:m00"]  # duplicate across clusters
    errs = " ".join(errors_of(d))
    assert "unknown mention ids" in errs and "cccc:m0" in errs
    assert "missing from every cluster" in errs and "cccc:m00" in errs
    assert "more than one place" in errs and "bbbb:m00" in errs


def test_same_article_merge_is_an_error():
    d = json.loads(json.dumps(GOOD))
    d["clusters"][0]["mention_ids"] = ["aaaa:m00", "aaaa:m01", "bbbb:m00"]
    d["clusters"].pop(1)
    d["cluster_relations"] = []
    d["uncertain_mentions"][0]["alternative_cluster_key"] = None
    assert any("two mentions of one article" in e for e in errors_of(d))


def test_bad_keys_and_relations_are_errors():
    d = json.loads(json.dumps(GOOD))
    d["clusters"][1]["cluster_key"] = "E1"
    d["cluster_relations"] = [{"cluster_a": "E1", "cluster_b": "E9", "relation": "SAME_TOPIC", "reason": "x"}]
    errs = " ".join(errors_of(d))
    assert "duplicate cluster_key" in errs and "unknown cluster key" in errs


def test_relation_enum_is_enforced_by_the_schema():
    d = json.loads(json.dumps(GOOD))
    d["cluster_relations"][0]["relation"] = "SAME_EVENT"
    out, errs = F.parse(json.dumps(d))
    assert out is None and errs


def test_guards_flag_without_changing_membership():
    d = json.loads(json.dumps(GOOD))
    d["clusters"][0]["mention_ids"] = ["aaaa:m00", "bbbb:m00", "dddd:m00"]
    d["clusters"].pop(3)
    d["uncertain_mentions"] = []
    ms = fake_inputs()["mentions"]
    ms[0]["event_date"], ms[2]["event_date"] = "2026-10-01", "2026-10-12"
    errs, _, flags = F.validate(parsed(d), ms)
    assert errs == []
    assert set(flags) == {"aaaa:m00", "bbbb:m00", "dddd:m00"}
    assert any("speculative" in f for f in flags["dddd:m00"]) and any("event_dates" in f for f in flags["aaaa:m00"])
    b = F.build(parsed(d), {**fake_inputs(), "mentions": ms}, flags)
    assert b["clusters"][0]["n_mentions"] == 3 and b["clusters"][0]["uncertain"]
    assert all(x["uncertainty_source"] == "guard" for x in b["decisions"] if x["model_mention_id"] in flags)


# ---------------------------------------------------------------- ids and tables


def test_canonical_ids_are_stable_and_order_free():
    assert F.canonical_id(["b", "a"]) == F.canonical_id(["a", "b"]) != F.canonical_id(["a"])
    d = json.loads(json.dumps(GOOD))
    d["clusters"].reverse()
    for i, c in enumerate(d["clusters"]):                       # different keys, same groups
        c["cluster_key"] = f"K{i}"
    d["uncertain_mentions"][0]["alternative_cluster_key"] = "K3"
    d["cluster_relations"] = [{"cluster_a": "K3", "cluster_b": "K2", "relation": "RELATED_EVENT", "reason": "r"}]
    b1, b2 = F.build(parsed(GOOD), fake_inputs(), {}), F.build(parsed(d), fake_inputs(), {})
    strip = lambda b: [(c["canonical_event_id"], c["cluster_order"], c["mention_ids"]) for c in b["clusters"]]  # noqa
    assert strip(b1) == strip(b2)
    assert [x["canonical_event_id"] for x in b1["decisions"]] == [x["canonical_event_id"] for x in b2["decisions"]]


def test_build_and_stats():
    b = F.build(parsed(GOOD), fake_inputs(), {})
    st = F.stats(b["clusters"], b["decisions"], b["relations"])
    assert st["clusters"] == 4 and st["singletons"] == 3 and st["multi_article_clusters"] == 1
    assert st["size_distribution"] == {"1": 3, "2": 1} and st["uncertain_mentions"] == 1
    dec = {x["model_mention_id"]: x for x in b["decisions"]}
    assert dec["dddd:m00"]["alternative_canonical_event_id"] == b["clusters"][0]["canonical_event_id"]
    assert b["relations"][0]["relation"] == "RELATED_EVENT"


# ---------------------------------------------------------------- budget


P = {"input": 1.5, "output": 7.5}


def test_charge_rules():
    assert F.charge({"prompt_tokens": 1000, "output_tokens": 100, "thinking_tokens": 50, "total_tokens": 1150}, 9, P) \
        == (round((1000 * 1.5 + 150 * 7.5) / 1e6, 6), "usage")
    assert F.charge(None, 0.5, P) == (0.5, "usage_missing_worst_case")
    usd, basis = F.charge({"prompt_tokens": 1000, "output_tokens": 100, "thinking_tokens": None,
                           "total_tokens": 1300}, 9, P)
    assert basis == "usage_extra_total_as_output" and usd == round((1000 * 1.5 + 300 * 7.5) / 1e6, 6)


class Err(Exception):
    def __init__(self, code):
        super().__init__(f"{code} simulated")
        self.code = code


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def generate(self, system, prompt, schema_, settings):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return {"text": a if isinstance(a, str) else json.dumps(a), "model_version": "fake-1",
                "finish_reason": "STOP", "usage": {"prompt_tokens": 20000, "output_tokens": 3000,
                                                   "thinking_tokens": 4000, "cached_tokens": None,
                                                   "total_tokens": 27000}}


def test_guard_stops_and_reserves(tmp_path):
    sp = F.Spend(tmp_path / "s.jsonl")
    g = F.GuardedClient(Fake([Err(503), Err(400)]), sp, 2.0, P, "r1")
    worst = F.worst_case_usd(F.SYSTEM, "p", P)
    with pytest.raises(Err):
        g.generate(F.SYSTEM, "p", None, {})
    assert sp.total() == worst                                  # unknown outcome: worst case reserved
    with pytest.raises(Err):
        g.generate(F.SYSTEM, "p", None, {})
    assert sp.total() == worst                                  # 400: not billed
    g2 = F.GuardedClient(Fake([GOOD]), sp, worst * 1.5, P, "r2")
    with pytest.raises(F.BudgetStop):
        g2.generate(F.SYSTEM, "p", None, {})
    assert g2.inner.calls == 0


# ---------------------------------------------------------------- end to end (fake client, tmp data dir)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "load_inputs", lambda data_dir: fake_inputs())
    return tmp_path


def test_run_publishes_and_verifies(env):
    fake = Fake([GOOD])
    m = F.run(env, live=True, client_factory=lambda: fake, sleep=lambda s: None)
    assert not m["kept"] and fake.calls == 1
    d = env / F.OUT_REL / "runs" / m["run_id"]
    S = pd.read_parquet(d / "student_assignments.parquet")
    assert len(S) == 5 and set(S["method"]) == {"full_llm"} and set(S["decision_source"]) == {"llm"}
    assert m["stats"]["clusters"] == 4 and m["validation"]["final_attempt"] == 0
    L = pd.read_parquet(d / "cost_ledger.parquet")
    assert L["cost_usd"].iloc[0] == pytest.approx(F.Spend(F.paths(env)["spend"]).total())
    v = F.verify(env)
    assert v["failed"] == [], v
    # same inputs again: answered from the cache, nothing sent, the run stays selected
    again = F.run(env, live=False)
    assert again["kept"] and again["cost_this_run_usd"] == 0
    assert runs.current(env / F.OUT_REL)[1]["run_id"] == m["run_id"]


def test_invalid_answer_is_repaired_once(env):
    bad = json.loads(json.dumps(GOOD))
    bad["clusters"][2]["mention_ids"] = []
    fake = Fake([bad, GOOD])
    m = F.run(env, live=True, client_factory=lambda: fake, sleep=lambda s: None)
    assert fake.calls == 2 and m["validation"]["final_attempt"] == 1
    assert [a["status"] for a in m["validation"]["attempts"]] == ["invalid", "valid"]


def test_failed_request_is_retried_once(env):
    fake = Fake([Err(503), GOOD])
    m = F.run(env, live=True, client_factory=lambda: fake, sleep=lambda s: None)
    assert fake.calls == 2 and [a["status"] for a in m["validation"]["attempts"]] == ["api_error", "valid"]
    rows = F.Spend(F.paths(env)["spend"]).rows()
    assert rows[0]["basis"] == "unknown_outcome_worst_case" and rows[1]["basis"] == "usage"


def test_persistent_errors_publish_nothing(env):
    fake = Fake(["not json", "still not json"])
    with pytest.raises(SystemExit, match="nothing published"):
        F.run(env, live=True, client_factory=lambda: fake, sleep=lambda s: None)
    assert fake.calls == 2 and runs.current(env / F.OUT_REL) is None


def test_not_live_and_uncached_is_refused(env):
    with pytest.raises(SystemExit, match="not cached"):
        F.run(env, live=False)


def test_budget_refuses_up_front(env, monkeypatch):
    monkeypatch.setattr(F, "BUDGET_USD", 0.01)
    fake = Fake([GOOD])
    with pytest.raises(SystemExit, match="refused"):
        F.run(env, live=True, client_factory=lambda: fake)
    assert fake.calls == 0


def test_truncated_answer_is_invalid(env):
    class Trunc(Fake):
        def generate(self, *a):
            r = super().generate(*a)
            return r | {"finish_reason": "MAX_TOKENS"}
    fake = Trunc([GOOD, GOOD])
    with pytest.raises(SystemExit, match="nothing published"):
        F.run(env, live=True, client_factory=lambda: fake, sleep=lambda s: None)
    assert fake.calls == 2
