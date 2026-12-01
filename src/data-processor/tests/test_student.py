"""Layer 2 scored by the Jev student (student.py), against a fake student API (httpx.MockTransport): the scores and
keep decisions it writes, its own threshold, the cache, one call per batch of articles, the live path end to end
without Jev, an outage, and the switch back to Jev. Nothing here touches the network."""

import json

import httpx
import pandas as pd
import pytest
from test_layer2 import FakeJev, _batch
from test_layer3 import BAKERY, GRAIN, OIL, PORT, TRADE, FakeGemini, FakeWeb, clean  # noqa: F401

from trade_risk_processor import config, layer2, live, steps, steps_layer2, steps_layer3, student, stories

MON = "20261019"
AM, PM = "000000", "120000"
MORNING = ((TRADE, "a.com"), (BAKERY, "b.com"), (OIL, "e.com"))
NOON = ((PORT, "c.com"), (GRAIN, "d.com"))


class FakeStudent:
    """The model-deploy API: /v1/model and /v1/score/batch. Trade words score high (policy), "port" is a disruption,
    the rest low. Counts calls and articles; `down` makes every request fail with 503."""

    def __init__(self, threshold=0.61, run_id="minilm-test-1"):
        self.threshold, self.run_id, self.down = threshold, run_id, False
        self.calls, self.scored = 0, []
        self.transport = httpx.MockTransport(self.handle)

    def one(self, a: dict) -> dict:
        t = a["title"].lower()
        hit = any(w in t for w in ("tariff", "port", "export", "sanction"))
        p = ({"p_policy": 0.1, "p_disruption": 0.85, "p_none": 0.05} if t.startswith("port") else
             {"p_policy": 0.85, "p_disruption": 0.1, "p_none": 0.05} if hit else
             {"p_policy": 0.03, "p_disruption": 0.02, "p_none": 0.95})
        te = 0.7 if hit else 0.1
        score = (1 - p["p_none"] + te) / 2
        return {"score": score, "kept": score >= self.threshold, "category": max(p, key=p.get)[2:], **p,
                "trade_effect": te}

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503)
        if request.url.path == "/v1/model":
            # the fields of the deployed API's answer that layer 2 reads (GET /v1/model, 2026-11-28)
            return httpx.Response(200, json={"registry": {"model": "jev-student", "version": "1", "uri": "gs://x"},
                                             "run_id": self.run_id, "kind": "minilm", "threshold": self.threshold,
                                             "budget": 0.12, "max_batch": 256})
        assert request.url.path == "/v1/score/batch"
        arts = json.loads(request.content)["articles"]
        assert len(arts) <= student.BATCH
        for a in arts:
            assert set(a) == {"title", "source", "url", "locations", "organizations"}
            assert a["locations"] == ["United States", "Shanghai, China"] and isinstance(a["organizations"], list)
        self.calls += 1
        self.scored += [a["title"] for a in arts]
        return httpx.Response(200, json={"model_run_id": self.run_id, "threshold": self.threshold,
                                         "results": [self.one(a) for a in arts]})


@pytest.fixture
def scored_by_student(monkeypatch):
    monkeypatch.setattr(config, "LAYER2_SCORER", "student")


def _scores(day=MON):
    return pd.read_parquet(steps_layer2.current(day)[0] / "scores.parquet")


def test_scores_keep_decisions_and_manifest(clean, scored_by_student):
    _batch(clean, MON + AM, list(MORNING))
    _batch(clean, MON + PM, list(NOON))
    steps.run_day(MON)
    api = FakeStudent()
    m = steps_layer2.run_day(MON, transport=api.transport)
    S = _scores()
    assert list(S.columns) == list(layer2.SCORES) and S["scored"].all()
    assert S["kept"].tolist() == [True, False, True, True, True]                  # the bakery is dropped
    assert S["score"].round(3).tolist() == [0.825, 0.075, 0.825, 0.825, 0.825]    # (1 - P(none) + trade effect) / 2
    assert S["category"].tolist() == ["policy", "none", "policy", "disruption", "policy"]
    assert S["p_disruption"].round(2).tolist()[3] == 0.85 and S["sector"].isna().all()   # no tags from the student
    assert (S["model"] == "jev-student/minilm-test-1").all() and (S["tokens"] == 0).all()
    assert m["scorer"] == "student" and m["question_set"] | {} == {
        "name": "jev_student", "fingerprint": "minilm-test-1", "score_source": layer2.score_source(),
        "model": "jev-student/minilm-test-1", "registry_version": "1", "kind": "minilm", "url": config.STUDENT_URL}
    assert m["threshold"] == {"value": 0.61, "version": "minilm-test-1", "budget": config.BUDGET}
    assert m["counts"] == {"articles": 5, "scored": 5, "unscored": 0, "kept": 4, "kept_unscored": 0}
    assert m["jev"]["new_calls"] == 1 and m["jev"]["new_usd"] == 0 and api.calls == 1    # one call for the day
    w = json.loads(steps_layer2.weekly_path(MON).read_text())
    assert w["models"] == ["jev-student/minilm-test-1"] and not [a for a in w["alerts"] if "answers from" in a]


def test_the_threshold_is_the_models_own(clean, scored_by_student):
    _batch(clean, MON + AM, list(MORNING))
    _batch(clean, MON + PM, list(NOON))
    steps.run_day(MON)
    m = steps_layer2.run_day(MON, transport=FakeStudent(threshold=0.9).transport)
    assert m["threshold"]["value"] == 0.9 and not _scores()["kept"].any()          # 0.825 is under this model's cut


