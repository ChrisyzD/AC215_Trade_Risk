"""The processor's layer 2 on synthetic batches and a fake Jev: the Jev input equals the evaluation's, one scores row
per layer-1 article, the threshold, the week's cache, retries and the strict / allow-unscored policy, the weekly
record, and the pins that tie it to the set and threshold chosen in experiments/layer2/QUESTION_SETS.md."""

import json
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from trade_risk_processor import cli, config, layer2, runs, steps, steps_layer2
from trade_risk_processor.jev_lab import client

MON, TUE = "20261019", "20261020"
TRADE = "Tariffs on steel imports rise"
PORT = "Port strike halts shipping"
GRAIN = "Grain exports halted by drought"
FLAKY = "Export ban on rice announced"      # fails the first time it is asked
BROKEN = "Sanctions widened on oil tankers"  # always fails


def _batch(clean, ts, rows):
    """One collector batch with the fields layer 2 reads; rows are (title, source)."""
    df = pd.DataFrame([{"GKGRECORDID": f"{ts}-{i}", "SourceCommonName": src,
                        "DocumentIdentifier": f"https://{src}/news/{ts}-{i}-trade-story.html",
                        "Themes": "WB_698_TRADE;EPU_POLICY", "V2Themes": "",
                        "Locations": "1#United States#US#US#39.8#-98.5#US;4#Shanghai, China#CH#CH23#31.2#121.5#-1",
                        "Organizations": "world trade organization;acme steel",
                        "title": title, "crawl_time": pd.Timestamp(ts, tz="UTC"), "batch_ts": ts}
                       for i, (title, src) in enumerate(rows)],
                      columns=["GKGRECORDID", "SourceCommonName", "DocumentIdentifier", "Themes", "V2Themes",
                               "Locations", "Organizations", "title", "crawl_time", "batch_ts"])
    df = df.astype({c: "str" for c in df.columns if c != "crawl_time"} | {"crawl_time": "datetime64[us, UTC]"})
    df.to_parquet(clean / f"{ts}.parquet", index=False)


def _day(clean, day, morning=(), noon=()):
    _batch(clean, f"{day}000000", list(morning))
    _batch(clean, f"{day}120000", list(noon))


class FakeJev:
    """Answers by title: trade words score high, others low. Counts calls per title; FLAKY fails once, BROKEN always."""

    def __init__(self, fail_all=False):
        self.calls, self.fail_all = {}, fail_all

    async def __call__(self, st, qs):
        t = st.get("title", "")
        self.calls[t] = self.calls.get(t, 0) + 1
        if self.fail_all or t == BROKEN or (t == FLAKY and self.calls[t] == 1):
            raise RuntimeError("503 unavailable")
        hit = any(w in t.lower() for w in ("tariff", "port", "export", "sanction"))
        p = {"policy": 0.8, "disruption": 0.1, "none": 0.1} if hit else {"policy": 0.05, "disruption": 0.05, "none": 0.9}
        answers = {name: ({"choice": max(p, key=p.get), "confidence": max(p.values()), "probabilities": p}
                          if name == "category" else {"noul": 0.7 if hit else 0.1} if name == "trade_effect"
                          else {"choice": "other", "confidence": 1.0, "probabilities": {"other": 1.0}})
                   for name in qs}
        return answers, 100, client.MODEL


@pytest.fixture
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean/gkg")
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "processed/layer1")
    monkeypatch.setattr(config, "OUT2_DIR", tmp_path / "processed/layer2")
    monkeypatch.setattr(config, "BATCH_MINUTES", 720)
    monkeypatch.setattr(config, "JEV_RETRY_WAIT_S", 0.0)
    (tmp_path / "clean/gkg").mkdir(parents=True)
    return tmp_path / "clean/gkg"


def _week(clean):
    _day(clean, MON, [(TRADE, "a.com"), ("Local bakery wins award", "b.com"), (PORT, "c.com")], [(GRAIN, "d.com")])
    _day(clean, TUE, [(FLAKY, "e.com")], [(TRADE + " - Site B", "f.com")])
    steps.run(MON, TUE)


def _scores(day):
    return pd.read_parquet(steps_layer2.current(day)[0] / "scores.parquet")


