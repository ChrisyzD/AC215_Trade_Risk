"""Reference annotation (event_reference, Gemini 4 Argon), offline: a synthetic protocol run and guideline in a
temporary data folder, a fake model client. Partition guard and freeze gate, blind requests, R1 evidence validation,
zero-event and secondary mentions, re-asks and truncation, budget (pre-checks, retries, unknown outcomes, persistence,
lock, scopes, R1+R2 cumulative), resume from the cache, immutable publication, R2 candidates, coverage (N(N-1)),
missing and truncated judgements, closure verification, constrained clustering, review packets and corrections, the
Gemini client's request/response mapping (stubbed SDK). No network; the real data/ folder is never touched."""

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pandas as pd
import pyarrow.parquet as pq
import pytest

from trade_risk_processor import runs
from trade_risk_processor.event_data import llm, schema
from trade_risk_processor.event_protocol import contracts
from trade_risk_processor.event_reference import budget as bd
from trade_risk_processor.event_reference import client as cl
from trade_risk_processor.event_reference import config as cfg
from trade_risk_processor.event_reference import inputs, prompts, r2, review, run, validate

NOSLEEP = lambda s: None  # noqa: E731

STEEL = ("Alphaland's trade ministry announced on 10 October 2026 a 25 percent tariff on steel imports from Betaland, "
         "effective next month, citing a surge of cheap shipments.")
FILLER = " ".join(f"filler{i}" for i in range(60))
WINE = "Betaland responded by imposing a 15 percent duty on Alphaland wine, its commerce minister said on Monday."
WTO = "Betaland also filed a complaint against the steel tariff at the World Trade Organization."
FOOT = "The local football club won the cup final on Sunday after a dramatic penalty shootout in the capital."
ARTS = {   # key: (partition, title, paragraphs, dup component)
    "d1": ("development", "Alphaland slaps 25% tariff on Betaland steel", [STEEL, FILLER], "dup:d1"),
    "d2": ("development", "Steel duties: Alphaland targets Betaland imports", [FILLER, STEEL], "dup:d2"),
    "d3": ("development", "Alphaland slaps 25% tariff on Betaland steel - copy", [STEEL, FILLER], "dup:d1"),
    "d4": ("development", "Betaland hits back over steel tariff", [WINE, FILLER, WTO], "dup:d4"),
    "d5": ("development", "Cup final drama", [FOOT, FILLER], "dup:d5"),
    "L1": ("locked_evaluation", "Locked article about steel", [STEEL, FILLER], "dup:L1"),
}
IDS = {k: hashlib.sha1(k.encode()).hexdigest()[:16] for k in ARTS}
DEV = [IDS[k] for k in ("d1", "d2", "d3", "d4", "d5")]
# The fake annotator's answers: article key -> events (description, quote, event key, thread)
EVENTS = {
    "d1": [("Alphaland imposed a 25 percent tariff on steel imports from Betaland.", STEEL[:90], "steel", "steel")],
    "d2": [("Alphaland announced a 25 percent steel tariff on Betaland imports.", STEEL[40:120], "steel", "steel")],
    "d3": [("Alphaland set a 25 percent tariff on Betaland steel imports effective next month.", STEEL[:90], "steel",
            "steel")],
    "d4": [("Betaland imposed a 15 percent duty on Alphaland wine in retaliation.", WINE[:70], "wine", "steel"),
           ("Betaland filed a WTO complaint against Alphaland's steel tariff.", WTO[:60], "wto", "steel")],
    "d5": [],
}
KEY_OF = {d: (k, t) for evs in EVENTS.values() for d, _, k, t in evs}
GUIDE = "# Test guideline\nSAME_EVENT means the same decision. RELATED_EVENT means the same thread.\n"
STUDENT = "Gemini student extraction says: Alphaland raised steel tariffs"      # never in a packet or request


def chunks_of(aid: str, paras: list[str]) -> tuple[str, list[dict]]:
    text, out, pos = "\n".join(paras), [], 0
    for i, p in enumerate(paras):
        s = text.index(p, pos)
        e = s + len(p) + (1 if i < len(paras) - 1 else 0)
        out.append({"chunk_id": f"{aid}:{i:03d}", "chunk_index": i, "char_start": s, "char_end": e,
                    "text": text[s:e]})
        pos = e
    out[-1]["char_end"] = len(text)
    out[-1]["text"] = text[out[-1]["char_start"]:]
    return text, out