def test_scores_are_cached_per_model(clean, scored_by_student):
    _batch(clean, MON + AM, list(MORNING))
    api = FakeStudent()
    steps.run_day(MON, through=MON + AM)
    a = steps_layer2.run_day(MON, transport=api.transport)
    assert api.scored == [TRADE, BAKERY, OIL]
    _batch(clean, MON + PM, list(NOON))
    steps.run_day(MON)
    b = steps_layer2.run_day(MON, transport=api.transport)
    assert api.scored[3:] == [PORT, GRAIN] and b["jev"]["cached"] == 3             # only the new batch is scored
    assert b["run_id"] != a["run_id"]
    again = steps_layer2.run_day(MON, transport=api.transport)
    assert again["run_id"] == b["run_id"] and api.calls == 2                       # an unchanged day keeps its run
    newer = FakeStudent(run_id="minilm-test-2")                                    # another model: its own scores
    c = steps_layer2.run_day(MON, transport=newer.transport)
    assert len(newer.scored) == 5 and c["run_id"] != b["run_id"] and c["question_set"]["fingerprint"] == "minilm-test-2"


def test_many_articles_go_in_batches(clean, scored_by_student, monkeypatch):
    monkeypatch.setattr(student, "BATCH", 2)
    _batch(clean, MON + AM, [(f"Tariff number {i} on widgets", f"s{i}.com") for i in range(5)])
    steps.run_day(MON, through=MON + AM)
    api = FakeStudent()
    m = steps_layer2.run_day(MON, transport=api.transport)
    assert api.calls == 3 and m["jev"]["new_calls"] == 3 and m["counts"]["kept"] == 5


def test_the_live_path_runs_without_jev(clean, scored_by_student):
    _batch(clean, MON + AM, list(MORNING))
    api, web, gem, jev = FakeStudent(), FakeWeb(), FakeGemini(), FakeJev()
    web.titles |= {h: t for t, h in MORNING + NOON}
    r = live.run(jev=jev, gemini=gem, transport=web.transport, student=api.transport)
    assert r["layer2_scorer"] == "student" and jev.calls == {} and api.calls == 1
    assert r["calls"] == {"jev": 1, "gemini": 2, "fetches": 2} and r["in_batch"]["layer2"] == 2
    assert [s["title"] for s in stories.read(live.root() / "stories" / f"{MON}.jsonl")] == [TRADE]
    _batch(clean, MON + PM, list(NOON))
    r = live.run(jev=jev, gemini=gem, transport=web.transport, student=api.transport)
    assert api.scored == [TRADE, BAKERY, OIL, PORT, GRAIN] and jev.calls == {}
    assert r["day_so_far"]["stories"] == 3 and steps_layer3.current(MON)[1]["layer2"]["kept"] == 4


def test_an_outage_publishes_nothing(clean, scored_by_student, monkeypatch):
    monkeypatch.setattr(config, "STUDENT_ATTEMPTS", 2)
    _batch(clean, MON + AM, list(MORNING))
    steps.run_day(MON, through=MON + AM)
    api = FakeStudent()
    api.down = True
    with pytest.raises(SystemExit, match="did not answer /v1/model after 2 attempts .HTTP 503.; no layer-2 run"):
        steps_layer2.run_day(MON, transport=api.transport)
    assert steps_layer2.current(MON) is None
    api.down = False
    assert steps_layer2.run_day(MON, transport=api.transport)["counts"]["kept"] == 2


def test_jev_is_one_setting_away_and_shares_nothing(clean, monkeypatch):
    _batch(clean, MON + AM, list(MORNING))
    steps.run_day(MON, through=MON + AM)
    monkeypatch.setattr(config, "LAYER2_SCORER", "student")
    api = FakeStudent()
    s = steps_layer2.run_day(MON, transport=api.transport)
    monkeypatch.setattr(config, "LAYER2_SCORER", "jev")
    jev = FakeJev()
    j = steps_layer2.run_day(MON, call=jev)
    assert j["scorer"] == "jev" and j["run_id"] != s["run_id"] and sum(jev.calls.values()) == 3   # asked again
    assert j["threshold"]["value"] == config.THRESHOLD and (_scores()["model"] != "jev-student/minilm-test-1").all()
    assert steps_layer2.plan(MON, MON)["scorer"] == "jev"
    monkeypatch.setattr(config, "LAYER2_SCORER", "student")
    p = steps_layer2.plan(MON, MON, transport=api.transport)
    assert p["scorer"] == "student" and p["to_call"] == 0 and p["usd"] == 0       # its scores are still cached


def test_a_field_over_the_apis_limit_is_cut_not_refused():
    from types import SimpleNamespace

    long = SimpleNamespace(title="a" * 1659, SourceCommonName="s" * 400, DocumentIdentifier="u" * 4000,
                           Locations=None, Organizations=None)
    a = student.article(long)
    assert (len(a["title"]), len(a["source"]), len(a["url"])) == (1000, 300, 3000)
    none = SimpleNamespace(title=None, SourceCommonName=None, DocumentIdentifier=None, Locations=None,
                           Organizations=None)
    assert student.article(none)["title"] == "(no title)"


def test_one_refused_article_does_not_stop_the_batch():
    def handler(request):
        arts = json.loads(request.content)["articles"]
        if any(a["title"] == "bad" for a in arts):
            return httpx.Response(422, json={"detail": "no"})
        return httpx.Response(200, json={"results": [{"score": 0.9, "p_policy": 0.9, "p_disruption": 0.05,
                                                      "p_none": 0.05, "trade_effect": 0.9} for _ in arts]})

    arts = [{"title": t, "source": "", "url": "", "locations": [], "organizations": []} for t in ("a", "bad", "c")]
    got, calls = student.score(arts, httpx.MockTransport(handler))
    assert [g["score"] for g in got] == [0.9, 0.0, 0.9] and got[1]["p_none"] == 1.0
    assert calls == 3
