"""Disruption extension of the event-identity reference, offline: backward compatibility of every Policy request, the scope-aware
prompts and render, the Disruption candidate signal, the extension mention table, the extension plan (anchors = Disruption
mentions, no Policy x Policy pair) and a whole fake-provider dry run to the combined Policy + Disruption reference."""

import hashlib
import json
import re

import pandas as pd
import pytest

from trade_risk_processor import runs
from trade_risk_processor.event_identity import (
    candidates,
    cohort,
    extension,
    mentions,
    prompts,
    refbuild,
    reference,
)
from trade_risk_processor.event_identity import config as cfg

PCFG = {"kind": "vertex-gemini", "family": "f1", "model": "fake-1", "location": "global", "thinking": "HIGH",
        "max_output_tokens": 1000, "timeout_s": 1.0, "price": {"input": 1.0, "output": 1.0}, "price_source": "t"}
USAGE = {"prompt_tokens": 1000, "output_tokens": 500, "thinking_tokens": 500, "cached_tokens": 0, "total_tokens": 2000}

# Frozen before the extension was written (v2 plan, 5,066 request bodies): the prompts and the render of a Policy request
POLICY_FINGERPRINTS_SHA = "545c3c203f4aa630dd8da1adc4bd9280feeffd5c30df33e91c7f1257ababd645"
V2_PLAN_SHA = "8bad39657ba8725b98cc473933d60157ce84114be220228bbede73769e4b16dc"


def resp(obj):
    return {"text": json.dumps(obj), "finish_reason": "STOP", "model_version": "v", "response_id": "r", "usage": USAGE}


def men(aid, idx, desc, day="20261026", partition="validation", kind="policy", **kw):
    r = {"mention_id": f"{aid}:{'m' if kind == 'policy' else 'd'}{idx:02d}", "article_id": aid, "mention_index": idx,
         "partition": partition, "day": day, "in_s1": False, "description": desc, "modality": "actual", "is_primary": True,
         "salience_score": 3, "evidence_confidence": "high", "event_date": None, "effective_date": None, "chunk_ids": ["c"],
         "evidence": [f"evidence of {aid}"], "title": f"Title {aid}", "source_name": "s.com",
         "crawl_time": f"{day[:4]}-{day[4:6]}-{day[6:]}T00:00:00Z", "page_date": None, "gkg_record_id": "g", "extraction": "x",
         "l3_implementers": [], "l3_affected": [], "l3_instrument": None, "event_type": kind}
    if kind == "disruption":
        r |= {"disruption_type": "shipping_attack", "disruption_status": "ongoing", "place": "Red Sea", "countries": ["YE"],
              "chokepoint": "red_sea_bab_el_mandeb"}
    r["id"] = r["mention_id"]
    return r | kw


# ---------------------------------------------------------------- backward compatibility


def test_policy_prompts_render_and_plan_are_unchanged():
    fp = hashlib.sha256(json.dumps(prompts.fingerprints(), sort_keys=True).encode()).hexdigest()
    assert fp == POLICY_FINGERPRINTS_SHA, "a Policy prompt, render or schema changed: every cache key would change"
    m = men("a1", 0, "Country X imposes a 10 percent duty on steel")
    assert "disruption:" not in prompts.mention(m, cfg.ANCHOR_EVIDENCE)
    frozen = {k: v for k, v in m.items() if k != "event_type"}         # a frozen policy record has no event_type at all
    assert prompts.mention(frozen, cfg.ANCHOR_EVIDENCE) == prompts.mention(m, cfg.ANCHOR_EVIDENCE)


def test_policy_only_requests_use_the_policy_system_prompt(monkeypatch):
    M = [men("a1", 0, "Country X imposes a duty on steel"), men("a2", 0, "Country X raises its duty on steel")]
    items = reference.pair_items(M, [(M[1]["id"], M[0]["id"])], [], "pair")
    assert items[0]["system"] == prompts.system("pair") and "section 9" not in items[0]["system"]


