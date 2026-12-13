# ruff: noqa: F811  the imported fixtures are test parameters by design
"""A staged extraction campaign, offline: one spend ledger with a cumulative cap over several runs, failed attempts
charged by the billing rule, a run interrupted mid-way resumed from the cache without asking again, and the tier
selection of l3input's runs. Fake model, no network."""

import json

import pandas as pd
import pytest
from test_event_extraction import Err, FakeClient, answer, go, ids, runs_dirs  # noqa: F401  fixtures used by name
from test_inputs import L3, data  # noqa: F401

from trade_risk_event_extractor import config, extractrun, inputs, l3input, llm, runs

GS = ("g0001", "g0002", "g0005", "g0006")


def _worst_and_call(runs_dirs):
    ds, tx, A = runs_dirs
    p = llm.price(config.LLM["model"], runs.now()[:10], extractrun.prices())
    arts = extractrun.articles(extractrun.load(ds, tx), ids(A, *GS))
    worst = max(extractrun.Budget(1, p).worst(extractrun.request(a)) for a in arts)
    return worst, (1000 * p["input"] + 500 * p["output"]) / 1e6        # FakeClient's usage at that price


def test_ledger_cap_spans_runs_and_a_rerun_sends_only_what_is_missing(runs_dirs, tmp_path):
    _, _, A = runs_dirs
    worst, per_call = _worst_and_call(runs_dirs)
    led = tmp_path / "campaign" / "spend_ledger.jsonl"
    client = FakeClient({A.loc[g, "title"]: [answer(reason="none")] for g in GS})
    sel = ids(A, *GS)
    m1 = go(runs_dirs, tmp_path, client, mode="ids", ids=sel, allow_live=True, allow_cost=True, max_cost_usd=5.0,
            ledger=led, ledger_cap_usd=worst + 1.5 * per_call)
    R = pd.read_parquet(runs.current(tmp_path / "llm")[0] / "article_results.parquet")
    assert R["status"].tolist() == ["no_events", "no_events", "budget_stopped", "budget_stopped"]
    assert R["error"].iloc[2].startswith("402 not sent: ledger") and len(client.calls) == 2
    b = m1["budget"]["ledger"]
    assert b["this_run_attempts"] == 2 and b["this_run_usd"] == pytest.approx(2 * per_call)
    assert b["total_usd"] == pytest.approx(2 * per_call)
    # the cap raised: only the two stopped articles are asked; the other two come from the cache
    m2 = go(runs_dirs, tmp_path, client, mode="ids", ids=sel, allow_live=True, allow_cost=True, max_cost_usd=5.0,
            ledger=led, ledger_cap_usd=1.0)
    assert len(client.calls) == 4 and m2["run_id"] != m1["run_id"]
    assert m2["stats"]["status"] == {"no_events": 4} and m2["stats"]["cached_requests"] == 2
    assert m2["budget"]["ledger"]["total_usd"] == pytest.approx(4 * per_call)
    assert len(runs.history(tmp_path / "llm")) == 2                       # the first run kept in the history


def test_failed_attempts_are_charged_by_the_billing_rule(runs_dirs, tmp_path, monkeypatch):
    _, _, A = runs_dirs
    worst, per_call = _worst_and_call(runs_dirs)
    led = tmp_path / "spend.jsonl"
    client = FakeClient({A.loc["g0001", "title"]: [Err(429), Err(500), answer(reason="none")]})
    go(runs_dirs, tmp_path, client, mode="ids", ids=ids(A, "g0001"), allow_live=True, ledger=led,
       ledger_cap_usd=1.0)
    rows = [r for r in llm.Spend(led).rows() if r["outcome"] != "reserved"]
    assert [(r["outcome"], r.get("code"), r["basis"]) for r in rows] == [
        ("error", 429, "not_billed"), ("error", 500, "unknown_outcome_worst_case"), ("answered", None, "usage")]
    assert rows[0]["charged_usd"] == 0 and rows[1]["charged_usd"] == pytest.approx(worst, rel=0.05)
    assert rows[2]["charged_usd"] == pytest.approx(per_call)
    assert llm.Spend(led).total() == pytest.approx(rows[1]["charged_usd"] + per_call)   # reservations settled