@pytest.fixture
def world(tmp_path, monkeypatch):
    rows, ea = [], []
    for k, (part, title, paras, comp) in ARTS.items():
        aid = IDS[k]
        text, ch = chunks_of(aid, paras)
        rows.append({"article_id": aid, "title": title, "source_name": f"{k}.example", "crawl_time":
                     pd.Timestamp("2026-10-12T08:00:00Z"), "publication_date": "2026-10-12",
                     "publication_date_status": "same_day", "text": text,
                     "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "chunks": ch})
        ea.append({"article_id": aid, "partition": part, "dup_component_id": comp})
    d = tmp_path / "events/eval_protocol"
    rid = runs.new_run_id()
    t = runs.begin(d, rid)
    pq.write_table(schema.table(pd.DataFrame(rows), contracts.REFERENCE_INPUT), t / "reference_input.parquet")
    pd.DataFrame(ea).to_parquet(t / "eval_articles.parquet", index=False)
    outs = {n: {"rows": 6, "sha256": runs.sha256(t / n)} for n in ("reference_input.parquet", "eval_articles.parquet")}
    final = runs.publish(d, t, {"run_id": rid, "outputs": outs})
    protocol = {"dir": "events/eval_protocol", "run_id": rid, "manifest_sha256": runs.sha256(final / "manifest.json")}
    g = tmp_path / "guide.md"
    g.write_text(GUIDE)
    monkeypatch.setattr(cfg, "guideline_path", lambda: g)
    monkeypatch.setitem(cfg.GUIDELINE, "sha256", hashlib.sha256(GUIDE.encode()).hexdigest())
    monkeypatch.setattr(cfg, "PROTOCOL", protocol)
    return tmp_path


def reply(ans: dict, finish: str = "STOP", out: int = 400, think: int = 1200, prompt: int = 3000) -> dict:
    return {"text": json.dumps(ans), "finish_reason": finish, "model_version": "gemini-4-argon-001",
            "response_id": "r", "usage": {"prompt_tokens": prompt, "cached_tokens": 0, "output_tokens": out,
                                          "thinking_tokens": think, "total_tokens": prompt + out + think}}


class Fake:
    """Answers R1 from EVENTS by title, R2 from KEY_OF by description (normalised Gemini responses).
    bad_quotes: first answer carries a paraphrased quote; always_bad: every answer does; truncate: R1 article keys
    answered MAX_TOKENS; truncate_r2_over: R2 batches larger than this are cut off; invalid_r2: R2 anchors whose
    answers always miss a label; errors: exceptions raised first."""

    def __init__(self, bad_quotes=(), always_bad=(), truncate=(), truncate_r2_over=None, invalid_r2=(), errors=()):
        self.calls, self.bad, self.always_bad = [], set(bad_quotes), set(always_bad)
        self.truncate, self.trunc2, self.invalid_r2, self.errors = set(truncate), truncate_r2_over, set(invalid_r2), \
            list(errors)

    def create(self, body):
        self.calls.append(body)
        if self.errors:
            raise self.errors.pop(0)
        content = body["contents"]
        if body["config"]["response_json_schema"] is prompts.R1_SCHEMA:
            title = re.search(r"title: (.*)", content).group(1)
            key = next(k for k, v in ARTS.items() if v[1] == title)
            if key in self.truncate:
                return reply({}, finish="MAX_TOKENS") | {"text": '{"events": [{"descr'}
            reask = "PREVIOUS ANSWER WAS INVALID" in content
            evs = []
            for desc, quote, _, _ in EVENTS[key]:
                labels = re.findall(r"\[(C\d+)\] ([^\[]*)", content)
                lab = next(lb for lb, txt in labels if quote[:30] in txt)
                q = quote if (key not in self.bad or reask) and key not in self.always_bad else "paraphrased " + quote
                evs.append({"description": desc, "is_primary": not evs, "modality": "actual",
                            "development_type": "policy_action", "actor_type": "government", "event_date": None,
                            "event_date_text": None, "date_status": "not_stated", "supporting_chunks": [lab],
                            "evidence_quote": q, "model_uncertain": False, "model_note": None})
            return reply({"events": evs, "no_event_reason": None if evs else "sports news"})
        anchor = re.search(r"ANCHOR\n  description: (.*)", content).group(1)
        cands = re.findall(r"(C\d+)(?: \[same article as the anchor\])?\n  description: (.*)", content)
        if self.trunc2 is not None and len(cands) > self.trunc2:
            return reply({}, finish="MAX_TOKENS") | {"text": '{"decisions": [{"cand'}
        ka, ta = KEY_OF[anchor]
        dec = []
        for lab, desc in cands:
            kc, tc = KEY_OF[desc]
            rel = "SAME_EVENT" if kc == ka else "RELATED_EVENT" if tc == ta else "UNRELATED"
            dec.append({"candidate": lab, "relation": rel, "reason": "test"})
        if KEY_OF[anchor][0] in self.invalid_r2:
            dec = dec[:-1]                                       # a label is always missing
        return reply({"decisions": dec})


def r1(world, fake, ids=None, limit=25.0, **kw):
    return run.run_r1(world, ids or DEV, allow_live=True, client_factory=lambda: fake,
                      budget_cfg={"limit_usd": limit}, sleep=NOSLEEP, **kw)


def r2run(world, r1_run, fake, **kw):
    return run.run_r2(world, r1_run, allow_live=True, client_factory=lambda: fake, sleep=NOSLEEP, **kw)


def d_of(world, stage, run_id):
    return world / "events/reference_annotation/development" / stage / "runs" / run_id


# ---------------------------------------------------------------- guard, freeze gate, blindness


def test_partition_guard_and_freeze_gate(world, monkeypatch):
    data = inputs.load(world)
    with pytest.raises(SystemExit, match="outside development"):
        inputs.select(data, DEV + [IDS["L1"]])
    with pytest.raises(SystemExit, match="not in the blind"):
        inputs.select(data, ["ffffffffffffffff"])
    with pytest.raises(SystemExit, match="closed"):
        inputs.select(data, [IDS["L1"]], partition="locked_evaluation")
    with pytest.raises(SystemExit, match="closed"):
        run.stage_dir(world, "locked_evaluation", "r1")
    fake = Fake()
    with pytest.raises(SystemExit, match="closed"):
        r1(world, fake, ids=[IDS["L1"]], partition="locked_evaluation", scope="locked-434")
    assert fake.calls == [] and not (world / "events/reference_annotation/locked_evaluation").exists()
    monkeypatch.setattr(cfg, "FREEZE", inputs.freeze_fingerprint())      # an approved freeze opens it
    assert inputs.select(data, [IDS["L1"]], partition="locked_evaluation") == [IDS["L1"]]
    with pytest.raises(SystemExit, match="no approved limit"):            # but not without an approved budget
        r1(world, Fake(), ids=[IDS["L1"]], partition="locked_evaluation", scope="locked-434", limit=None)
    monkeypatch.setitem(cfg.LLM, "thinking_level", "HIGH")                 # any change closes it again
    with pytest.raises(SystemExit, match="closed"):
        inputs.check_partition("locked_evaluation")


def test_requests_carry_only_blind_fields(world):
    fake = Fake()
    r1(world, fake)
    blob = json.dumps(fake.calls)
    for aid in IDS.values():
        assert aid not in blob
    for w in ("locked_evaluation", "dup:d1", "partition", "chunk_id", "A_core", "tier", "Gemini student"):
        assert w not in blob
    b = fake.calls[0]
    assert set(b) == {"model", "system", "contents", "config"} and b["model"] == "gemini-4-argon"
    assert b["config"]["thinking_level"] == "MEDIUM" and b["config"]["response_mime_type"] == "application/json"


def test_package_never_reads_student_weak_or_review_sources():
    src = Path(inputs.__file__).parent
    forbidden = ("llm_extraction", "gemini_extraction", "event_gold", "weak_label", "l3_context", "policy_input",
                 "processed/layer", "phase3b", "reviews.jsonl", "event_review", "historical_inventory",
                 "event_mentions")
    for f in src.glob("*.py"):
        text = f.read_text()
        for w in forbidden:
            assert w not in text, (f.name, w)


def test_pins():
    assert len(set(cfg.PILOT_IDS)) == 25 and cfg.LLM["model"] == "gemini-4-argon"
    assert cfg.LLM["thinking_level"] == "MEDIUM" and cfg.SCOPES["pilot-25"]["limit_usd"] == 25.0
    assert cfg.SCOPES["locked-434"]["limit_usd"] is None and cfg.FREEZE is None
    real = cfg.REPO_ROOT / cfg.GUIDELINE["path"]
    if real.exists():
        assert hashlib.sha256(real.read_bytes()).hexdigest() == cfg.GUIDELINE["sha256"]
        v1 = real.with_name("EVENT_IDENTITY_GUIDELINES_v1.md")
        assert hashlib.sha256(v1.read_bytes()).hexdigest() == \
            "9150b4d4500bedccb2367544812116f6d89854985b1f29720f90735711ce4daa"   # v1 unchanged


# ---------------------------------------------------------------- R1


def test_r1_validation_rules(world):
    data = inputs.load(world)
    a = inputs.article(data, IDS["d4"])
    ok = {"description": "Betaland imposed a duty on Alphaland wine.", "is_primary": True, "modality": "actual",
          "development_type": "policy_action", "actor_type": "government", "event_date": None,
          "event_date_text": None, "date_status": "not_stated", "supporting_chunks": ["C0"],
          "evidence_quote": "imposing a 15 percent duty on Alphaland wine", "model_uncertain": False,
          "model_note": None}
    assert validate.r1({"events": [ok], "no_event_reason": None}, a)[0] == []
    bad = lambda **kw: validate.r1({"events": [ok | kw], "no_event_reason": None}, a)[0]  # noqa: E731
    assert any("verbatim" in e for e in bad(evidence_quote="a duty on wine imposed by Betaland"))
    assert any("verbatim" in e for e in bad(supporting_chunks=["C1"]))
    assert any("unknown chunk" in e for e in bad(supporting_chunks=["C9"]))
    assert any("without event_date_text" in e for e in bad(event_date="2026-10-12", date_status="stated"))
    assert any("not in the article" in e for e in bad(event_date="2026-10-12", event_date_text="12 October",
                                                       date_status="stated"))
    assert any("needs an event_date" in e for e in bad(date_status="stated"))
    assert any("not in" in e for e in bad(development_type="gossip"))
    assert any("no primary" in e for e in bad(is_primary=False))
    cross = ok | {"supporting_chunks": ["C0", "C1"], "evidence_quote": "Alphaland wine, its commerce minister said"}
    assert validate.r1({"events": [cross], "no_event_reason": None}, a)[0] == []
    # zero events is valid; a secondary next to a primary is valid
    assert validate.r1({"events": [], "no_event_reason": "no trade policy"}, a)[0] == []
    sec = ok | {"is_primary": False, "description": "Betaland filed a WTO complaint.", "supporting_chunks": ["C2"],
                "evidence_quote": "filed a complaint against the steel tariff"}
    assert validate.r1({"events": [ok, sec], "no_event_reason": None}, a)[0] == []


def test_r1_run_publishes_v1_contract_tables(world):
    res = r1(world, Fake())
    assert res["published"]
    st = res["manifest"]["stats"]
    assert st["articles"]["ok"] == 4 and st["articles"]["no_events"] == 1
    assert st["mentions"] == 5 and st["primary_mentions"] == 4          # d4's secondary mention kept
    assert st["thinking_tokens"] == 5 * 1200 and st["cost_usd_gross"] > 0
    d = d_of(world, "r1", res["run_id"])
    A = pq.read_table(d / "reference_articles.parquet")
    M = pq.read_table(d / "reference_mentions.parquet")
    assert A.schema.equals(contracts.REFERENCE_ARTICLES, check_metadata=False)
    assert M.schema.equals(contracts.REFERENCE_MENTIONS, check_metadata=False)
    A, M = A.to_pandas().set_index("article_id"), M.to_pandas()
    assert A.at[IDS["d5"], "status"] == "no_events" and A.at[IDS["d5"], "n_mentions"] == 0
    assert A.at[IDS["d5"], "no_event_reason"] == "sports news"
    assert M["reference_mention_id"].str.match(rf"^{res['run_id']}:[0-9a-f]{{16}}:r\d\d$").all()
    assert (M["annotator"] == "gemini-4-argon").all() and (M["guideline_version"] == cfg.GUIDELINE["version"]).all()
    data = inputs.load(world)
    for r in M.itertuples():
        a = inputs.article(data, r.article_id)
        spans = [a.text[s:e] for c, s, e in a.chunks if c in set(r.supporting_chunk_ids)]
        assert any(validate.norm(r.evidence_quote) in validate.norm(s) for s in spans)
    m = json.loads((d / "manifest.json").read_text())
    assert m["partition"] == "development" and m["label_status"].startswith("silver")
    assert m["llm"]["model"] == "gemini-4-argon" and m["pricing"]["price_per_1m"]["input"] == 4.0
    led = pd.read_parquet(d / "cost_ledger.parquet")
    assert int(led["thinking_tokens"].iat[0]) == 6000


def test_r1_reask_once_then_ok(world):
    res = r1(world, Fake(bad_quotes={"d1"}))
    calls = pd.read_parquet(d_of(world, "r1", res["run_id"]) / "calls.parquet")
    d1 = calls[calls["item"] == IDS["d1"]]
    assert list(d1["round"]) == [0, 1] and d1["errors"].iat[0].size and not d1["errors"].iat[1].size


def test_r1_still_invalid_after_reask(world):
    fake = Fake(always_bad={"d2"})
    out = r1(world, fake, ids=[IDS["d2"]])
    assert out["manifest"]["stats"]["articles"]["invalid_output"] == 1
    assert len(fake.calls) == 1 + cfg.LLM["validation_retries"]


def test_r1_truncation_is_terminal(world):
    fake = Fake(truncate={"d1"})
    out = r1(world, fake, ids=[IDS["d1"]])
    assert out["manifest"]["stats"]["articles"]["invalid_output"] == 1 and len(fake.calls) == 1   # no re-ask


# ---------------------------------------------------------------- budget


def test_budget_stops_before_sending_and_publishes_nothing(world):
    fake = Fake()
    res = r1(world, fake, limit=0.0001)
    assert not res["published"] and res["status"]["budget_stopped"] == 5 and fake.calls == []
    assert runs.history(world / "events/reference_annotation/development/r1") == []


def test_budget_counts_retries_and_unknown_outcomes(world):
    b = bd.Budget(world / "ledger_root", "t", 10.0)
    body = {"model": "gemini-4-argon", "system": "s" * 400, "contents": "x" * 400,
            "config": {"response_json_schema": {}, "max_output_tokens": 1000}}
    price = cfg.PRICING["gemini-4-argon"]
    worst = bd.worst_case(body, price, cfg.BUDGET)
    assert worst == pytest.approx((math_ceil(len(json.dumps({"system": body["system"], "contents": body["contents"],
                                                             "schema": {}})) / 2.8 * 1.25) * 4 + 2000 * 20) / 1e6)
    calls = []

    class C:
        def create(self, body_):
            calls.append(1)
            if len(calls) == 1:
                raise cl.HTTPStatusError(503, "busy")
            if len(calls) == 2:
                raise cl.UnknownOutcome("ReadTimeout")
            return reply({}, prompt=100, out=50, think=30)
    rec = cl.call(C(), body, llm.Cache(world / "c"), b, price, cfg.LLM, cfg.BUDGET, {"stage": "r1"}, sleep=NOSLEEP)
    assert rec["status"] == "ok" and rec["attempts"] == 3
    lines = [json.loads(x) for x in b.path.read_text().splitlines()]
    assert [x["kind"] for x in lines] == ["http_error", "worst_case_unknown_outcome", "observed"]
    assert lines[0]["usd"] == 0 and lines[1]["usd"] == worst
    assert lines[2]["usd"] == pytest.approx((100 * 4 + 80 * 20) / 1e6)       # thinking billed as output
    assert bd.Budget(world / "ledger_root", "t", 10.0).spent() == pytest.approx(worst + lines[2]["usd"])

    class Bad:
        def create(self, body_):
            raise cl.HTTPStatusError(400, "INVALID_ARGUMENT")
    body2 = body | {"contents": "y" * 400}
    assert cl.call(Bad(), body2, llm.Cache(world / "c"), b, price, cfg.LLM, cfg.BUDGET, {}, sleep=NOSLEEP)[
        "status"] == "api_error"
    again = cl.call(None, body, llm.Cache(world / "c"), b, price, cfg.LLM, cfg.BUDGET, {}, sleep=NOSLEEP)
    assert again["cached"] and again["usd"] == 0


def math_ceil(x):
    import math
    return math.ceil(x)


def test_retries_never_exceed_the_limit(world):
    price = cfg.PRICING["gemini-4-argon"]
    body = {"model": "m", "system": "s" * 4000, "contents": "x" * 4000,
            "config": {"response_json_schema": {}, "max_output_tokens": 8192}}
    worst = bd.worst_case(body, price, cfg.BUDGET)
    b = bd.Budget(world / "lr", "t", worst * 2.5)

    class Timeout:
        n = 0

        def create(self, body_):
            Timeout.n += 1
            raise cl.UnknownOutcome("ReadTimeout")
    rec = cl.call(Timeout(), body, llm.Cache(world / "c"), b, price, cfg.LLM, cfg.BUDGET, {}, sleep=NOSLEEP)
    assert rec["status"] == "budget_stopped" and Timeout.n == 2 and b.spent() <= b.limit


def test_lock_blocks_a_second_spender(world):
    b1 = bd.Budget(world, "s", 1.0)
    with b1:
        with pytest.raises(SystemExit, match="locked"):
            with bd.Budget(world, "s", 1.0):
                pass
    assert not b1.lock.exists()


def test_scope_without_approved_limit_refuses_live_runs(world):
    with pytest.raises(SystemExit, match="no approved limit"):
        run.run_r1(world, DEV, allow_live=True, client_factory=Fake, scope="development-43", sleep=NOSLEEP)
    with pytest.raises(SystemExit, match="not development"):
        run.budget_for(world, "locked-434", "development", live=False)


def test_r1_and_r2_share_one_cumulative_budget(world, monkeypatch):
    res = r1(world, Fake())
    spent_r1 = res["spent_after_usd"]
    out = r2run(world, res["run_id"], Fake(), budget_cfg={"limit_usd": 25.0})
    assert out["published"]
    by = out["spent_by_stage"]
    assert set(by) == {"r1", "r2"} and by["r1"] == pytest.approx(spent_r1)
    assert out["manifest"]["budget"]["scope"] == "pilot-25"
    same = r2run(world, res["run_id"], Fake(), budget_cfg={"limit_usd": spent_r1 + by["r2"]}, mode="candidates")
    assert same["published"] and same["spent_after_usd"] == pytest.approx(spent_r1 + by["r2"])   # all from cache
    monkeypatch.setitem(cfg.R2, "batch", 2)                             # new requests: nothing left to pay them
    stopped = r2run(world, res["run_id"], Fake(), budget_cfg={"limit_usd": spent_r1 + by["r2"]})
    assert not stopped["published"] and stopped["spent_after_usd"] == pytest.approx(spent_r1 + by["r2"])


# ---------------------------------------------------------------- resume and immutability


def test_resume_from_cache_then_keep(world):
    first = Fake()
    one = r1(world, first, limit=0.0001)
    assert not one["published"] and first.calls == []
    partial = Fake()
    part = r1(world, partial, max_new_requests=2)                      # bounded batch: 2 new requests, then stop
    assert not part["published"] and part["status"]["deferred"] == 3 and len(partial.calls) == 2
    second = Fake()
    res = r1(world, second)                                             # the first two come from the cache
    assert res["published"] and len(second.calls) == 3
    third = Fake()
    again = r1(world, third)
    assert again["kept"] and third.calls == [] and again["run_id"] == res["run_id"]
    assert run.run_r1(world, DEV, allow_live=False, sleep=NOSLEEP)["kept"]


def test_cache_key_depends_on_model_prompt_and_settings(world, monkeypatch):
    data = inputs.load(world)
    a = inputs.article(data, DEV[0])
    k = cl.request_key(run.r1.body(a, prompts.r1_system(), cfg.LLM))
    monkeypatch.setitem(cfg.LLM, "thinking_level", "HIGH")
    assert cl.request_key(run.r1.body(a, prompts.r1_system(), cfg.LLM)) != k
    monkeypatch.setitem(cfg.LLM, "thinking_level", "MEDIUM")
    monkeypatch.setitem(cfg.LLM, "model", "gemini-4-carbon")
    assert cl.request_key(run.r1.body(a, prompts.r1_system(), cfg.LLM)) != k
    monkeypatch.setitem(cfg.LLM, "model", "gemini-4-argon")
    assert cl.request_key(run.r1.body(a, prompts.r1_system() + " ", cfg.LLM)) != k


def test_outputs_immutable_and_sources_untouched(world):
    proto = world / "events/eval_protocol"
    before = {p: runs.sha256(p) for p in proto.rglob("*") if p.is_file()}
    res = r1(world, Fake())
    d = d_of(world, "r1", res["run_id"])
    published = {p: runs.sha256(p) for p in d.rglob("*") if p.is_file()}
    assert r2run(world, res["run_id"], Fake())["published"]
    assert {p: runs.sha256(p) for p in proto.rglob("*") if p.is_file()} == before
    assert {p: runs.sha256(p) for p in d.rglob("*") if p.is_file()} == published


# ---------------------------------------------------------------- R2


def _m(i, art, desc):
    return {"id": i, "article_id": art, "description": desc, "evidence_quote": desc, "title": "t", "modality": "actual",
            "development_type": "policy_action", "actor_type": "government", "event_date": None,
            "date_status": "not_stated", "is_primary": True, "source_name": "s", "crawl_time": "2026-10-12T00:00:00Z"}


def test_r2_candidates_deterministic_and_forced():
    M = [_m("a", "x", "Alphaland steel tariff on Betaland imports"), _m("b", "y", "Alphaland steel tariff announced"),
         _m("c", "z", "Football cup final"), _m("d", "x", "Betaland wine duty")]
    C1 = r2.candidates(M, {"x": "dup:x", "y": "dup:y", "z": "dup:x"}, "candidates", 1)
    C2 = r2.candidates(list(reversed(M)), {"x": "dup:x", "y": "dup:y", "z": "dup:x"}, "candidates", 1)
    key = ["anchor", "candidate"]
    assert C1.sort_values(key).reset_index(drop=True).equals(C2.sort_values(key).reset_index(drop=True))
    a = C1[C1["anchor"] == "a"].set_index("candidate")
    assert a.at["b", "rank"] == 1 and a.at["b", "judged"] and a.at["d", "forced"] and a.at["c", "forced"]


def test_r2_combine_and_no_unsafe_transitive_merge():
    directed = {("a", "b"): "SAME_EVENT", ("b", "a"): "SAME_EVENT", ("b", "c"): "SAME_EVENT",
                ("c", "b"): "SAME_EVENT", ("a", "c"): "RELATED_EVENT", ("c", "a"): "RELATED_EVENT",
                ("a", "d"): "SAME_EVENT", ("d", "a"): "UNRELATED", ("c", "e"): "SAME_TOPIC", ("e", "c"): "UNRELATED"}
    pairs = r2.combine(directed)
    assert pairs[("a", "d")]["relation"] == "UNCERTAIN" and "direction_conflict" in pairs[("a", "d")]["note"]
    root, status, queue = r2.cluster(list("abcde"), pairs)
    assert root["a"] == root["b"] and root["c"] != root["a"]
    assert status["c"] == "uncertain" and status["e"] == "silver"
    assert {q["kind"] for q in queue} == {"blocked_merge", "direction_conflict"}


def test_r2_missing_judgements_are_unresolved_and_block_merges():
    expected = {(x, y) for x in "abc" for y in "abc" if x != y}
    directed = {("a", "b"): "SAME_EVENT", ("b", "a"): "SAME_EVENT", ("b", "c"): "SAME_EVENT",
                ("c", "b"): "SAME_EVENT"}                                # a~c never answered
    pairs = r2.combine(directed, expected)
    assert set(pairs) == {("a", "b"), ("a", "c"), ("b", "c")}           # nothing dropped
    assert pairs[("a", "c")] | {"note": ""} == {"relation": "UNCERTAIN", "status": "unresolved", "note": ""}
    root, status, queue = r2.cluster(list("abc"), pairs)
    assert len({root[x] for x in "abc"}) == 2                           # the a-b-c chain is not closed
    assert {"missing_decision", "blocked_merge"} <= {q["kind"] for q in queue}
    cov = r2.coverage(expected, directed, pairs, 3, "exhaustive")
    assert cov["expected_directed"] == 6 == cov["all_directed_n_n_minus_1"] and cov["missing_directed"] == 2
    assert cov["pairs_unresolved"] == 1 and cov["pairs_both_directions"] == 2


def test_r2_exhaustive_covers_n_n_minus_1_with_small_batches_and_truncation(world, monkeypatch):
    res = r1(world, Fake())
    monkeypatch.setitem(cfg.R2, "batch", 3)
    out = r2run(world, res["run_id"], Fake(truncate_r2_over=2))         # every 3-candidate batch is cut off: split
    assert out["published"]
    cov = out["manifest"]["stats"]["coverage"]
    assert cov["expected_directed"] == cov["all_directed_n_n_minus_1"] == 5 * 4 and cov["exhaustive_complete_plan"]
    assert cov["decided_directed"] == 20 and cov["missing_directed"] == 0 and cov["split_batches"] > 0
    D = pd.read_parquet(d_of(world, "r2", out["run_id"]) / "r2_decisions.parquet")
    assert len(D) == 20 and not D[["anchor", "candidate"]].duplicated().any() and D["relation"].notna().all()


def test_r2_invalid_batch_is_published_as_unresolved(world):
    res = r1(world, Fake())
    out = r2run(world, res["run_id"], Fake(invalid_r2={"wine"}))
    assert out["published"]
    st = out["manifest"]["stats"]
    assert st["coverage"]["missing_directed"] == 4 and st["coverage"]["pairs_unresolved"] == 0   # other side answered
    assert st["coverage"]["pairs_one_direction"] == 4
    R = pd.read_parquet(d_of(world, "r2", out["run_id"]) / "reference_relations.parquet")
    assert len(R) == 10 and R["note"].str.contains("missing:").sum() == 4


def test_r2_end_to_end_with_recall_diagnostics(world):
    res = r1(world, Fake())
    out = r2run(world, res["run_id"], Fake())
    d = d_of(world, "r2", out["run_id"])
    R = pq.read_table(d / "reference_relations.parquet")
    K = pq.read_table(d / "reference_clusters.parquet")
    assert R.schema.equals(contracts.REFERENCE_RELATIONS, check_metadata=False)
    assert K.schema.equals(contracts.REFERENCE_CLUSTERS, check_metadata=False)
    K = K.to_pandas()
    M = pd.read_parquet(d_of(world, "r1", res["run_id"]) / "reference_mentions.parquet").set_index(
        "reference_mention_id")
    ev = K.set_index("reference_mention_id")["reference_event_id"]
    steel = [i for i in M.index if KEY_OF[M.at[i, "description"]][0] == "steel"]
    assert len(steel) == 3 and ev[steel].nunique() == 1 and ev.nunique() == 3
    st = out["manifest"]["stats"]
    assert st["relations"]["SAME_EVENT"] == 3 and st["relations"]["RELATED_EVENT"] == 7
    assert st["candidate_recall"]["SAME_EVENT"]["recall@30"] == 1.0 and st["coverage"]["pairs_unresolved"] == 0


def test_r2_candidates_mode_verifies_closure(world, monkeypatch):
    res = r1(world, Fake())
    monkeypatch.setitem(cfg.R2, "candidate_k", 1)
    out = r2run(world, res["run_id"], Fake(), mode="candidates")
    st = out["manifest"]["stats"]
    assert st["coverage"]["closure"]["left_unjudged"] == 0
    K = pd.read_parquet(d_of(world, "r2", out["run_id"]) / "reference_clusters.parquet")
    R = pd.read_parquet(d_of(world, "r2", out["run_id"]) / "reference_relations.parquet").set_index(
        ["mention_a", "mention_b"])
    for _, g in K.groupby("reference_event_id"):                         # every pair inside an event was judged
        ids_ = sorted(g["reference_mention_id"])
        for i, x in enumerate(ids_):
            for y in ids_[i + 1:]:
                assert (x, y) in R.index and R.loc[(x, y), "relation"] == "SAME_EVENT"


# ---------------------------------------------------------------- review packets


def test_review_export_and_corrections(world):
    res = r1(world, Fake())
    out = r2run(world, res["run_id"], Fake())
    ex = review.export(world, res["run_id"], out["run_id"], n=3)
    assert ex["new"] and len(ex["articles"]) == 3
    d = Path(ex["dir"])
    again = review.export(world, res["run_id"], out["run_id"], n=3)
    assert not again["new"] and again["export_id"] == ex["export_id"]   # write-once
    text = "".join(p.read_text() for p in d.glob("packet_*.md"))
    assert "## Review questions" in text and "Over-merging" in text and "evidence" in text
    assert "[C0]" in text and STUDENT not in text and "weak_event" not in text
    index = json.loads((d / "index.json").read_text())
    assert index["r1_run"]["run_id"] == res["run_id"] and index["label_status"] == "silver"
    good = {"export_id": ex["export_id"], "article_id": index["articles"][0], "target": "mention", "target_id": "x",
            "issue": "missing_event", "proposed_change": {"description": "..."}, "rationale": "C1 states it",
            "proposed_by": "claude-code", "status": "proposed", "approved_by": None, "approved_at": None}
    f = d / "corrections.proposed.jsonl"
    f.write_text(json.dumps(good) + "\n")
    assert review.validate_corrections(f, index) == []
    bad = [good | {"status": "human_approved"}, good | {"status": "human_approved", "approved_by": "claude-code",
                                                         "approved_at": "2026-11-14"},
           good | {"issue": "vibes"}, {k: v for k, v in good.items() if k != "rationale"}]
    f.write_text("".join(json.dumps(b) + "\n" for b in bad))
    assert len(review.validate_corrections(f, index)) == 4
    published = d_of(world, "r1", res["run_id"])
    assert not any(p.name.startswith("corrections") for p in published.rglob("*"))


def test_review_selection_mixes_high_risk_and_seeded_random():
    arts = [f"a{i:02d}" for i in range(12)]
    A = pd.DataFrame({"article_id": arts, "n_mentions": [2, 1, 1, 1, 0, 0, 1, 1, 1, 1, 2, 1]})
    M = pd.DataFrame({"reference_mention_id": ["a00:0", "a00:1", "a01:0", "a02:0", "a03:0", "a06:0", "a07:0",
                                               "a08:0", "a09:0", "a10:0", "a10:1", "a11:0"]})
    M["article_id"] = M["reference_mention_id"].str[:3]
    K = pd.DataFrame({"reference_mention_id": M["reference_mention_id"], "status": "silver",
                      "reference_event_id": [f"e{i}" for i in range(len(M))]})
    K.loc[K["reference_mention_id"] == "a01:0", "status"] = "uncertain"
    K.loc[K["reference_mention_id"].isin(["a02:0", "a03:0"]), "reference_event_id"] = "shared"
    Q = pd.DataFrame(columns=["mention_a", "mention_b"])
    F = pd.DataFrame({"reference_mention_id": M["reference_mention_id"], "model_uncertain": False})
    F.loc[F["reference_mention_id"] == "a06:0", "model_uncertain"] = True
    sel = review.select(A, M, K, Q, n=8, n_random=3, F=F)
    assert len(sel) == 8 and len({a for a, _ in sel}) == 8
    risky = dict(sel[:5])
    assert risky["a01"] == "adjudication_or_uncertain_cluster" and risky["a06"] == "model_uncertain_mention"
    assert [risky.get(a) for a in ("a02", "a03")].count("multi_article_event") == 1   # one per shared event
    assert {"a00", "a10"} <= set(risky)
    assert all(r.startswith("random") for _, r in sel[5:]) and not set(dict(sel[5:])) & set(risky)
    assert review.select(A, M, K, Q, n=8, n_random=3, F=F) == sel           # reproducible
    # diversity: one five-article event in the queue cannot fill every slot, and the article in most rows goes first
    K2 = K.assign(reference_event_id=K["reference_event_id"].where(~K["reference_mention_id"].isin(
        ["a00:0", "a07:0", "a08:0", "a09:0", "a11:0"]), "big"))
    Q2 = pd.DataFrame({"mention_a": ["a01:0", "a01:0", "a07:0"], "mention_b": ["a08:0", "a09:0", "a01:0"]})
    K2.loc[K2["reference_mention_id"].isin(["a07:0", "a08:0", "a09:0"]), "status"] = "uncertain"
    top = review.select(A, M, K2, Q2, n=4, n_random=0, F=F)
    assert top[0][0] == "a01"
    assert len({a for a, _ in top} & {"a00", "a07", "a08", "a09", "a11"}) == 1
    few = review.select(A.iloc[4:6], M.iloc[:0], K.iloc[:0], Q, n=2, n_random=1, F=F.iloc[:0])
    assert [r for _, r in few] == ["random (seed 215)"] * 2                   # no risk signal: all random


def test_dry_run_plan_is_offline_and_within_budget(world):
    p = run.plan_r1(world, DEV)
    assert p["articles"] == 5 and p["worst_case_first_attempts_usd"] < 25 and p["input_tokens_source"] == "chars"
    assert not (world / "events/reference_annotation").exists()
    q = run.plan_r2(30, "exhaustive")
    assert q["requests"] == 30 and q["directed_decisions"] == 870
    assert run.plan_r2(30, "candidates")["directed_decisions"] == 30 * cfg.R2["candidate_k"]


# ---------------------------------------------------------------- the Gemini client (stubbed SDK)


def test_gemini_client_request_and_response_mapping(monkeypatch):
    genai = pytest.importorskip("google.genai")
    from google.genai import errors, types
    seen = {}

    class Models:
        def generate_content(self, model, contents, config):
            seen.update(model=model, contents=contents, config=config)
            part_t = NS(text="thinking...", thought=True)
            part_a = NS(text='{"events": []}', thought=None)
            return NS(candidates=[NS(content=NS(parts=[part_t, part_a]), finish_reason=types.FinishReason.STOP)],
                      usage_metadata=NS(prompt_token_count=1000, cached_content_token_count=200,
                                        candidates_token_count=40, thoughts_token_count=900, total_token_count=1940),
                      model_version="gemini-4-argon-001", response_id="rid")

        def count_tokens(self, model, contents, config):
            seen["count_config"] = config
            return NS(total_tokens=1234)

    class FakeGenaiClient:
        def __init__(self, **kw):
            seen["client_kw"] = kw
            self.models = Models()
    monkeypatch.setattr(genai, "Client", FakeGenaiClient)
    c = cl.VertexGemini("proj", "global", 30)
    assert seen["client_kw"]["vertexai"] and seen["client_kw"]["location"] == "global"
    assert seen["client_kw"]["http_options"].retry_options.attempts == 1          # SDK retries off
    body = {"model": "gemini-4-argon", "system": "SYS", "contents": "ARTICLE",
            "config": {"response_mime_type": "application/json", "response_json_schema": prompts.R1_SCHEMA,
                       "thinking_level": "MEDIUM", "max_output_tokens": 8192, "seed": 215}}
    r = c.create(body)
    cfg_ = seen["config"]
    assert seen["model"] == "gemini-4-argon" and cfg_.system_instruction == "SYS"
    assert cfg_.thinking_config.thinking_level == types.ThinkingLevel.MEDIUM and cfg_.thinking_config.thinking_budget \
        is None
    assert cfg_.response_json_schema == prompts.R1_SCHEMA and cfg_.max_output_tokens == 8192
    assert r["text"] == '{"events": []}' and r["finish_reason"] == "STOP"           # thought parts excluded
    assert r["usage"] == {"prompt_tokens": 1000, "cached_tokens": 200, "output_tokens": 40, "thinking_tokens": 900,
                          "total_tokens": 1940}
    assert bd.usage_cost(r["usage"], cfg.PRICING["gemini-4-argon"]) == pytest.approx((1000 * 4 + 940 * 20) / 1e6)
    assert c.count_tokens(body) == 1234 and seen["count_config"].system_instruction == "SYS"

    def boom(**kw):
        raise errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    c.client.models.generate_content = boom
    with pytest.raises(cl.HTTPStatusError) as e:
        c.create(body)
    assert e.value.status == 429

    class ReadTimeout(Exception):
        pass

    def slow(**kw):
        raise ReadTimeout("read")
    c.client.models.generate_content = slow
    with pytest.raises(cl.UnknownOutcome):
        c.create(body)