def test_pinned_to_the_chosen_set_and_threshold():
    from trade_risk_processor.jev_lab.questions import v2_mean
    from trade_risk_processor.layer2_eval import jev as l2_jev
    # Changing the questions, inputs, model or score() breaks these: evaluate the change (experiments/layer2) first
    assert layer2.fingerprint() == config.LAYER2_FINGERPRINT and layer2.SET.NAME == config.LAYER2_SET
    assert layer2.score_source() == config.LAYER2_SCORE_SOURCE == l2_jev.score_source(v2_mean)
    assert client.MODEL == "jev-1.14.0"
    assert (config.THRESHOLD, config.BUDGET) == (0.605, 0.12)


def test_jev_input_is_the_evaluations(clean, tmp_path):
    from trade_risk_processor.layer1_eval import frame
    from trade_risk_processor.layer1_eval import jev as l1_jev
    _week(clean)
    out = tmp_path / "frame.parquet"
    frame.build(MON, clean, out, allow_missing=True)
    F = pd.read_parquet(out).set_index("GKGRECORDID")
    for day in (MON, TUE):
        f, _ = steps_layer2.articles(day)
        ours = layer2.states(f)
        theirs = l1_jev.states(F.loc[f["GKGRECORDID"]], layer2.SET.INPUTS)
        assert ours == theirs and len(ours) == len(f) > 0
        assert all({"title", "source", "url_words", "locations", "organizations", "date"} == set(s) for s in ours)


def test_every_article_gets_a_row_and_the_week_is_cached(clean):
    _week(clean)
    jev = FakeJev()
    ms = steps_layer2.run(MON, TUE, call=jev)
    for day, m in zip((MON, TUE), ms):
        S, f = _scores(day), pd.read_parquet(steps.current(day)[0] / "articles.parquet")
        assert S["GKGRECORDID"].tolist() == f["GKGRECORDID"].tolist() and list(S.columns) == list(layer2.SCORES)
        assert S["scored"].all() and (S["kept"] == (S["score"] >= config.THRESHOLD)).all()
        assert S["score"].tolist() == pytest.approx([(1 - S.loc[i, "p_none"] + S.loc[i, "trade_effect"]) / 2
                                                     for i in S.index])
        assert m["counts"]["articles"] == len(S) and m["counts"]["kept"] == int(S["kept"].sum())
        assert m["question_set"] == {"name": "v2_mean", "fingerprint": config.LAYER2_FINGERPRINT,
                                     "score_source": config.LAYER2_SCORE_SOURCE, "model": client.MODEL}
        assert m["threshold"] == {"value": 0.605, "version": config.THRESHOLD_VERSION, "budget": 0.12}
        assert json.loads((steps_layer2.current(day)[0] / "manifest.json").read_text()) == m
    assert ms[1]["jev"]["failed_calls"] == 1 and ms[1]["jev"]["passes"] == 2       # FLAKY failed once, then answered
    assert _scores(MON)["kept"].tolist() == [True, False, True, True]              # the bakery scores 0.1
    calls = sum(jev.calls.values())
    again = steps_layer2.run_day(TUE, call=jev)                                    # nothing changed: the run stays
    assert again == ms[1] and sum(jev.calls.values()) == calls
    assert steps_layer2.plan(MON, TUE)["to_call"] == 0


# The cache's identity: an answer is reused only for the same state, questions (and inputs) and model.

def _monday(clean, rows=((TRADE, "a.com"), (PORT, "c.com"))):
    _day(clean, MON, list(rows))
    steps.run_day(MON, allow_missing=True)