class Interrupting(FakeClient):
    def __init__(self, by_title, after):
        super().__init__(by_title)
        self.after = after

    def generate(self, *a):
        if len(self.calls) == self.after:
            raise KeyboardInterrupt
        return super().generate(*a)


def test_an_interrupted_run_resumes_from_the_cache(runs_dirs, tmp_path):
    _, _, A = runs_dirs
    led = tmp_path / "spend.jsonl"
    by = {A.loc[g, "title"]: [answer(reason="none")] for g in GS}
    sel = ids(A, *GS)
    with pytest.raises(KeyboardInterrupt):
        go(runs_dirs, tmp_path, Interrupting(by, after=2), mode="ids", ids=sel, allow_live=True, ledger=led,
           ledger_cap_usd=1.0)
    assert runs.current(tmp_path / "llm") is None
    assert sum(r["outcome"] == "answered" for r in llm.Spend(led).rows()) == 2
    again = FakeClient(by)
    m = go(runs_dirs, tmp_path, again, mode="ids", ids=sel, allow_live=True, ledger=led, ledger_cap_usd=1.0)
    assert len(again.calls) == 2 and m["stats"]["cached_requests"] == 2 and m["stats"]["status"] == {"no_events": 4}
    assert sum(r["outcome"] == "answered" for r in llm.Spend(led).rows()) == 4


def test_ledger_and_cap_go_together_and_policy_manifests_have_no_ledger(runs_dirs, tmp_path):
    _, _, A = runs_dirs
    with pytest.raises(SystemExit, match="go together"):
        go(runs_dirs, tmp_path, None, mode="ids", ids=ids(A, "g0001"), ledger=tmp_path / "x.jsonl")
    m = go(runs_dirs, tmp_path, FakeClient({A.loc["g0001", "title"]: [answer(reason="none")]}), mode="ids",
           ids=ids(A, "g0001"), allow_live=True)
    assert set(m["budget"]) == {"limit_usd", "rule", "spent_usd", "requests_stopped"}


def test_tier_selection_takes_every_eligible_article_of_the_tiers(data, tmp_path):
    inputs.main(L3.MON, version="event-input-v1")
    l3input.make(L3.MON, policy_dir=inputs.default_dir("event-input-v1"), root=tmp_path / "l3_event",
                 gold_dir=tmp_path / "no_gold", input_version="event-input-v1")
    out = l3input.dirs(L3.MON, tmp_path / "l3_event", "event-input-v1")
    d = extractrun.load(out["dataset"], out["text"])
    X = pd.read_parquet(d["dataset"][0] / "l3_context.parquet").set_index("article_id")["tier"]
    chosen, why = extractrun.select(d, "tiers", None, ("D_core", "E_adjacent"))
    assert sorted(chosen) == sorted(X.index[X.isin(["D_core", "E_adjacent"])]) and set(why.values()) == {
        "D_core", "E_adjacent"}
    assert extractrun.select(d, "tiers", None, ("C_rescue_audit",)) == ([], {})      # a known tier with no article: empty (H2)
    with pytest.raises(SystemExit, match="unknown tiers"):
        extractrun.select(d, "tiers", None, ("Z_typo",))
    assert json.dumps(why)                                                 # the manifest records it as is


# ---------------------------------------------------------------- parallel workers, one cap

PRICE = {"input": 1.0, "output": 1.0}          # USD per 1M tokens: a fake answer costs 0.001, its worst case 0.004


