"""Evaluation protocol v1 (event_protocol), offline: synthetic pinned source runs in a temporary data folder ->
partition completeness and disjointness, duplicate-component closure, historical overlap and chronology flags,
multi-event mentions, the blind reference-input allowlist, source provenance (pinned runs, never CURRENT.json), and
manifest determinism and immutability. No network, no model call; the real data/ folder is never touched."""

import hashlib
import json

import pandas as pd
import pytest

from trade_risk_processor import runs
from trade_risk_processor.event_data import schema
from trade_risk_processor.event_protocol import blind, build, contracts, partition
from trade_risk_processor.event_protocol import config as cfg

DAY = pd.Timestamp("2026-10-12T08:00:00Z")


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def words(tag: str, n: int) -> list[str]:
    return [f"{tag}w{k}" for k in range(n)]


# Texts: p1, p2 pilot; d1 identical to p1; c1 contains p2 (+50 words); c2 is c1's tail (+10 words): linked to p2 only
# through c1. e1..e4 locked; e3 identical to e2; x1 ineligible copy of e1; n1 no full text.
P2 = words("p2", 200)
C1 = P2 + words("c1", 50)
TEXTS = {
    "p1": " ".join(words("p1", 150)), "p2": " ".join(P2), "d1": " ".join(words("p1", 150)),
    "c1": " ".join(C1), "c2": " ".join(C1[-50:] + words("c2", 10)),
    "e1": " ".join(words("e1", 150)), "e2": " ".join(words("e2", 150)), "e3": " ".join(words("e2", 150)),
    "e4": " ".join(words("e4", 150)), "x1": " ".join(words("e1", 150)), "n1": None,
}
IDS = {k: f"{i:02d}{k}".ljust(16, "0") for i, k in enumerate(TEXTS)}
TITLE_E4 = "Steel tariffs raised on imports from partner country this week"
TITLES = {k: f"{k} alpha{k} beta{k} gamma{k} delta{k} story" for k in TEXTS} | {"d1": TITLE_E4, "e4": TITLE_E4}
PILOT = ("p1", "p2")
GOLD_TEXT_G7 = " ".join(words("e2", 150) + ["extra", "teaser", "line"])


def chunks_of(aid: str, text: str) -> list[dict]:
    """Two chunks per text: halves by characters."""
    mid = len(text) // 2
    return [{"chunk_id": f"{aid}:000", "article_id": aid, "chunk_index": 0, "char_start": 0, "char_end": mid,
             "text": text[:mid]},
            {"chunk_id": f"{aid}:001", "article_id": aid, "chunk_index": 1, "char_start": mid, "char_end": len(text),
             "text": text[mid:]}]


def publish(root, rel: str, files: dict[str, pd.DataFrame], extra: dict | None = None) -> dict:
    d = root / rel
    run_id = runs.new_run_id()
    tmp = runs.begin(d, run_id)
    outs = {}
    for name, df in files.items():
        df.to_parquet(tmp / name, index=False)
        outs[name] = {"rows": len(df), "sha256": runs.sha256(tmp / name)}
    final = runs.publish(d, tmp, {"run_id": run_id, "outputs": outs, **(extra or {})})
    return {"dir": rel, "run_id": run_id, "manifest_sha256": runs.sha256(final / runs.MANIFEST), "files": list(files)}


def l3_tables():
    A, T, C, ctx = [], [], [], []
    for k, text in TEXTS.items():
        aid = IDS[k]
        A.append({"article_id": aid, "gkg_record_id": f"g-{k}", "title": TITLES[k], "source_name": f"{k}.com",
                  "crawl_time": DAY, "url": f"https://{k}.com/a", "sample_stratum": "A_core", "sample_weight": 1.0})
        T.append({"article_id": aid, "extraction_status": "ok" if text else "not_found", "text": text,
                  "text_sha256": sha(text) if text else None, "partial_text": False if text else None,
                  "boilerplate_suspected": k == "x1" if text else None,
                  "page_date": "2026-10-13" if k == "e4" else "2026-09-01" if k == "e2" else "2026-10-12"})
        if text:
            C += chunks_of(aid, text)
        ctx.append({"article_id": aid, "tier": "A_core", "l3_summary": f"Layer three summary of {k} for the judge"})
    return pd.DataFrame(A), pd.DataFrame(T), pd.DataFrame(C), pd.DataFrame(ctx)