def test_plan_without_extension_has_no_extension_key(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "PROVIDERS", {"a": PCFG | {"family": "x", "model": "m1"}, "b": PCFG | {"family": "y", "model": "m2"}})
    plan = reference.make_plan("p", ["a:m00"], ["a:m00"], {"a": {"cap_usd": 1, "role": "full"}, "b": {"cap_usd": 1, "role": "full"}},
                               [], 0.2, "t", tmp_path, {"run_id": "r"})
    assert "extension" not in plan


# ---------------------------------------------------------------- guideline v1.3, scopes and render


def test_guideline_v13_is_v12_verbatim_plus_section_9():
    v12 = prompts.guideline_text("policy")
    v13 = prompts.guideline_text("disruption")
    body = v12.split("\n", 1)[1].lstrip("\n")
    assert body in v13 and "## 9. Disruption events" in v13 and "## 9." not in v12
    assert hashlib.sha256(v12.encode()).hexdigest() == cfg.GUIDELINE["sha256"]


def test_disruption_scope_uses_v13_and_renders_the_disruption_line():
    P, D = men("p1", 0, "Country X bans diesel exports"), men("d1", 0, "A tanker is hit near Bab el-Mandeb", kind="disruption")
    assert prompts.scope_of([P]) == "policy" and prompts.scope_of([P, D]) == "disruption"
    txt = prompts.mention(D, cfg.ANCHOR_EVIDENCE)
    assert "disruption: type shipping_attack; status ongoing; place Red Sea; countries YE; chokepoint red_sea_bab_el_mandeb" in txt
    items = reference.pair_items([P, D], [(D["id"], P["id"])], [], "pair")        # D anchor, P candidate: a cross-type pair
    assert items[0]["system"] == prompts.system("pair", "disruption") and "section 9" in items[0]["system"]
    assert prompts.fingerprints("disruption")["pair"]["prompt_sha256"] != prompts.fingerprints()["pair"]["prompt_sha256"]


def test_a_draft_guideline_blocks_live_requests_and_frozen_allows_them(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "PROVIDERS", {"a": PCFG | {"family": "x", "model": "m1"}, "b": PCFG | {"family": "y", "model": "m2"}})
    ext = {"mentions_table": extension.TABLE, "scope": {}, "catalog": "anchors", "event_types": ["disruption"]}
    plan = reference.make_plan("e", ["d:d00"], ["d:d00"], {"a": {"cap_usd": 1, "role": "full"}, "b": {"cap_usd": 1, "role": "full"}},
                               [], 0.2, "t", tmp_path, {"run_id": "r"}, extension=ext)
    assert plan["extension"]["guideline_disruption"]["version"] == "event-identity-v1.3"
    monkeypatch.setitem(cfg.GUIDELINE_DISRUPTION, "status", "draft")
    with pytest.raises(SystemExit, match="draft"):
        reference.make_engine(plan, "a", tmp_path, True, reference.NoBudget(), client=object())
    reference.make_engine(plan, "a", tmp_path, False, reference.NoBudget())              # an offline replay is fine
    monkeypatch.setitem(cfg.GUIDELINE_DISRUPTION, "status", "frozen")
    reference.make_engine(plan, "a", tmp_path, True, reference.NoBudget(), client=object())


def test_unknown_extension_setting_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "PROVIDERS", {"a": PCFG | {"family": "x", "model": "m1"}, "b": PCFG | {"family": "y", "model": "m2"}})
    with pytest.raises(SystemExit, match="unknown extension"):
        reference.make_plan("e2", ["d:d00"], ["d:d00"], {"a": {"cap_usd": 1, "role": "full"}, "b": {"cap_usd": 1, "role": "full"}},
                            [], 0.2, "t", tmp_path, {"run_id": "r"}, extension={"nope": 1})


# ---------------------------------------------------------------- candidates