class Slow:
    def generate(self, system, prompt, schema, settings):
        import time
        time.sleep(0.02)
        return {"text": "{}", "usage": {"prompt_tokens": 500, "output_tokens": 500, "thinking_tokens": 0}}


def _worker(args):
    path, cap, n = args
    g = llm.Guarded(Slow(), llm.Spend(path), cap, PRICE, lambda *a: 0.004, "w")
    sent = 0
    for _ in range(n):
        try:
            g.generate("s", "p", None, {})
            sent += 1
        except llm.BudgetStop:
            pass
    return sent


def test_parallel_workers_never_pass_the_cap_together(tmp_path):
    from concurrent.futures import ProcessPoolExecutor

    led = tmp_path / "spend.jsonl"
    cap = 0.05                                  # 50 answers if charged exactly; worst-case reservations stop sooner
    with ProcessPoolExecutor(8) as ex:
        sent = sum(ex.map(_worker, [(str(led), cap, 20)] * 8))
    rows = llm.Spend(led).rows()
    assert llm.Spend(led).total() <= cap + 1e-9
    assert sum(r["outcome"] == "reserved" for r in rows) == sum(r["outcome"] == "answered" for r in rows) == sent
    assert sent >= 40 and llm.Spend(led).total() == pytest.approx(sent * 0.001)


class AtEndpoint(FakeClient):
    endpoint = "https://aiplatform.us.rep.googleapis.com/"

    def generate(self, *a):
        return super().generate(*a) | {"endpoint": self.endpoint}


def test_endpoint_is_recorded_per_response_and_cached_answers_keep_theirs(runs_dirs, tmp_path):
    _, _, A = runs_dirs
    led = tmp_path / "spend.jsonl"
    by = {A.loc[g, "title"]: [answer(reason="none")] for g in GS}
    go(runs_dirs, tmp_path, FakeClient(by), mode="ids", ids=ids(A, "g0001"), allow_live=True, scope="disruption")
    m = extractrun.run(mode="ids", ids=ids(A, "g0001", "g0002"), allow_live=True, scope="disruption",
                       dataset_dir=runs_dirs[0], text_dir=runs_dirs[1], out_dir=tmp_path / "d2",
                       cache_dir=tmp_path / "cache", client_factory=lambda: AtEndpoint(by), sleep=lambda s: None,
                       ledger=led, ledger_cap_usd=1.0, endpoint="us")
    us = AtEndpoint.endpoint
    assert m["response_endpoints"]["counts"] == {"global (not recorded)": 1, us: 1}
    assert m["response_endpoints"]["articles"] == {ids(A, "g0002")[0]: us}
    assert m["settings"]["endpoint"] == config.VERTEX_ENDPOINTS["us"]
    assert m["pricing"]["price_per_1m_by_endpoint"]["us"]["input"] == 1.65 and {r["endpoint"] for r in llm.Spend(led).rows()} == {us}
    with pytest.raises(SystemExit, match="unknown endpoint"):
        extractrun.run(mode="ids", ids=ids(A, "g0001"), scope="disruption", dataset_dir=runs_dirs[0],
                       text_dir=runs_dirs[1], out_dir=tmp_path / "d3", cache_dir=tmp_path / "cache", endpoint="eu")


# ---------------------------------------------------------------- fallback model for what Gemini could not answer