def gold_tables():
    """Gold: e1 (overlap, dev); g1 same weak event as e1, before the day; g2 unrelated, before; g3 after the day;
    g4 held out; g5 generic; g6 title near-dup of e4; g7 text near-dup of e2."""
    before, after = pd.Timestamp("2026-09-22T10:00:00Z"), pd.Timestamp("2026-10-15T10:00:00Z")
    rows = [  # key, article_id, crawl, title, split, unit, event, kind, reason
        ("e1", IDS["e1"], DAY, TITLES["e1"], "dev", "U1", "W1", "specific_claimed", "assigned"),
        ("g1", "g1".ljust(16, "0"), before, "g1 one two three four", "teacher_train", "UG1", "W1",
         "specific_claimed", "assigned"),
        ("g2", "g2".ljust(16, "0"), before, "g2 one two three four", "teacher_train", "UG2", "W2",
         "specific_claimed", "assigned"),
        ("g3", "g3".ljust(16, "0"), after, "g3 one two three four", "dev", "UG3", "W3", "specific_claimed",
         "assigned"),
        ("g4", "g4".ljust(16, "0"), before, "g4 one two three four", "heldout_eval", "UG4", "W4",
         "specific_claimed", "assigned"),
        ("g5", "g5".ljust(16, "0"), before, "g5 one two three four", "quarantine", "UG5", "generic_x",
         "generic_topic", "generic_topic"),
        ("g6", "g6".ljust(16, "0"), before, TITLE_E4, "teacher_train", "UG6", "W6", "specific_claimed", "assigned"),
        ("g7", "g7".ljust(16, "0"), before, "g7 one two three four", "teacher_train", "UG7", "W7",
         "specific_claimed", "assigned"),
    ]
    GA = pd.DataFrame([{"article_id": r[1], "week_start": "20260921", "title": r[3], "crawl_time": r[2]}
                       for r in rows])
    GW = pd.DataFrame([{"article_id": r[1], "weak_event_id": r[6], "weak_event_title": f"Weak event {r[6]}",
                        "event_kind": r[7], "map_conflict": False} for r in rows])
    GS = pd.DataFrame([{"article_id": r[1], "split": r[4], "split_unit": r[5], "split_reason": r[8],
                        "in_pilot": r[0] == "e1"} for r in rows])
    GT = pd.DataFrame([{"article_id": r[1], "extraction_status": "ok" if r[0] == "g7" else "not_attempted",
                        "text": GOLD_TEXT_G7 if r[0] == "g7" else None,
                        "text_sha256": sha(GOLD_TEXT_G7) if r[0] == "g7" else None} for r in rows])
    return GA, GW, GS, GT