def test_disruption_block_signal_links_same_place_and_leaves_policy_alone():
    D1 = men("d1", 0, "Drone hits tanker", kind="disruption", place="Port Sudan", chokepoint="none", countries=["SD"])
    D2 = men("d2", 0, "Fire at terminal", kind="disruption", place="Port Sudan", chokepoint="none", countries=["SD"],
             disruption_type="accident_fire_outage")
    D3 = men("d3", 0, "Strike at harbour", kind="disruption", place="Rotterdam", chokepoint="none", countries=["NL"],
             disruption_type="strike")
    P = men("p1", 0, "Country X bans diesel exports")
    sig = candidates.signals([D1, D2, D3, P])
    assert [j for j, _ in sig["block"][0]] == [1] and [j for j, _ in sig["block"][2]] == []
    assert sig["block"][3] == []
    assert candidates._disruption_keys(P) == []


# ---------------------------------------------------------------- the extension mention table


def _day(root, day, kind_rows, art_status, texts):
    """Synthetic l3_event dataset + fulltext runs and one disruption extraction run for one day (immutable runs, real layout)."""
    art = [{"article_id": a, "gkg_record_id": f"g{a}", "title": t, "source_name": "s.com", "crawl_time": f"{day[:4]}-{day[4:6]}-{day[6:]}T01:00:00Z"}
           for a, t, _ in texts]
    ctx = [{"article_id": a, "tier": "D_core"} for a, _, _ in texts]
    ta = [{"article_id": a, "text": x, "text_sha256": hashlib.sha256(x.encode()).hexdigest(), "page_date": None,
           "boilerplate_suspected": a == "x2", "short_text": False, "partial_text": False} for a, _, x in texts]
    ch = [{"chunk_id": f"{a}:000", "article_id": a, "chunk_index": 0, "char_start": 0, "char_end": len(x)} for a, _, x in texts]
    base = root / "events" / "l3_event" / day
    cohort._publish(base / "dataset", {"articles.parquet": (pd.DataFrame(art), None), "l3_context.parquet": (pd.DataFrame(ctx), None)}, {})
    cohort._publish(base / "fulltext", {"text_articles.parquet": (pd.DataFrame(ta), None), "chunks.parquet": (pd.DataFrame(ch), None)}, {})
    res = [{"article_id": a, "status": s, "text_sha256": hashlib.sha256(x.encode()).hexdigest(),
            "n_mentions": sum(1 for r in kind_rows if r["article_id"] == a)} for (a, _, x), s in zip(texts, art_status)]
    cols = ["mention_id", "article_id", "mention_index", "description", "salience_score", "is_primary", "evidence_confidence",
            "modality", "event_date", "effective_date", "disruption_type", "disruption_status", "place", "countries", "chokepoint",
            "supporting_chunk_ids"]
    M = pd.DataFrame(kind_rows, columns=cols)
    out = base / "llm_extraction_disruption"
    m = cohort._publish(out, {"event_mentions.parquet": (M, None), "article_results.parquet": (pd.DataFrame(res), None)},
                        {"settings": {"prompt_version": "extract-disruption-v1"}})
    return {"dir": str(out.relative_to(root)), "run_id": m["run_id"]}


def _drow(a, i, desc, place="Red Sea"):
    return {"mention_id": f"{a}:d{i:02d}", "article_id": a, "mention_index": i, "description": desc, "salience_score": 3,
            "is_primary": True, "evidence_confidence": "high", "modality": "actual", "event_date": None, "effective_date": None,
            "disruption_type": "shipping_attack", "disruption_status": "ongoing", "place": place, "countries": ["YE"],
            "chokepoint": "red_sea_bab_el_mandeb", "supporting_chunk_ids": [f"{a}:000"]}


