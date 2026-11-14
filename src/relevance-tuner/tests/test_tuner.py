import json
import random

import pandas as pd
import pytest

from trade_risk_tuning import chains, dataset, evaluate, events, llm, pairs, profiles, prompts
from trade_risk_tuning.schema import Event, Good, Judgment, Pair, Profile


def ev(i, day="20260921", cat="policy", **kw):
    base = {"id": f"e{i}", "dkey": f"k{i}", "day": day, "crawl_time": f"2026-09-21 1{i % 10}:00:00+00:00", "title": f"t{i}",
                "source": "reuters.com", "url": f"https://x/{i}", "label": "relevant", "category": cat}
    return Event(**(base | kw))


def prof(i, home="US", partners=("VN",), hs="7604", sector="metals", role="importer"):
    return Profile(id=f"u{i:04d}", text="we import aluminium extrusions from vietnam", role=role, home=home,
                   goods=[Good(label="aluminium extrusions", hs=hs)], partners=list(partners), sectors=[sector])


JUDGE = {"relevance": "direct", "urgency": "high", "touches": "your extrusions", "why": "Duties passed."}
NONE = {"relevance": "none", "urgency": "low", "touches": "", "why": ""}


def test_cards_keep_relevant_and_borderline_once_per_story_and_render_their_tags():
    f = pd.DataFrame([
        {"GKGRECORDID": "a", "dkey": "k1", "crawl_time": pd.Timestamp("2026-09-21 10:00", tz="UTC"), "judge_status": "ok",
         "label": "relevant", "category": "policy", "summary": "US duties on extrusions", "sectors": ["metals"],
         "implementers": ["US"], "affected": ["CN"], "instrument": "trade_defence", "stage": "passed",
         "hs_codes": ["7604"], "title": "US slaps duties", "SourceCommonName": "reuters.com",
         "DocumentIdentifier": "https://r/1", "day": "20260921"},
        {"GKGRECORDID": "b", "dkey": "k1", "crawl_time": pd.Timestamp("2026-09-21 11:00", tz="UTC"), "judge_status": "ok",
         "label": "relevant", "category": "policy", "title": "copy", "day": "20260921"},
        {"GKGRECORDID": "c", "dkey": "k2", "crawl_time": pd.Timestamp("2026-09-21 12:00", tz="UTC"), "judge_status": "ok",
         "label": "none", "category": "none", "title": "not trade", "day": "20260921"},
        {"GKGRECORDID": "d", "dkey": "k3", "crawl_time": pd.Timestamp("2026-09-21 12:00", tz="UTC"), "judge_status": "ok",
         "label": "borderline", "category": "disruption", "disruption_type": "strike", "chokepoint": "none",
         "disruption_countries": ["CA"], "title": "port strike", "day": "20260921"},
    ])
    cs = events.cards(f)
    assert [c.id for c in cs] == ["a", "d"]
    text = events.render(cs[0])
    assert "Implemented by: US" in text and "Stage: passed" in text and "HS codes: 7604" in text
    assert "Chokepoint" not in events.render(cs[1]) and "Disruption: strike" in events.render(cs[1])


def test_overlap_finds_goods_and_countries_and_eu_membership():
    p = prof(1)
    e = ev(1, implementers=["US"], affected=["VN"], hs_codes=["7604"], sectors=["metals"])
    assert pairs.overlap(p, e) == (2 + 1 + 2, True, True)
    de = prof(2, home="DE", partners=("CN",))
    assert pairs.overlap(de, ev(2, implementers=["EU"], affected=["CN"], sectors=["chemicals_plastics"]))[1:] == (True, False)


def test_pick_pairs_each_event_with_overlap_near_miss_and_random_users():
    ps = [prof(1), prof(2, partners=("MX",), hs="8424", sector="machinery"), prof(3, home="IN", partners=("BD",),
          hs="6109", sector="textiles_apparel")] + [prof(i, home="BR", partners=("AR",), hs="0901", sector="agri_food")
                                                     for i in range(4, 12)]
    e = ev(1, implementers=["US"], affected=["VN"], hs_codes=["7604"], sectors=["metals"])
    out = pairs.pick([e], ps, random.Random(0))
    reasons = {p.reason: p.profile_id for p in out}
    assert reasons["overlap"] == "u0001"
    assert reasons["near_miss"] == "u0002"   # shares the US, not the goods
    assert len({p.id for p in out}) == len(out)


def test_split_holds_out_the_last_days_and_some_users():
    evs = {f"e{i}": ev(i, day=d) for i, d in enumerate(["20260921"] * 5 + ["20260926", "20260927"])}
    ps = [prof(i) for i in range(20)]
    prs = [Pair(id=f"{p.id}:{e}", profile_id=p.id, event_id=e, reason="random") for p in ps for e in evs]
    parts, held = dataset.split(prs, evs, ps, test_days=2, held_out=0.2, val_share=0.2, seed=1)
    assert held["test_days"] == ["20260926", "20260927"] and len(held["held_out_users"]) == 4
    assert all(evs[p.event_id].day in held["test_days"] for p in parts["test"])
    train_users = {p.profile_id for p in parts["train"] + parts["val"]}
    assert not train_users & set(held["held_out_users"])
    assert not {evs[p.event_id].dkey for p in parts["train"]} & {evs[p.event_id].dkey for p in parts["val"]}