@pytest.fixture
def world(tmp_path):
    """A data folder with every pinned source published as a run, and the pins for it."""
    A, T, C, ctx = l3_tables()
    GA, GW, GS, GT = gold_tables()
    eligible = sum(1 for k, t in TEXTS.items() if t and k != "x1")
    pa_ = pd.DataFrame([{"article_id": IDS[k], "status": "ok", "n_mentions": 2 if k == "p1" else 1} for k in PILOT])
    pm = pd.DataFrame([{"event_mention_id": f"{IDS['p1']}:m00", "article_id": IDS["p1"],
                        "description": "Country P1 raised tariffs on steel imports from Partner P1 by ten percent."},
                       {"event_mention_id": f"{IDS['p1']}:m01", "article_id": IDS["p1"],
                        "description": "Country P1 opened an anti-dumping investigation into aluminium foil imports."},
                       {"event_mention_id": f"{IDS['p2']}:m00", "article_id": IDS["p2"],
                        "description": "Country P2 and Partner P2 signed a framework trade agreement on Monday."}])
    pins = {
        "policy_input": publish(tmp_path, "events/policy_input/20261012",
                                {"input.parquet": pd.DataFrame({"GKGRECORDID": A["gkg_record_id"]})}),
        "l3_dataset": publish(tmp_path, "events/l3_policy/20261012/dataset",
                              {"articles.parquet": A, "l3_context.parquet": ctx},
                              {"counts": {"gold_overlap": {"dev": 1}}}),
        "l3_fulltext": publish(tmp_path, "events/l3_policy/20261012/fulltext",
                               {"text_articles.parquet": T, "chunks.parquet": C},
                               {"counts": {"eligibility": {"A_core|eligible": eligible}}}),
        "l3_pilot_extraction": publish(tmp_path, "events/l3_policy/20261012/llm_extraction",
                                       {"article_results.parquet": pa_, "event_mentions.parquet": pm}),
        "gold_dataset": publish(tmp_path, "events/event_gold",
                                {"articles.parquet": GA, "weak_labels.parquet": GW, "splits.parquet": GS}),
        "gold_fulltext": publish(tmp_path, "events/fulltext", {"text_articles.parquet": GT}),
        "gold_llm_pilot": publish(tmp_path, "events/llm_extraction",
                                  {"article_results.parquet": pd.DataFrame({"article_id": [IDS["e1"]]})}),
    }
    return tmp_path, pins


def ea_of(res) -> pd.DataFrame:
    return res["tables"]["eval_articles.parquet"].set_index("article_id")


# ---------------------------------------------------------------- partition


def test_partition_complete_and_disjoint(world):
    root, pins = world
    res = build.make(root, pins)
    assert all(res["checks"].values()), [k for k, v in res["checks"].items() if not v]
    EA = ea_of(res)
    assert len(EA) == len(TEXTS) and EA.index.is_unique
    dev, locked = set(EA.index[EA["partition"] == cfg.DEVELOPMENT]), set(EA.index[EA["partition"] == cfg.LOCKED])
    assert not dev & locked
    assert dev | locked == set(EA.index[EA["eligibility"] == "eligible"])
    assert EA.at[IDS["x1"], "partition"] == cfg.OUTSIDE and EA.at[IDS["n1"], "partition"] == cfg.OUTSIDE
    assert EA.at[IDS["n1"], "eligibility"] == "no_full_text" and EA.at[IDS["x1"], "eligibility"] == "needs_review"


def test_duplicate_component_closure(world):
    root, pins = world
    EA = ea_of(build.make(root, pins))
    for k in ("p1", "d1", "p2", "c1", "c2"):          # c2 reaches p2 only through c1
        assert EA.at[IDS[k], "partition"] == cfg.DEVELOPMENT, k
    assert EA.at[IDS["c2"], "dup_component_id"] == EA.at[IDS["p2"], "dup_component_id"]
    assert EA.at[IDS["c1"], "dup_component_size"] == 3
    assert {EA.at[IDS["e2"], "partition"], EA.at[IDS["e3"], "partition"]} == {cfg.LOCKED}
    assert EA.at[IDS["e2"], "has_identical_text_copy"] and EA.at[IDS["d1"], "has_identical_text_copy"]
    assert "dup_component_has_ineligible_member" in EA.at[IDS["e1"], "risk_reasons"]   # x1 copies e1


def test_text_pairs_rule_and_components():
    T = pd.DataFrame({"article_id": ["a", "b", "c", "d"],
                      "text": [" ".join(P2), " ".join(C1), " ".join(C1[-50:] + words("c2", 10)), "unrelated"],
                      "text_sha256": ["1", "2", "3", "4"]})
    P = partition.text_pairs(T)
    assert set(zip(P["a"], P["b"])) == {("a", "b"), ("b", "c")}
    comp = partition.components(list(T["article_id"]), P)
    assert comp["a"] == comp["b"] == comp["c"] == "dup:a" and comp["d"] == "dup:d"


