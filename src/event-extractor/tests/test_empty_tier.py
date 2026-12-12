# ruff: noqa: F811  the imported fixtures are test parameters by design
"""H2: a day, or a scope of a day, with no eligible article is a valid empty result, not a failure. The live pipeline
meets it at the start of every UTC day and in quiet hours; before this, `event-extractor day` stopped with
"selection empty or not eligible" or "tiers not in this dataset run" and no event_mentions run was written."""

from pathlib import Path

import layer3_fixture as L3
import pandas as pd
import pytest
from test_event_extraction import FakeClient, answer as p_answer, ev
from test_inputs import data  # noqa: F401  fixture used by name

from trade_risk_event_extractor import extractrun, pipeline, runs

TRADE, TALKS, PORT, STORM, OIL, GRAIN, GARBLED, ERROR = L3.ROWS


def _write(data, *titles):
    """Replace the fixture's day by one holding only these rows."""
    import shutil
    for sub in ("processed", "events"):
        shutil.rmtree(data / sub, ignore_errors=True)
    L3.write(data, rows={t: L3.ROWS[t] for t in titles})


def _day(data, client, live=True, **kw):
    return pipeline.day(L3.MON, live=live, events_dir=data / "events", gold_dir=data / "no_gold",
                        cache_dir=data / "cache", client_factory=lambda: client, sleep=lambda s: None, **kw)


def _mentions(data):
    d, m = runs.current(data / "events/l3_event" / L3.MON / "event_mentions")
    return pd.read_parquet(d / "event_mentions.parquet"), m


def test_a_scope_with_no_article_in_its_tiers_is_an_empty_result(data):
    _write(data, TRADE, TALKS)                       # policy only: the disruption tiers D_core and E_adjacent are absent
    fake = FakeClient({TRADE: [p_answer(ev())], TALKS: [p_answer(reason="no policy event")]})
    out = _day(data, fake)
    U, m = _mentions(data)
    assert len(fake.calls) == 2 and out["counts"]["by_type"] == {"policy": 1}
    assert U["event_type"].tolist() == ["policy"] and m["counts"]["mentions"] == 1
    assert set(out["extraction_runs"]) == {"policy", "disruption"}         # the empty scope still has its run
    R = pd.read_parquet(runs.current(data / "events/l3_event" / L3.MON / "llm_extraction_disruption")[0]
                        / "article_results.parquet")
    assert len(R) == 0


def test_a_tier_missing_inside_a_scope_is_not_an_error(data):
    _write(data, TRADE, PORT)                        # A_core and D_core, but no B_adjacent and no E_adjacent
    from test_disruption import answer as d_answer, dev
    fake = FakeClient({TRADE: [p_answer(ev())], PORT: [d_answer(dev())]})
    out = _day(data, fake)
    assert len(fake.calls) == 2 and out["counts"]["by_type"] == {"policy": 1, "disruption": 1}


def test_a_day_with_nothing_to_extract_gives_an_empty_event_mentions_run(data):
    _write(data, OIL)                                # label none: nothing enters either scope
    fake = FakeClient({})
    out = _day(data, fake)
    U, m = _mentions(data)
    assert fake.calls == [] and len(U) == 0 and out["counts"]["mentions"] == 0 and m["counts"]["mentions"] == 0
    again = _day(data, FakeClient({}), live=False)           # and the same again keeps every run
    assert again["event_mentions_run"] == out["event_mentions_run"]


def test_an_explicit_empty_selection_is_still_refused(data):
    """Only the tier route (the pipeline's) may be empty. An explicit id list that selects nothing is a mistake."""
    inp = L3.write  # noqa: F841
    from trade_risk_event_extractor import l3input
    pipeline.inputs.main(L3.MON, out_dir=data / "events/event_input", version=pipeline.VERSION)
    l3input.make(L3.MON, policy_dir=data / "events/event_input", root=data / "events/l3_event",
                 gold_dir=data / "no_gold", input_version=pipeline.VERSION)
    d = l3input.dirs(L3.MON, data / "events/l3_event", pipeline.VERSION)
    with pytest.raises(SystemExit, match="selection empty or not eligible"):
        extractrun.run("ids", ids=[], dataset_dir=d["dataset"], text_dir=d["text"], out_dir=d["llm"],
                       cache_dir=data / "cache", allow_uncached=True)


def test_a_cache_only_day_records_uncached_articles_as_partial_instead_of_refusing(data):
    """`day --allow-uncached` (the pipeline's cache-only mode): an article with no cached answer is api_error, nothing
    is sent, and the day still produces a run that the loader treats as partial. Without the flag the day is refused."""
    fake = FakeClient({})
    with pytest.raises(SystemExit, match="no cached response"):
        _day(data, fake, live=False)
    out = _day(data, fake, live=False, allow_uncached=True)
    assert fake.calls == [] and out["counts"]["mentions"] == 0
    for run in out["extraction_runs"].values():
        R = pd.read_parquet(Path(run) / "article_results.parquet")
        assert set(R["status"]) == {"api_error"}


def test_accepted_fallback_models_apply_to_disruption_only_and_never_reach_policy(data):
    """`day --accept-models deepseek`: the policy extractor is frozen to Gemini, so the pipeline must not hand it the
    fallback list (it would refuse). The disruption scope accepts it (a cached answer by that model counts)."""
    fake = FakeClient({})
    out = _day(data, fake, live=False, allow_uncached=True, accept=("deepseek",))
    assert set(out["extraction_runs"]) == {"policy", "disruption"} and fake.calls == []
