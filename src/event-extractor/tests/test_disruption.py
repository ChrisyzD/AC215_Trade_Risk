# ruff: noqa: F811  the imported fixture runs_dirs is a test parameter by design
"""The disruption extractor (extract-disruption-v1), offline: its response schema and vocabularies, the shared
validation rules, d-prefixed deterministic ids, and a whole disruption-scope run with a fake model next to a policy run
over the same input (separate folders, ids and requests). No model SDK and no network."""

import json

import pandas as pd
import pyarrow.parquet as pq
import pytest
from test_event_extraction import FakeClient, article, go, ids, runs_dirs  # noqa: F401  fixtures used by name

from trade_risk_event_extractor import disruption, extraction, extractrun, runs, schema, unified


def dev(**kw) -> dict:
    return {"description": "Dockworkers at the port of Rotterdam struck for 48 hours, halting container loading.",
            "salience_score": 3, "is_primary": True, "evidence_confidence": "high", "modality": "actual",
            "disruption_type": "strike", "disruption_status": "ongoing", "place": "Port of Rotterdam",
            "countries": ["NL"], "chokepoint": "none", "event_date": None, "event_date_text": None,
            "effective_date": None, "effective_date_text": None, "supporting_chunks": ["C0"]} | kw


def answer(*events, reason=None) -> str:
    return json.dumps({"events": list(events), "no_event_reason": reason})


def check(text: str):
    x, errs = disruption.parse(text)
    assert x is not None, errs
    return disruption.validate(x, article())


def test_prompt_scopes_out_policy_and_prices():
    s = disruption.SYSTEM
    assert "They are policy events, extracted separately" in s and "Price, market or freight-rate moves" in s
    assert disruption.PROMPT_VERSION == "extract-disruption-v1" and disruption.EVENT_TYPE == "disruption"
    assert set(disruption.LLMExtraction.model_json_schema()["$defs"]["LLMDisruptionMention"]["required"]) >= {
        "disruption_type", "disruption_status", "chokepoint", "modality", "supporting_chunks"}


@pytest.mark.parametrize("bad", [{"disruption_type": "tariff"}, {"disruption_status": "over"},
                                 {"chokepoint": "gibraltar"}, {"countries": ["Netherlands"]},
                                 {"countries": ["NL", "BE", "DE", "FR", "GB"]}, {"event_date": "2026-02-30"},
                                 {"modality": "rumoured"}])
def test_schema_rejects_values_outside_the_vocabularies(bad):
    x, errs = disruption.parse(answer(dev(**bad)))
    assert x is None and errs


def test_shared_validation_rules_apply():
    assert check(answer(dev())) == ([], [])
    errs, _ = check(answer(dev(supporting_chunks=["C99"])))
    assert errs == ["event 0: unknown chunk labels ['C99']"]
    errs, _ = check(answer(dev(is_primary=False)))
    assert "no primary event" in errs
    errs, _ = check(answer(dev(event_date="2026-10-16")))
    assert errs == ["event 0: event_date without event_date_text"]
    assert check(answer(reason="Only tariff news.")) == ([], [])


def test_status_and_modality_disagreements_are_warnings():
    _, w = check(answer(dev(modality="speculative", disruption_status="ongoing")))
    assert w == ["event 0: speculative but status ongoing"]
    _, w = check(answer(dev(disruption_status="threatened")))
    assert w == ["event 0: actual but status threatened"]


def test_ids_are_d_prefixed_deterministic_and_hash_every_field():
    a = article()
    x, _ = disruption.parse(answer(dev(supporting_chunks=["C1"], is_primary=False, salience_score=1),
                                   dev(description="A storm closed the port of Antwerp for two days.",
                                       disruption_type="natural_disaster", place="Port of Antwerp", countries=["BE"])))
    rows = disruption.mentions(x, a, [])
    assert [r["event_mention_id"] for r in rows] == ["a1:d00", "a1:d01"] and rows[0]["place"] == "Port of Antwerp"
    assert rows == disruption.mentions(x, a, [])
    for r in rows:
        assert unified.content_sha(r, "disruption") == r["content_sha256"]
        assert unified.content_sha(r | {"countries": ["XX"]}, "disruption") != r["content_sha256"]


def test_disruption_run_beside_a_policy_run(runs_dirs, tmp_path):
    ds, tx, A = runs_dirs
    sel = ids(A, "g0001", "g0002")
    title = {g: A.loc[g, "title"] for g in ("g0001", "g0002")}
    pol = json.dumps({"events": [{"description": "Officials announced the first measure on October 10, 2026.",
                                  "salience_score": 3, "is_primary": True, "evidence_confidence": "high",
                                  "modality": "actual", "event_date": None, "event_date_text": None,
                                  "effective_date": None, "effective_date_text": None,
                                  "supporting_chunks": ["C0"]}], "no_event_reason": None})
    p = go(runs_dirs, tmp_path, FakeClient({title["g0001"]: [pol], title["g0002"]: [pol]}), mode="ids", ids=sel,
           allow_live=True)
    client = FakeClient({title["g0001"]: [answer(dev())], title["g0002"]: [answer(reason="No disruption.")]})
    m = extractrun.run(mode="ids", ids=sel, allow_live=True, dataset_dir=ds, text_dir=tx, out_dir=tmp_path / "dis",
                       cache_dir=tmp_path / "cache", client_factory=lambda: client, sleep=lambda s: None,
                       scope="disruption")
    assert len(client.calls) == 2                       # nothing answered from the policy run's cache
    d, cur = runs.current(tmp_path / "dis")
    assert cur["settings"]["scope"] == "disruption" and cur["settings"]["prompt_version"] == "extract-disruption-v1"
    assert cur["settings"]["prompt_sha256"] == disruption.prompt_sha() and "scope" not in p["settings"]
    assert cur["dataset"].endswith("_llm_extraction_disruption") and cur["stats"]["disruption_type"] == {"strike": 1}
    assert pq.read_schema(d / "event_mentions.parquet").equals(schema.DISRUPTION_MENTIONS)
    M = pd.read_parquet(d / "event_mentions.parquet")
    assert list(M["event_mention_id"]) == [f"{A.loc['g0001', 'article_id']}:d00"]
    R = pd.read_parquet(d / "article_results.parquet").set_index("article_id")["status"]
    assert R.to_dict() == {A.loc["g0001", "article_id"]: "ok", A.loc["g0002", "article_id"]: "no_events"}
    # the same input, cached: the run is kept; the policy cache entries were never reused for the disruption scope
    again = extractrun.run(mode="ids", ids=sel, dataset_dir=ds, text_dir=tx, out_dir=tmp_path / "dis",
                           cache_dir=tmp_path / "cache", scope="disruption")
    assert again["kept"] and again["run_id"] == m["run_id"]
    pd_ = runs.current(tmp_path / "llm")[0]
    U = unified.unify([pd_, d])
    assert list(U["event_type"].value_counts().sort_index().items()) == [("disruption", 1), ("policy", 2)]


def test_unknown_scope_is_refused():
    with pytest.raises(SystemExit, match="unknown scope"):
        extractrun.request(article(), scope="weather")
    assert extraction.EVENT_TYPE == "policy"