def _lines(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def test_cache_hit_for_the_same_article_questions_and_model(clean, monkeypatch):
    _monday(clean)
    jev = FakeJev()
    first = steps_layer2.run_day(MON, call=jev)
    S = _scores(MON)
    monkeypatch.setattr(config, "THRESHOLD_VERSION", "test")   # a new run, but the same questions and model
    again = steps_layer2.run_day(MON, call=jev)
    assert again["run_id"] != first["run_id"]
    assert first["jev"]["new_calls"] == 2 and again["jev"]["new_calls"] == 0 and again["jev"]["cached"] == 2
    assert jev.calls == {TRADE: 1, PORT: 1}
    assert _scores(MON).equals(S) and again["counts"] == first["counts"]


def test_cached_answers_are_traceable(clean):
    _monday(clean)
    m = steps_layer2.run_day(MON, call=FakeJev())
    ident = layer2.cache_identity()
    assert ident == {"question_set": "v2_mean", "fingerprint": config.LAYER2_FINGERPRINT, "model": client.MODEL}
    cache = config.DATA_DIR / m["jev"]["cache"]
    assert cache == config.OUT2_DIR / "jev" / f"{config.LAYER2_FINGERPRINT}-{client.MODEL}" / MON / f"{MON}.jsonl"
    f, _ = steps_layer2.articles(MON)
    lines = _lines(cache)
    assert {x["key"] for x in lines} == {client.key(s) for s in layer2.states(f)}
    # Every line names the questions and model it answered, and they are the ones the manifest names
    assert all((x["question_set"], x["fingerprint"], x["model"]) == ("v2_mean", m["question_set"]["fingerprint"],
                                                                       m["question_set"]["model"]) for x in lines)
    assert _scores(MON)["model"].tolist() == [client.MODEL] * 2


def test_changed_questions_miss_the_cache(clean, monkeypatch):
    from typesafe_sdk import Noul
    _monday(clean)
    jev = FakeJev()
    old = steps_layer2.run_day(MON, call=jev)
    changed = {**layer2.SET.QUESTIONS, "trade_effect": Noul(instructions="A different trade_effect question.")}
    monkeypatch.setattr(layer2.SET, "QUESTIONS", changed)
    assert layer2.fingerprint() != config.LAYER2_FINGERPRINT
    new = steps_layer2.run_day(MON, call=jev)
    assert new["jev"]["cached"] == 0 and new["jev"]["new_calls"] == 2 and jev.calls == {TRADE: 2, PORT: 2}
    assert new["question_set"]["fingerprint"] == layer2.fingerprint() != old["question_set"]["fingerprint"]
    assert new["jev"]["cache"] != old["jev"]["cache"]
    assert len(_lines(config.DATA_DIR / old["jev"]["cache"])) == 2          # the old answers are kept, not reused


def test_changed_model_misses_the_cache(clean, monkeypatch):
    _monday(clean)
    jev = FakeJev()
    old = steps_layer2.run_day(MON, call=jev)
    monkeypatch.setattr(client, "MODEL", "jev-9.9.9")
    new = steps_layer2.run_day(MON, call=jev)                               # FakeJev answers as client.MODEL
    assert new["jev"]["cached"] == 0 and new["jev"]["new_calls"] == 2 and jev.calls == {TRADE: 2, PORT: 2}
    assert new["question_set"]["model"] == "jev-9.9.9"
    assert new["question_set"]["fingerprint"] != old["question_set"]["fingerprint"]
    assert _scores(MON)["model"].tolist() == ["jev-9.9.9"] * 2
    assert steps_layer2.week_record(MON)["alerts"] == []                    # every answer is the pinned model's


def test_changed_input_state_misses_the_cache(clean):
    _monday(clean)
    jev = FakeJev()
    steps_layer2.run_day(MON, call=jev)
    _monday(clean, [(TRADE, "z.com"), (PORT, "c.com")])                   # same title, another source
    m = steps_layer2.run_day(MON, call=jev)
    assert m["jev"]["cached"] == 1 and m["jev"]["new_calls"] == 1 and jev.calls == {TRADE: 2, PORT: 1}


def test_legacy_cache_lines_are_not_reused(clean, caplog, monkeypatch):
    _monday(clean)
    f, _ = steps_layer2.articles(MON)
    sts = layer2.states(f)
    answers = {"category": {"choice": "policy", "confidence": 1.0,
                            "probabilities": {"policy": 1.0, "disruption": 0.0, "none": 0.0}},
               "trade_effect": {"noul": 1.0},
               **{t: {"choice": "other", "confidence": 1.0, "probabilities": {"other": 1.0}}
                  for t in ("sector", "affected", "instrument", "stage", "evidence")}}
    # The layout before cache identities: same keys, no fingerprint recorded
    old = config.OUT2_DIR / "jev" / MON / f"{MON}.jsonl"
    old.parent.mkdir(parents=True)
    old.write_text("".join(json.dumps({"key": client.key(s), "answers": answers, "tokens": 1, "model": client.MODEL})
                           + "\n" for s in sts))
    # Lines in the current identity's folder that do not carry it: none recorded, or another model
    new = steps_layer2.week_dir(MON) / f"{MON}.jsonl"
    new.parent.mkdir(parents=True)
    new.write_text(json.dumps({"key": client.key(sts[0]), "answers": answers, "tokens": 1, "model": client.MODEL})
                   + "\n" + json.dumps({"key": client.key(sts[1]), "answers": answers, "tokens": 1, "model": "jev-0.1",
                                        "fingerprint": config.LAYER2_FINGERPRINT}) + "\n")
    before = old.read_text()
    with caplog.at_level("WARNING"):
        p = steps_layer2.plan(MON, MON)
        assert p["to_call"] == 2 and p["legacy_cache_files"] == 1
        jev = FakeJev()
        m = steps_layer2.run_day(MON, call=jev)
    assert m["jev"]["cached"] == 0 and m["jev"]["new_calls"] == 2 and jev.calls == {TRADE: 1, PORT: 1}
    assert _scores(MON)["score"].tolist() == pytest.approx([0.8, 0.8])     # FakeJev's answers, not the legacy 1.0
    assert old.read_text() == before                                       # left on disk untouched
    assert "old layout" in caplog.text and "not reused" in caplog.text
    monkeypatch.setattr(config, "THRESHOLD_VERSION", "test")               # a new run reuses the new answers
    assert steps_layer2.run_day(MON, call=jev)["jev"]["new_calls"] == 0


def test_client_identity_is_written_and_required(tmp_path):
    qs = {"q": None}
    ident = {"question_set": "s", "fingerprint": "f1", "model": "m1"}
    calls = []

    async def fake(st, q):
        calls.append(st["title"])
        return {"q": {"noul": 1.0}}, 5, "m1"

    cache = tmp_path / "c.jsonl"
    client.ask([{"title": "a"}], qs, cache, call=fake)                       # a lab line: no identity
    r = client.ask([{"title": "a"}], qs, cache, call=fake, identity=ident)
    assert r["new_calls"] == 1 and calls == ["a", "a"]
    assert _lines(cache)[-1] == {"key": client.key({"title": "a"}), "answers": {"q": {"noul": 1.0}}, "tokens": 5,
                                 "model": "m1", "question_set": "s", "fingerprint": "f1"}
    assert client.ask([{"title": "a"}], qs, cache, call=fake, identity=ident)["new_calls"] == 0
    assert client.ask([{"title": "a"}], qs, cache, call=fake, identity=ident | {"model": "m2"})["new_calls"] == 1
    assert client.ask([{"title": "a"}], qs, cache, call=fake)["new_calls"] == 0  # without one, as before


def test_strict_by_default_and_allow_unscored(clean):
    _day(clean, MON, [(TRADE, "a.com"), (BROKEN, "b.com")])
    steps.run_day(MON, allow_missing=True)
    jev = FakeJev()
    with pytest.raises(SystemExit, match="1 of 2 articles have no Jev score after 3 passes"):
        steps_layer2.run_day(MON, call=jev)
    assert jev.calls[BROKEN] == config.JEV_PASSES and jev.calls[TRADE] == 1
    assert steps_layer2.current(MON) is None and runs.history(steps_layer2.day_dir(MON)) == []
    m = steps_layer2.run_day(MON, allow_unscored=True, call=jev)
    assert m["allow_unscored"] and m["counts"] | {} == {"articles": 2, "scored": 1, "unscored": 1, "kept": 2,
                                                         "kept_unscored": 1}
    S = _scores(MON).set_index("GKGRECORDID")
    broken = S.loc[f"{MON}000000-1"]
    assert not broken["scored"] and broken["kept"] and np.isnan(broken["score"]) and pd.isna(broken["category"])
    assert "kept without a Jev score" in json.dumps(steps_layer2.week_record(MON)["alerts"])


def test_a_chunk_that_fails_whole_stops_the_day(clean, monkeypatch):
    _day(clean, MON, [(TRADE, "a.com"), (PORT, "b.com"), (GRAIN, "c.com")])
    steps.run_day(MON, allow_missing=True)
    monkeypatch.setattr(config, "JEV_CHUNK", 2)
    jev = FakeJev(fail_all=True)
    with pytest.raises(SystemExit, match="3 of 3 articles have no Jev score after 3 passes"):
        steps_layer2.run_day(MON, call=jev)
    assert sum(jev.calls.values()) == 2 * config.JEV_PASSES            # each pass stops after its first chunk
    assert jev.calls.get(GRAIN, 0) == 0
    assert not list(steps_layer2.week_dir(MON).glob("*.jsonl")) or all(
        not p.read_text().strip() for p in steps_layer2.week_dir(MON).glob("*.jsonl"))


def test_needs_layer1_and_its_files_unchanged(clean):
    with pytest.raises(SystemExit, match="layer 1 has not processed 20261019"):
        steps_layer2.run_day(MON, call=FakeJev())
    _day(clean, MON, [(TRADE, "a.com")])
    steps.run_day(MON, allow_missing=True)
    p = steps.current(MON)[0] / "articles.parquet"
    pd.read_parquet(p).iloc[:0].to_parquet(p, index=False)
    with pytest.raises(SystemExit, match="differs from its manifest"):
        steps_layer2.run_day(MON, call=FakeJev())


def test_week_record_and_alerts(clean, monkeypatch):
    _week(clean)
    steps_layer2.run(MON, TUE, call=FakeJev())
    w = json.loads(steps_layer2.weekly_path(MON).read_text())
    assert w["days_processed"] == [MON, TUE] and not w["complete"] and w["alerts"] == []
    assert w["articles"] == 5 and w["kept"] == 4 and w["kept_share"] == 0.8 and w["unscored"] == 0
    assert w["tokens"] == 500 and w["models"] == [client.MODEL]
    assert w["category_shares"] == {"policy": 0.8, "none": 0.2}
    assert w["days"][TUE]["new_calls"] == 2                            # FLAKY twice (Site B's copy was Monday's story)
    assert w["threshold_for_budget"] == np.inf                         # 4 of 5 tie at the top: no 12% cut exists
    for d in pd.date_range("20261021", "20261025").strftime("%Y%m%d"):
        _day(clean, d)
    steps.run("20261021", "20261025")
    steps_layer2.run("20261021", "20261025", call=FakeJev())
    w = steps_layer2.week_record(MON)
    assert w["complete"] and any("outside 10%-14%" in a for a in w["alerts"])   # 80% kept here
    _batch(clean, f"{MON}120000", [(GRAIN, "d.com"), ("Copper mine strike", "g.com")])   # a backfilled batch
    steps.run(MON, MON)                                                # layer 1 reruns Monday on it
    w = steps_layer2.week_record(MON)
    assert w["days"][MON]["stale"] and any("process them again" in a for a in w["alerts"])


def test_threshold_for_share():
    assert layer2.threshold_for_share([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], 0.2) == 0.9
    assert layer2.threshold_for_share([0.5, 0.5, 0.5, 0.1], 0.5) == np.inf  # a tie group above the budget
    assert layer2.threshold_for_share([], 0.12) == np.inf


def test_cli_plan_calls_nothing(clean, monkeypatch, capsys):
    _week(clean)
    monkeypatch.setattr(sys, "argv", ["processor", "layer2", f"{MON}000000", f"{TUE}120000", "--plan"])
    monkeypatch.setattr(client, "_typesafe_calls", lambda *a: pytest.fail("--plan must not call Jev"))
    cli.main()
    out = json.loads(capsys.readouterr().out)
    assert out["to_call"] == 5 and out["days"][MON] == {"articles": 4, "cached": 0, "to_call": 4}
    assert not steps_layer2.day_dir(MON).exists()


def test_the_processor_does_not_import_the_evaluations():
    code = ("import sys, trade_risk_processor.cli; "
            "assert not {m for m in sys.modules if m.startswith(('trade_risk_processor.layer1_eval.config', "
            "'trade_risk_processor.layer2_eval'))}")
    subprocess.run([sys.executable, "-c", code], check=True)