@pytest.fixture
def ext_root(tmp_path):
    """data dir with a frozen policy table (2 mentions) and disruption extraction runs on a train and a test day."""
    data = tmp_path / "data"
    root = data / "events" / "identity_v2"
    P = pd.DataFrame([men("p1", 0, "Country X bans diesel exports", "20261012", "train") | {"in_s1": False},
                      men("p2", 0, "Country Y cuts tariffs on steel", "20261116", "test")])
    P = P[mentions.REQUIRED[:0] + [c for c in mentions.REQUIRED]] if False else P
    Pm = P.rename(columns={}).assign(mention_index=0)[mentions.REQUIRED]
    ids = cohort.ids_sha(Pm["mention_id"])
    cohort._publish(root / "mentions", {"mentions.parquet": (Pm, None), "articles.parquet": (pd.DataFrame({"article_id": ["p1", "p2"]}), None)},
                    {"stats": {"mention_ids_sha256": ids}})
    cohort._publish(root / "passages", {"passages.parquet": (pd.DataFrame({"mention_id": ["p1:m00", "p2:m00"],
                                                                           "passages": [["Country X bans diesel exports in full."], ["Y cuts."]]}), None)},
                    {"mentions_run": runs.current(root / "mentions")[1]["run_id"]})
    t1 = [("d1", "Houthi drone hits tanker in Red Sea", "A drone struck a tanker in the Red Sea on Monday."),
          ("d2", "Houthi drone hits tanker in Red Sea", "A tanker was hit by a drone in the Red Sea."),
          ("x2", "Boilerplate page", "Cookie policy. Subscribe now.")]
    pin1 = _day(data, "20261012", [_drow("d1", 0, "A drone hits a tanker in the Red Sea"), _drow("d2", 0, "A tanker is struck by a drone in the Red Sea")],
                ["ok", "ok", "no_events"], t1)
    t2 = [("d9", "Port strike in Rotterdam", "Dockers at Rotterdam started a strike on Tuesday."),
          ("d8", "Broken extraction", "Some text")]
    pin2 = _day(data, "20261116", [_drow("d9", 0, "Dockers strike at the port of Rotterdam", "Rotterdam")], ["ok", "api_error"], t2)
    return data, root, {"20261012": pin1, "20261116": pin2}


def test_extension_table_keeps_policy_rows_and_partitions_disruption_by_day(ext_root):
    data, root, pins = ext_root
    m = extension.freeze(data, root, pins)
    T = pd.read_parquet(runs.current(root / extension.TABLE)[0] / "mentions.parquet")
    pol_before = pd.read_parquet(runs.current(root / "mentions")[0] / "mentions.parquet")
    pol = T[T["event_type"] == "policy"].reset_index(drop=True)
    for c in mentions.REQUIRED:                                           # the policy rows are the frozen rows, value for value
        assert [list(x) if hasattr(x, "tolist") else x for x in pol[c]] == [list(x) if hasattr(x, "tolist") else x for x in pol_before[c]]
    D = T[T["event_type"] == "disruption"]
    assert set(D["mention_id"]) == {"d1:d00", "d2:d00", "d9:d00"}                     # d8 failed extraction: excluded, listed
    assert dict(zip(D["mention_id"], D["partition"])) == {"d1:d00": "train", "d2:d00": "train", "d9:d00": "test"}
    assert m["stats"]["excluded_failed_extraction"] == ["d8"] and m["stats"]["by_partition_type"]["train/disruption"] == 2
    A = pd.read_parquet(runs.current(root / extension.TABLE)[0] / "articles.parquet").set_index("article_id")
    assert A.at["d2", "near_duplicate_of"] == "d1" and bool(A.at["d2", "kept"])      # flagged, never dropped for a similar title
    assert bool(A.at["x2", "boilerplate_suspected"]) and bool(A.at["x2", "kept"])
    assert m["input_fingerprint"] == extension.freeze(data, root, pins)["input_fingerprint"]       # idempotent