def test_assign_refuses_ineligible_pilot():
    el = pd.Series({"a": "eligible", "b": "needs_review"})
    comp = pd.Series({"a": "dup:a", "b": "dup:b"})
    with pytest.raises(ValueError, match="not eligible"):
        partition.assign(el, {"b"}, comp)


def test_title_near_duplicates_are_flags_not_components(world):
    root, pins = world
    EA = ea_of(build.make(root, pins))
    assert EA.at[IDS["d1"], "title_near_dup_cross_partition"] and EA.at[IDS["e4"], "title_near_dup_cross_partition"]
    assert EA.at[IDS["e4"], "partition"] == cfg.LOCKED              # a title match does not move an article


# ---------------------------------------------------------------- historical inventory


def test_historical_overlap_detection(world):
    root, pins = world
    res = build.make(root, pins)
    EA = ea_of(res)
    H = res["tables"]["historical_inventory.parquet"].set_index("article_id")
    e1, g = IDS["e1"], {k: k.ljust(16, "0") for k in ("g1", "g2", "g3", "g4", "g5", "g6", "g7")}
    assert EA.at[e1, "hist_overlap"] and EA.at[e1, "hist_split"] == "dev"
    assert {"hist_weak_labels_read", "gold_prompt_pilot", "prompt_design_llm_output_read"} <= set(
        EA.at[e1, "risk_reasons"])
    assert "prompt_design_llm_output_read" not in EA.at[IDS["e2"], "risk_reasons"]
    assert H.at[e1, "l3_overlap"] and H.at[e1, "training_status"] == "quarantined"
    assert H.at[g["g1"], "weak_event_touches_locked"]                     # same weak event as e1: suspected only
    assert H.at[g["g6"], "near_dup_locked"] and H.at[g["g7"], "near_dup_locked"]   # title / text near-dup
    assert "gold_unreadable_split" in H.at[g["g4"], "quarantine_reasons"]
    assert H.at[g["g5"], "weak_group_conflict"]
    for k in ("g4", "g5", "g6", "g7"):
        assert H.at[g[k], "training_status"] == "quarantined", k
    assert (H["supervision"] == "ai_weak_title_level").all()


def test_chronological_and_event_disjoint_settings(world):
    root, pins = world
    H = build.make(root, pins)["tables"]["historical_inventory.parquet"].set_index("article_id")
    g1, g2, g3 = (k.ljust(16, "0") for k in ("g1", "g2", "g3"))
    assert H.at[g3, "time_relation"] == "after_eval_day" and H.at[IDS["e1"], "time_relation"] == "eval_day"
    assert H.at[g1, "strict_chronological_candidate"] and not H.at[g1, "event_disjoint_candidate"]
    assert H.at[g2, "strict_chronological_candidate"] and H.at[g2, "event_disjoint_candidate"]
    assert not H.at[g3, "strict_chronological_candidate"] and H.at[g3, "event_disjoint_candidate"]
    assert (H.loc[H["strict_chronological_candidate"], "crawl_time"] < cfg.EVAL_DAY_START).all()
    assert "no_full_text" in H.at[g2, "quarantine_reasons"]               # flagged, still only a weak candidate


# ---------------------------------------------------------------- mentions


def test_multi_event_article_mentions_share_its_partition(world):
    root, pins = world
    res = build.make(root, pins)
    EA = res["tables"]["eval_articles.parquet"]
    M = pd.DataFrame({"event_mention_id": [f"{IDS['p1']}:m00", f"{IDS['p1']}:m01", f"{IDS['e2']}:m00"],
                      "article_id": [IDS["p1"], IDS["p1"], IDS["e2"]]})
    MP = partition.mention_partitions(M, EA)
    assert MP.groupby("article_id")["partition"].nunique().max() == 1
    assert list(MP["partition"]) == [cfg.DEVELOPMENT, cfg.DEVELOPMENT, cfg.LOCKED]
    assert res["checks"]["pilot_mentions_in_development"] and res["stats"]["pilot_mentions"] == 3
    with pytest.raises(ValueError, match="outside the protocol"):
        partition.mention_partitions(pd.DataFrame({"event_mention_id": ["z:m00"], "article_id": ["z"]}), EA)


