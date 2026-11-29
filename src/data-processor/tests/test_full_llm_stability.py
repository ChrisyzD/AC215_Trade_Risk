"""Full-LLM stability experiment: synthetic inputs, a fake client; no data, no network, no model call."""

import json

import pytest

from trade_risk_processor.event_cluster import full_llm as fl
from trade_risk_processor.event_cluster import full_llm_stability as st


def _inp():
    def m(a, i):
        return {"mention_id": f"{a}:m{i:02d}", "article_id": a, "mention_index": i, "description": f"d {a}{i}",
                "modality": "actual", "is_primary": i == 0, "evidence_confidence": "high", "event_date": None,
                "effective_date": None, "chunk_ids": [f"{a}:000"], "crawl_time": "2026-10-12T00:00:00Z"}
    arts = [{"article_id": a, "title": f"t {a}", "source": "s", "first_seen": "2026-10-12T00:00:00Z",
             "page_date": None, "mentions": [m(a, 0)] + ([m(a, 1)] if a == "b" else []),
             "evidence": [(f"{a}:000", "x")]} for a in ("a", "b", "c")]
    return {"articles": arts, "mentions": [x for a in arts for x in a["mentions"]], "n_input_articles": 3,
            "n_no_event_articles": 0, "pins": {"p": 1}, "risk_reasons": {}, "mention_ids_sha256": "h"}


@pytest.fixture
def synthetic(monkeypatch):
    monkeypatch.setattr(fl, "load_inputs", lambda d: _inp())
    monkeypatch.setattr(fl, "price_today", lambda: {"input": 1.5, "output": 7.5})


def test_s1_keeps_the_baseline_prompt_and_s2_only_reorders(synthetic, tmp_path):
    inp0, p0 = st.inputs(tmp_path, None)
    assert p0 == fl.render(_inp())
    inp1, p1 = st.inputs(tmp_path, 3)
    assert sorted(m["mention_id"] for m in inp1["mentions"]) == sorted(m["mention_id"] for m in inp0["mentions"])
    assert st.RANDOM in p1 and st.CHRONO not in p1
    b = next(a for a in inp1["articles"] if a["article_id"] == "b")
    assert [m["mention_index"] for m in b["mentions"]] == [0, 1]          # order within an article kept


def test_seed_changes_the_request_key_only_through_settings():
    r1, r2 = st.request("P", 216), st.request("P", 217)
    assert r1["settings"]["seed"] == 216 and r1["system"] == r2["system"] == fl.SYSTEM
    assert {k: v for k, v in r1.items() if k != "settings"} == {k: v for k, v in r2.items() if k != "settings"}


class Fake:
    def __init__(self):
        self.seeds = []

    def generate(self, system, prompt, schema_, settings):
        self.seeds.append(settings["seed"])
        ans = {"clusters": [{"cluster_key": "E1", "label": "l", "mention_ids": ["a:m00", "b:m00"], "rationale": "r",
                             "uncertain": False},
                            {"cluster_key": "E2", "label": "l", "mention_ids": ["b:m01"], "rationale": "r",
                             "uncertain": False},
                            {"cluster_key": "E3", "label": "l", "mention_ids": ["c:m00"], "rationale": "r",
                             "uncertain": False}],
               "uncertain_mentions": [], "cluster_relations": []}
        return {"text": json.dumps(ans), "model_version": "v", "finish_reason": "STOP",
                "usage": {"prompt_tokens": 100, "output_tokens": 10, "thinking_tokens": 0, "total_tokens": 110}}


def test_run_publishes_in_its_own_namespace_and_replays_from_cache(synthetic, tmp_path):
    fake = Fake()
    r = st.run_one(tmp_path, "S1", {"seed": 216, "shuffle": None}, live=True, client_factory=lambda: fake)
    assert r["published"] and fake.seeds == [216] and r["clusters"] == 3
    assert (tmp_path / st.OUT_REL / "runs" / r["run_id"] / "student_assignments.parquet").exists()
    assert not (tmp_path / "events/clustering/full_llm").exists()       # the baseline namespace is untouched
    r2 = st.run_one(tmp_path, "S1", {"seed": 216, "shuffle": None}, live=False)
    assert r2["kept"] and r2["run_id"] == r["run_id"] and fake.seeds == [216]      # no duplicate run
    v = st.verify(tmp_path)
    assert v["failed"] == [] and v["runs"][0]["assignments_rebuild"] and v["ledger_requests"] == 1


def test_offline_run_without_cache_is_refused(synthetic, tmp_path):
    with pytest.raises(SystemExit):
        st.run_one(tmp_path, "S2", {"seed": 215, "shuffle": 1}, live=False)