def test_a_fallback_model_answers_only_what_gemini_did_not_and_keeps_its_own_keys(runs_dirs, tmp_path):
    _, _, A = runs_dirs
    by = {A.loc[g, "title"]: [answer(reason="none")] for g in GS}
    two, four = ids(A, "g0001", "g0002"), ids(A, *GS)
    gem = go(runs_dirs, tmp_path, FakeClient(by), mode="ids", ids=two, allow_live=True, scope="disruption")
    assert "fallback_models" not in gem["settings"] and "response_models" not in gem   # Gemini runs as before
    fb = FakeClient(by)
    led = tmp_path / "spend.jsonl"
    m = go(runs_dirs, tmp_path, fb, mode="ids", ids=four, allow_live=True, scope="disruption", model="deepseek",
           ledger=led, ledger_cap_usd=1.0)
    assert len(fb.calls) == 2                                         # only the two Gemini never answered
    R = pd.read_parquet(runs.current(tmp_path / "llm")[0] / "article_results.parquet").set_index("article_id")
    fb_model = config.FALLBACK_MODELS["deepseek"]["model"]
    assert R.loc[two, "model"].eq(config.LLM["model"]).all() and R.loc[four[2:], "model"].eq(fb_model).all()
    assert m["response_models"][fb_model]["articles"] == 2 and m["response_models"][config.LLM["model"]]["articles"] == 2
    assert m["settings"]["fallback_models"]["send"] == "deepseek"
    a = extractrun.articles(extractrun.load(*runs_dirs[:2]), four[2:3])[0]
    k_gem, k_fb = (llm.request_key(extractrun.request(a, scope="disruption", model=x)) for x in (None, "deepseek"))
    assert k_gem != k_fb and R.loc[four[2], "request_keys"][0] == k_fb
    assert llm.Cache(tmp_path / "cache").get(k_gem) is None           # never filed under Gemini's key
    # cache only: refused without the fallback accepted, complete with it, no request
    with pytest.raises(SystemExit, match="no cached response"):
        go(runs_dirs, tmp_path / "x", None, mode="ids", ids=four, scope="disruption")
    m2 = extractrun.run(mode="ids", ids=four, scope="disruption", accept=("deepseek",), dataset_dir=runs_dirs[0],
                        text_dir=runs_dirs[1], out_dir=tmp_path / "formal", cache_dir=tmp_path / "cache")
    assert m2["stats"]["status"] == {"no_events": 4} and m2["response_models"][fb_model]["articles"] == 2
    m3 = extractrun.run(mode="ids", ids=four, scope="disruption", accept=("deepseek",), allow_uncached=True,
                        dataset_dir=runs_dirs[0], text_dir=runs_dirs[1], out_dir=tmp_path / "gaps",
                        cache_dir=tmp_path / "empty")                 # nothing answered: kept as api_error, not sent
    assert m3["stats"]["status"] == {"api_error": 4} and not m3["live"]
    with pytest.raises(SystemExit, match="policy extraction is frozen"):
        go(runs_dirs, tmp_path, fb, mode="ids", ids=two, scope="policy", model="deepseek")


def test_a_unified_run_of_mixed_models_records_the_limitation(runs_dirs, tmp_path):
    from test_disruption import answer as d_answer, dev

    from trade_risk_event_extractor import unified

    _, _, A = runs_dirs
    by = {A.loc[g, "title"]: [d_answer(dev())] for g in GS}
    go(runs_dirs, tmp_path, FakeClient(by), mode="ids", ids=ids(A, "g0001"), allow_live=True, scope="disruption")
    m = go(runs_dirs, tmp_path, FakeClient(by), mode="ids", ids=ids(A, "g0001", "g0002"), allow_live=True,
           scope="disruption", model="deepseek")
    M = pd.read_parquet(runs.run_dir(tmp_path / "llm", m["run_id"]) / "event_mentions.parquet")
    ds = config.FALLBACK_MODELS["deepseek"]["model"]
    assert sorted(M["model"]) == sorted([config.LLM["model"], ds])
    u = unified.publish([runs.run_dir(tmp_path / "llm", m["run_id"])], tmp_path / "u")
    assert u["counts"]["by_type_and_model"] == {f"disruption / {config.LLM['model']}": 1, f"disruption / {ds}": 1}
    assert u["limitations"]["mixed_model_extraction"]["event_types"] == ["disruption"]
    U = pd.read_parquet(runs.current(tmp_path / "u")[0] / "event_mentions.parquet")
    assert set(U["model"]) == {config.LLM["model"], ds}