# ---------------------------------------------------------------- blind reference input


def test_blind_input_is_exactly_the_allowlist(world):
    root, pins = world
    res = build.make(root, pins)
    P = res["tables"]["reference_input.parquet"]
    assert tuple(P.columns) == blind.ALLOWED
    forbidden = ("tier", "sample_stratum", "url", "l3_summary", "weak_event_id", "partition", "split",
                 "event_mention_id", "description", "risk_reasons", "hist_split")
    assert not set(forbidden) & set(P.columns)
    for c in blind.ALLOWED:
        if c != "article_id":
            assert not blind.FORBIDDEN.search(c), c
    EA = ea_of(res)
    assert set(P["article_id"]) == set(EA.index[EA["partition"] != cfg.OUTSIDE])
    _, T, C, _ = l3_tables()
    assert blind.validate(P, T, C) == []
    assert P.set_index("article_id").at[IDS["e4"], "publication_date_status"] == "after_crawl_day"


def test_blind_validate_refuses_extra_fields_and_altered_content(world):
    root, pins = world
    P = build.make(root, pins)["tables"]["reference_input.parquet"]
    _, T, C, _ = l3_tables()
    assert any("allowlist" in e for e in blind.validate(P.assign(l3_summary="x"), T, C))
    assert any("forbidden" in e for e in blind.validate(P.assign(weak_event_id="x")))
    bad = P.copy()
    bad.at[0, "text"] = bad.at[0, "text"] + " injected"
    assert any("text_sha256" in e for e in blind.validate(bad))
    bad = P.copy()
    ch = [dict(k) for k in bad.at[0, "chunks"]]
    ch[0]["text"] = "tampered"
    bad.at[0, "chunks"] = ch
    assert any("char_start:char_end" in e for e in blind.validate(bad))
    bad = P.copy()
    ch = [dict(k) | {"mention_id": "m"} for k in bad.at[0, "chunks"]]
    bad.at[0, "chunks"] = ch
    assert any("chunk fields" in e for e in blind.validate(bad))


def test_leak_scan_finds_model_text(world):
    root, pins = world
    P = build.make(root, pins)["tables"]["reference_input.parquet"].copy()
    desc = "Country P1 raised tariffs on steel imports from Partner P1 by ten percent."
    P.at[1, "text"] = P.at[1, "text"] + " " + desc
    hits = blind.leak_scan(P, {"gemini_mention_description": [desc], "short": ["tariffs"]})
    assert hits["gemini_mention_description"] == [P.at[1, "article_id"]] and hits["short"] == []


def test_blind_input_round_trips_through_its_schema(world):
    root, pins = world
    P = build.make(root, pins)["tables"]["reference_input.parquet"]
    t = schema.table(P, contracts.REFERENCE_INPUT)
    assert t.schema.equals(contracts.REFERENCE_INPUT, check_metadata=False)


# ---------------------------------------------------------------- provenance, determinism, immutability


def test_pinned_runs_not_current(world):
    root, pins = world
    # a newer l3 dataset run selected in CURRENT.json must not be read
    A, _, _, ctx = l3_tables()
    other = publish(root, "events/l3_policy/20261012/dataset",
                    {"articles.parquet": A.assign(title="CHANGED TITLE"), "l3_context.parquet": ctx},
                    {"counts": {"gold_overlap": {"dev": 1}}})
    assert json.loads((root / other["dir"] / "CURRENT.json").read_text())["run_id"] == other["run_id"]
    m, new = build.build(root, pins)
    assert new and m["sources"]["l3_dataset"]["run_id"] == pins["l3_dataset"]["run_id"]
    P = pd.read_parquet(build.out_dir(root) / "runs" / m["run_id"] / "reference_input.parquet")
    assert "CHANGED TITLE" not in set(P["title"])
    assert all(m["sources"][k]["manifest_sha256"] == pins[k]["manifest_sha256"] for k in pins)