def test_extension_table_loads_with_passages_and_refuses_collisions(ext_root):
    data, root, pins = ext_root
    extension.freeze(data, root, pins)
    extension.freeze_passages(data, root)
    M, link = mentions.load(root, extension.TABLE)
    by = {m["id"]: m for m in M}
    assert by["d9:d00"]["event_type"] == "disruption" and by["d9:d00"]["countries"] == ["YE"]
    assert by["d9:d00"]["evidence"] == ["Dockers at Rotterdam started a strike on Tuesday."]
    assert by["p1:m00"]["evidence"] == ["Country X bans diesel exports in full."] and by["p1:m00"]["event_type"] == "policy"
    rep = extension.report(root)
    assert rep["stats"]["disruption_mentions"] == 3 and rep["flags"]["boilerplate_suspected"] == 1 and rep["near_duplicate_articles"] == 1
    assert link["mention_ids_sha256"] == cohort.ids_sha(by)
    with pytest.raises(SystemExit):
        mentions.load(root, "nope")


# ---------------------------------------------------------------- the whole flow, fake annotators


class Oracle:
    """Answers by truth (description -> event id): same event if equal, related otherwise. Records the system prompts it saw."""

    def __init__(self, truth):
        self.truth, self.systems = truth, []

    def create(self, b):
        self.systems.append(b["system"])
        t = b["contents"]
        if t.startswith("1. ["):
            rows = re.findall(r"^(\d+)\. \[.*?\] (.*?) \(title", t, re.MULTILINE)
            g = {}
            for k, d in rows:
                g.setdefault(self.truth[d], []).append(int(k))
            return resp({"groups": [{"mentions": v, "event": "e"} for v in g.values() if len(v) > 1]})
        a = re.search(r"description: (.*)", t)[1]
        cs = re.findall(r"^C(\d+)(?: \[same article as the anchor\])?\ndescription: (.*)", t, re.MULTILINE)
        return resp({"anchor_validity": "VALID", "anchor_reason": "", "decisions": [
            {"candidate": f"C{i}", "relation": "SAME_EVENT" if self.truth[a] == self.truth[d] else "RELATED_EVENT", "reason": "x"}
            for i, d in cs]})


