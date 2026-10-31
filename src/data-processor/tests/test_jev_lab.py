"""Jev question lab, offline: a fake Jev answers from keywords, so no API key or network is needed."""

import json

import pandas as pd
import pytest

pytest.importorskip("typesafe_sdk", reason="jev group not installed (uv sync --group jev)")

from trade_risk_processor.jev_lab import cli, client, evaluate, gold, questions  # noqa: E402
from trade_risk_processor.jev_lab.inputs import slug, state  # noqa: E402


def fake_answers(st: dict, qs: dict) -> dict:
    hit = any(w in (st.get("title") or "").lower() for w in ("tariff", "port", "export", "sanction", "diesel"))
    p = 0.9 if hit else 0.1
    out = {}
    for name, q in qs.items():
        crit = list(q.criteria) if getattr(q, "type", None) == "choice" else []   # a Noul's criteria are true/false
        if crit:
            probs = {c: (1 - p) / max(len(crit) - 1, 1) for c in crit}
            if "none" in probs:
                probs["none"] = 1 - p
                first = next(c for c in crit if c != "none")
                probs[first] = p
            best = max(probs, key=probs.get)
            out[name] = {"choice": best, "confidence": probs[best], "probabilities": probs}
        else:
            out[name] = {"noul": p}
    return out


class Counter:
    def __init__(self):
        self.n = 0

    async def __call__(self, st, qs):
        self.n += 1
        return fake_answers(st, qs), 100


def test_every_shipped_set_loads_and_scores():
    for name in questions.available():
        mod = questions.load(name)
        a = fake_answers({"title": "New tariffs on steel"}, mod.QUESTIONS)
        assert 0.0 <= mod.score(a) <= 1.0
        if hasattr(mod, "tags"):
            assert isinstance(mod.tags(a), dict)


def test_v2_scope_keep_rule_matches_the_frozen_rule():
    v2 = questions.load("v2_scope")
    a = {"category": {"probabilities": {"none": 0.6}}, "trade_effect": {"noul": 0.3}}
    assert v2.score(a) == pytest.approx(0.4)          # 1 - P(none) wins
    a = {"category": {"probabilities": {"none": 0.9}}, "trade_effect": {"noul": 0.7}}
    assert v2.score(a) == pytest.approx(0.7)          # trade_effect wins


def test_fingerprint_changes_with_inputs():
    v2 = questions.load("v2_scope")
    before = questions.fingerprint(v2)
    v2.INPUTS, old = ("title",), v2.INPUTS
    try:
        assert questions.fingerprint(v2) != before
    finally:
        v2.INPUTS = old


def test_slug_and_state():
    assert slug("https://site.com/news/2026/10/14/trump-waives-russia-sanctions-1234567.html") == \
        "trump waives russia sanctions"
    s = state({"title": "T", "source": "s.com", "url": None, "locations": [], "crawl_time": "2026-09-28 01:00"},
              ("title", "source", "url_words", "locations", "date"))
    assert s == {"title": "T", "source": "s.com", "date": "2026-09-28"}   # empty fields are left out


def test_cache_makes_reruns_free(tmp_path):
    qs = questions.load("template").QUESTIONS
    states = [{"title": "tariff a"}, {"title": "football b"}]
    calls = Counter()
    r1 = client.ask(states, qs, tmp_path / "c.jsonl", call=calls)
    r2 = client.ask(states, qs, tmp_path / "c.jsonl", call=calls)
    assert (r1["new_calls"], r2["new_calls"], calls.n) == (2, 0, 2)
    assert r1["tokens"] == 200 and r2["tokens"] == 0
    assert r2["answers"][client.key(states[0])]["kind"]["choice"] == "policy"


def toy() -> pd.DataFrame:
    # 4 relevant (2 weighted heavily), 4 not; layer 1 keeps all but the last
    return pd.DataFrame({
        "stratum": ["a"] * 4 + ["b"] * 4, "weight": [1, 1, 10, 10, 1, 1, 1, 1],
        "rel": [True, True, True, True, False, False, False, False],
        "category": ["policy", "disruption", "policy", "disruption", "none", "none", "none", "none"],
        "coarse": [True] * 7 + [False], "score": [0.9, 0.8, 0.7, 0.2, 0.6, 0.3, 0.1, 0.95],
        "title": list("abcdefgh"), "products": [[]] * 8,
    })


def test_metrics_and_threshold():
    d = toy()
    k = evaluate.kept(d, 0.65)
    assert evaluate.recall(d, k, weighted=False) == pytest.approx(0.75)
    assert evaluate.recall(d, k) == pytest.approx(12 / 22)
    assert evaluate.precision(d, k, weighted=False) == pytest.approx(1.0)
    assert evaluate.pick_threshold(d, 1.0, weighted=False) == pytest.approx(0.2)
    assert evaluate.pick_threshold(d, 0.5, weighted=False) == pytest.approx(0.8)
    rep = evaluate.report(d, 0.65)
    assert rep["missed_relevant"] == ["d"] and rep["recall_policy_unweighted"] == 1.0


def test_full_run_on_the_real_gold_weeks(tmp_path, monkeypatch):
    """End to end with the fake Jev: loads both gold weeks, writes a result file and the leaderboard."""
    monkeypatch.setattr(cli, "EXP", tmp_path)
    mod = questions.load("template")
    calls = Counter()
    d, res = cli.score_week(mod, gold.TEST_WEEK, False, 20, call=calls)
    assert res["errors"] == 0 and d.loc[d["coarse"], "score"].notna().all()
    assert d.loc[~d["coarse"], "score"].isna().all()           # layer 1 rejects are never sent to Jev
    rep = evaluate.report(d, evaluate.pick_threshold(d, 0.9))
    assert 0 < rep["kept_per_week"] <= rep["coarse_kept_per_week"]
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "template.json").write_text(json.dumps({
        "set": "template", "author": "x", "description": "d", "inputs": ["title"], "questions": ["kind"],
        "git_commit": "abc", "test": rep}))
    assert "| template |" in cli.write_leaderboard().read_text()