def test_changed_source_manifest_is_refused(world):
    root, pins = world
    bad = {k: dict(v) for k, v in pins.items()}
    bad["gold_dataset"]["manifest_sha256"] = "0" * 64
    with pytest.raises(SystemExit, match="not the pinned one"):
        build.make(root, bad)
    gone = {k: dict(v) for k, v in pins.items()}
    gone["gold_fulltext"]["run_id"] = "20990101T000000000000Z-000000"
    with pytest.raises(SystemExit, match="missing"):
        build.make(root, gone)


def test_manifest_determinism_and_immutability(world, tmp_path_factory):
    root, pins = world
    before = {p: runs.sha256(p) for p in root.rglob("*") if p.is_file()}
    m1, new1 = build.build(root, pins)
    m2, new2 = build.build(root, pins)
    assert new1 and not new2 and m1["run_id"] == m2["run_id"]       # same fingerprint: the run is kept
    after = {p: runs.sha256(p) for p in before}
    assert after == before                                         # sources untouched
    v = build.verify(root, sources=pins)
    assert v["checks_passed"] and all(v["rebuild_identical"].values()) and all(v["sources_pinned"].values())
    d = build.out_dir(root) / "runs" / m1["run_id"]
    assert set(m1["outputs"]) == set(build.OUTPUTS) and (d / runs.MANIFEST).exists()
    assert m1["rules"]["event_level_independence"].startswith("NOT guaranteed")
    assert m1["stats"]["partitions"] == {cfg.DEVELOPMENT: 5, cfg.LOCKED: 4, cfg.OUTSIDE: 2}
    # a second, independent build from the same sources gives byte-identical outputs
    other = tmp_path_factory.mktemp("copy")
    for p in before:
        q = other / p.relative_to(root)
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_bytes(p.read_bytes())
    m3, _ = build.build(other, pins)
    assert {k: o["sha256"] for k, o in m3["outputs"].items()} == {k: o["sha256"] for k, o in m1["outputs"].items()}


def test_failed_check_publishes_nothing(world, monkeypatch):
    root, pins = world
    real = build.checks
    monkeypatch.setattr(build, "checks", lambda *a: real(*a) | {"forced_failure": False})
    with pytest.raises(SystemExit, match="forced_failure"):
        build.build(root, pins)
    od = build.out_dir(root)
    assert not (od / "CURRENT.json").exists() and runs.history(od) == []
    assert not (od / "runs").exists() or not any((od / "runs").iterdir())       # no partial folder left


# ---------------------------------------------------------------- pins and contracts


def test_pins_are_complete():
    for name, s in cfg.SOURCES.items():
        assert len(s["manifest_sha256"]) == 64 and s["run_id"] and s["files"], name
    assert cfg.EVAL_DAY_END - cfg.EVAL_DAY_START == pd.Timedelta(days=1)


def test_contracts_document_every_field():
    for sch in (contracts.EVAL_ARTICLES, contracts.DUP_PAIRS, contracts.HISTORICAL, contracts.REFERENCE_INPUT,
                contracts.REFERENCE_ARTICLES, contracts.REFERENCE_MENTIONS, contracts.REFERENCE_CLUSTERS,
                contracts.REFERENCE_RELATIONS, contracts.STUDENT_ASSIGNMENTS, contracts.COST_LEDGER):
        for f in sch:
            assert f.metadata and f.metadata[b"description"], f.name
    assert contracts.RELATIONS == ("SAME_EVENT", "RELATED_EVENT", "SAME_TOPIC", "UNRELATED", "UNCERTAIN")
    assert not set(contracts.REFERENCE_MENTIONS.names) & {"event_mention_id", "canonical_event_id"}