def test_dry_run_policy_plan_plus_disruption_plan_to_one_reference(tmp_path, monkeypatch):
    # policy mentions (validation) and disruption mentions (validation) in one extended table
    pol = [men(f"p{i}", 0, f"Country{i % 3} imposes a {10 + i % 3} percent duty on product{i % 3} item {i}") for i in range(6)]
    dis = [men(f"d{i}", 0, f"Drone attack on tanker near Aden incident{i % 2} report {i}", kind="disruption") for i in range(6)]
    truth = {m["description"]: ("P", int(m["description"].split("Country")[1][0])) for m in pol}
    truth |= {m["description"]: ("D", int(re.search(r"incident(\d)", m["description"])[1])) for m in dis}
    M = sorted(pol + dis, key=lambda m: (m["crawl_time"], m["article_id"]))
    monkeypatch.setattr(reference.mentions, "load", lambda root=None, table="mentions": (M, {"run_id": "r"}))
    monkeypatch.setattr(cfg, "PROVIDERS", {"a1": PCFG | {"family": "x", "model": "m1"}, "a2": PCFG | {"family": "y", "model": "m2"}})
    monkeypatch.setitem(cfg.GUIDELINE_DISRUPTION, "status", "frozen")
    ann = {"a1": {"cap_usd": 5.0, "role": "full"}, "a2": {"cap_usd": 5.0, "role": "full"}}
    pids, dids = [m["id"] for m in pol], [m["id"] for m in dis]
    p_plan = reference.make_plan("tp", pids, pids, ann, [], 0.2, "policy", tmp_path, {"run_id": "r"})
    scope = {a: {p: "within" for p in reference.PARTS} for a in ann}
    d_plan = reference.make_plan("td", pids + dids, dids, ann, [], 0.2, "disruption", tmp_path, {"run_id": "r"},
                                 extension={"mentions_table": extension.TABLE, "scope": scope, "catalog": "anchors",
                                            "event_types": ["disruption"]})
    clients = {"tp": {"a1": Oracle(truth), "a2": Oracle(truth)}, "td": {"a1": Oracle(truth), "a2": Oracle(truth)}}
    for tag, plan in (("tp", p_plan), ("td", d_plan)):
        for a, c in clients[tag].items():
            with reference.scope_budget(plan, a, tmp_path) as b:
                Mp = reference.get_mentions(plan, tmp_path)
                items = reference.catalog_items([m for m in Mp if m["id"] in set(plan["anchors"])]
                                                if plan.get("extension") else Mp)
                assert reference.make_engine(plan, a, tmp_path, True, b, c).run(items, "catalog")["complete"]
        reference.freeze_candidates(tag, tmp_path)
    C_p, C_d = reference.candidate_table("tp", tmp_path), reference.candidate_table("td", tmp_path)
    kind = {m["id"]: m["event_type"] for m in M}
    assert {kind[a] + kind[c] for a, c in zip(C_p["anchor"], C_p["candidate"])} == {"policypolicy"}
    assert all("disruption" in (kind[a], kind[c]) for a, c in zip(C_d["anchor"], C_d["candidate"])), "no Policy x Policy pair"
    assert set(C_d["anchor"]) <= set(dids)                                   # the Disruption mention is always the anchor
    for tag, plan in (("tp", p_plan), ("td", d_plan)):
        for a, c in clients[tag].items():
            with reference.scope_budget(plan, a, tmp_path) as b:
                r = reference.annotate(plan, a, reference.get_mentions(plan, tmp_path), reference.candidate_table(tag, tmp_path),
                                       reference.make_engine(plan, a, tmp_path, True, b, c), part="validation")
            assert r["complete"]
    assert all("section 9" in s for s in clients["td"]["a1"].systems), "every request of the extension plan is Disruption scope"
    assert all("section 9" not in s for s in clients["tp"]["a1"].systems)
    monkeypatch.setattr(extension.mentions, "load", lambda root=None, table="mentions": (M, {"run_id": "r"}))
    with pytest.raises(SystemExit, match="caps must name"):
        extension.make_plan_v3(tmp_path, "td2", None, base_tag="tp")
    made = extension.make_plan_v3(tmp_path, "td2", {"a1": 5.0, "a2": 5.0}, base_tag="tp")
    assert made["anchors"] == sorted(dids) and made["extension"]["scope"]["a1"]["test"] == "within"
    assert made["extension"]["catalog"] == "anchors" and made["annotators"]["a1"]["cap_usd"] == 5.0
    out = refbuild.export_reference(tmp_path, "validation", "dry-run", tags=("tp", "td"))
    for a in ann:
        A = pd.read_parquet(f"{out['references'][a]['path']}/runs/{out['references'][a]['run_id']}/assignments.parquet")
        ev = dict(zip(A["mention_id"], A["reference_event_id"]))
        assert set(ev) == {m["id"] for m in M} and A["event_type"].isin(["policy", "disruption"]).all()
        by = {m["id"]: m for m in M}
        for i in ev:
            for j in ev:
                if i < j and ev[i] is not None and ev[j] is not None:
                    assert (ev[i] == ev[j]) == (truth[by[i]["description"]] == truth[by[j]["description"]])
        assert not ({ev[i] for i in pids if ev[i]} & {ev[i] for i in dids if ev[i]}), "no event mixes the two types"


def test_a_cross_type_same_event_label_never_merges_the_two_types():
    mentions_ = [{"mention_id": "p:m00", "article_id": "p", "partition": "validation", "event_type": "policy"},
                 {"mention_id": "d:d00", "article_id": "d", "partition": "validation", "event_type": "disruption"}]
    labels = [{"mention_a": "p:m00", "mention_b": "d:d00", "relation": "SAME_EVENT", "source": "candidate_pass"}]
    res = refbuild.build(mentions_, labels, {"p:m00": "VALID", "d:d00": "VALID"}, partition="validation", annotator="a")
    A = res["assignments"].set_index("mention_id")
    assert A.at["p:m00", "reference_event_id"] != A.at["d:d00", "reference_event_id"]
    assert res["constraints"].iloc[0]["constraint"] == "unknown" and res["constraints"].iloc[0]["label_status"] == "cross_type_same"