def test_examples_are_in_the_gemini_tuning_format(tmp_path):
    p, e = prof(1), ev(1, implementers=["US"])
    ex = dataset.example(p, e, JUDGE)
    assert ex["systemInstruction"]["parts"][0]["text"] == prompts.STUDENT_SYSTEM
    assert [c["role"] for c in ex["contents"]] == ["user", "model"]
    assert json.loads(ex["contents"][1]["parts"][0]["text"]) == JUDGE
    assert "USER\nIn their words:" in ex["contents"][0]["parts"][0]["text"]
    parts = {"train": [Pair(id="u0001:e1", profile_id="u0001", event_id="e1", reason="overlap")], "val": [], "test": []}
    stats = dataset.write(tmp_path, parts, {"u0001": p}, {"e1": e}, {"u0001:e1": JUDGE})
    assert stats["train"]["examples"] == 1 and (tmp_path / "test.jsonl").read_text() == ""


def test_metrics_count_invalid_answers_as_wrong_and_report_alert_quality():
    rows = [(JUDGE, JUDGE), (JUDGE, NONE), (NONE, NONE), (NONE, None),
            ({**JUDGE, "relevance": "indirect", "urgency": "medium"}, {**JUDGE, "relevance": "indirect"})]
    m = evaluate.metrics(rows)
    assert m["valid"] == 0.8 and m["relevance_accuracy"] == 0.6
    assert m["alert_precision"] == 1.0 and m["alert_recall"] == pytest.approx(2 / 3, abs=1e-4)
    assert m["direct_recall"] == 0.5 and m["urgency_agreement"] == 0.5


def test_profile_draws_are_reproducible_and_mostly_grounded_in_the_stream():
    evs = [ev(i, sectors=["metals"], implementers=["US"], affected=["CN", "VN"]) for i in range(10)]
    a = [profiles.draw(i, evs, random.Random(3)) for i in range(5)]
    b = [profiles.draw(i, evs, random.Random(3)) for i in range(5)]
    assert a == b
    many = [profiles.draw(i, evs, rng) for i, rng in enumerate([random.Random(7)] * 200)]
    assert sum(d["sector"] == "metals" for d in many) > 120
    p = profiles.build(a[0], {"text": " hi ", "goods": [{"label": "Steel Pipes", "hs": "7306.30"}, {"label": "x", "hs": "ab"}]})
    assert p.text == "hi" and [(g.label, g.hs) for g in p.goods] == [("steel pipes", "7306")]


def test_parse_rejects_invalid_json_and_cache_skips_failures(tmp_path):
    assert llm.parse('{"relevance": "none", "urgency": "low", "touches": "", "why": ""}', Judgment) == NONE
    assert llm.parse('{"relevance": "maybe"}', Judgment) is None and llm.parse("", Judgment) is None
    c = tmp_path / "c.jsonl"
    c.write_text(json.dumps({"key": "a", "outcome": "ok"}) + "\n" + json.dumps({"key": "b", "outcome": "failed"}) + "\n")
    assert set(llm.read_cache(c)) == {"a"}
    t = llm.Target(model="m")
    assert llm.key(t, "s", "u", "J") != llm.key(t, "s", "u2", "J")


def test_held_out_users_can_be_fixed_so_a_later_round_keeps_the_test():
    evs = {f"e{i}": ev(i, day=d) for i, d in enumerate(["20260921"] * 5 + ["20260926"])}
    ps = [prof(i) for i in range(10)]
    prs = [Pair(id=f"{p.id}:{e}", profile_id=p.id, event_id=e, reason="random") for p in ps for e in evs]
    parts, held = dataset.split(prs, evs, ps, test_days=1, held_out=0.5, val_share=0.0, seed=1,
                                held_users={"u0003"})
    assert held["held_out_users"] == ["u0003"]
    assert "u0003" not in {p.profile_id for p in parts["train"]} and len(parts["test"]) == 10


def test_indirect_examples_can_be_repeated_in_train_only(tmp_path):
    p, e1, e2 = prof(1), ev(1), ev(2)
    ind = {**JUDGE, "relevance": "indirect"}
    pairs_ = [Pair(id=f"u0001:{e}", profile_id="u0001", event_id=e, reason="overlap") for e in ("e1", "e2")]
    parts = {"train": pairs_, "val": [], "test": pairs_}
    stats = dataset.write(tmp_path, parts, {"u0001": p}, {"e1": e1, "e2": e2}, {"u0001:e1": ind, "u0001:e2": NONE},
                          repeat={"indirect": 2})
    assert stats["train"]["by_relevance"] == {"indirect": 2, "none": 1}
    assert stats["test"]["by_relevance"] == {"indirect": 1, "none": 1}


def test_chain_users_are_drawn_from_the_given_days_and_checked():
    evs = [ev(1, implementers=["US"], products="steel"), ev(2, day="20260927", implementers=["US"], products="x"),
           ev(3)]   # no countries: nothing to build a chain on
    pool = chains.eligible(evs, {"20260921"})
    assert [e.id for e in pool] == ["e1"]
    ds = chains.draws(pool, random.Random(1), third_share=1.0)
    assert len(ds) == 3 and ds[-1]["chain"] == "third_country" and len({d["chain"] for d in ds}) == 3
    good = {"role": "Importer", "home": "us", "partners": ["MX", "US"], "goods": [{"label": "Car parts", "hs": "870899"}],
            "text": "we import car parts from mexico"}
    u = chains.build(ds[0], good)
    assert u.home == "US" and u.partners == ["MX"] and u.goods[0].hs == "8708" and u.role == "importer"
    assert chains.build(ds[0], {**good, "partners": ["US"]}) is None   # no partner left once home is removed
    assert chains.pair(u, ds[0]).reason.startswith("chain_")
    assert "CHAIN: " in chains.prompt(ds[0], pool[0]) and "Title: t1" in chains.prompt(ds[0], pool[0])
