"""Event dataset (event_data): joins, flags, split units, checks and the immutable run, on a synthetic gold directory;
and the committed gold files, when present."""

import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

from trade_risk_event_extractor import runs
from trade_risk_event_extractor import build, config, schema

W1, W2 = config.WEEKS


def _article(gid_, week, i, title, gid=None):
    ts = pd.Timestamp(week, tz="UTC") + pd.Timedelta(hours=i)
    return {"id": gid_, "stratum": "S", "weight": "2.0", "n_copies": "1", "title": title, "source": "site.com",
            "url": f"https://site.com/{gid_}", "crawl_time": str(ts), "gid": gid}


# (gold id, week, title, measure_name, event_id); alt maps "C one"/"D one" together (a conflict) and "E one" under a
# new id only (a rename)
ROWS = [
    ("w0001", W1, "Country A raises steel tariffs to 50 percent", "A steel tariffs", "ev_a"),
    ("g0001", W2, "Country A steel tariffs take effect next week", "A steel tariffs", "ev_a"),
    ("g0002", W2, "Steelmakers react to Country A tariff increase", "A steel tariffs (reactions)", "ev_a"),
    ("g0003", W2, "Country B bans rice exports amid drought", "B rice export ban", "ev_b"),
    ("g0004", W2, "Tariffs weigh on holiday shopping season", "tariffs general", "generic_x"),
    ("g0005", W2, "Opinion: what tariffs mean for consumers", "tariffs general", "generic_x"),
    ("g0006", W2, "Country C and D agree tariff cuts on cars", "C one", "ev_c"),
    ("g0007", W2, "Summit between C and D leaders ends with deal", "D one", "ev_d"),
    ("g0008", W2, "Country E opens anti-dumping probe into glass", "E one", "ev_e"),
    ("g0009", W2, "Port strike halts container traffic in city F", "F strike", "ev_f"),
    ("g0010", W2, "Port strike halts container traffic in city F today", "G other", "ev_g"),
    ("g0011", W2, "Leader H visits city J to push for open trade", "H visit", "ev_h"),       # Jaccard 0.54 with
    ("g0012", W2, "Leader H heads to city J pushing for free trade", "J trade", "ev_j"),     # g0011: a paraphrase
]


def write_gold(d, rows=ROWS, extra_weeks=None):
    d.mkdir(parents=True, exist_ok=True)
    arts = {W1: [], W2: []}
    for i, (gid_, week, title, _, _) in enumerate(rows):
        arts[week].append(_article(gid_, week, i, title, gid=f"{week}000000-{i}" if week == W2 else None))
    for week, a in (extra_weeks or {}).items():
        arts[week] += a
    pd.DataFrame(arts[W1]).drop(columns="gid").to_csv(d / config.week_file(W1), index=False)
    pd.DataFrame(arts[W2]).to_csv(d / config.week_file(W2), index=False)
    labels = [{"id": g, "impact": "direct", "evidence": "signal", "measure_name": m, "confidence": "high",
               "note": "n"} for g, _, _, m, _ in rows]
    (d / config.LABELS).write_text("\n".join(json.dumps(r) for r in labels) + "\n")
    emap = {m: e for _, _, _, m, e in rows}
    (d / config.EVENT_MAP).write_text("\n".join(json.dumps({"measure_name": m, "event_id": e, "event_title": e.upper()})
                                                for m, e in emap.items()) + "\n")
    alt = [("C one", "cd_deal"), ("D one", "cd_deal"), ("E one", "e_glass_probe"), ("A steel tariffs", "ev_a")]
    (d / config.ALT_EVENT_MAP).write_text("\n".join(json.dumps({"measure_name": m, "event_id": e, "event_title": e})
                                                    for m, e in alt) + "\n")
    (d / config.GUIDELINE).write_text("# guideline\n")
    return d


@pytest.fixture
def gold(tmp_path):
    return write_gold(tmp_path / "gold")


def hard(checks):
    return {k: v for k, v in checks.items() if k not in build.SOFT_CHECKS}


def test_joins_flags_and_units(gold):
    T = build.make(gold)
    A, W, S = T["articles"], T["weak_labels"], T["splits"]
    assert len(A) == len(ROWS) and A["article_id"].is_unique
    assert all(hard(T["checks"]).values())
    by = A.set_index("source_record_id")
    assert by.loc["w0001", "gkg_record_id"] is None or pd.isna(by.loc["w0001", "gkg_record_id"])
    assert by.loc["g0001", "gkg_record_id"] == f"{W2}000000-1"
    ev = W.set_index("weak_event_id")
    assert set(W.loc[W["map_conflict"], "weak_event_id"]) == {"ev_c", "ev_d"}      # grouped together in alt
    assert not ev.loc["ev_e", "map_conflict"]                                        # a rename is not a conflict
    assert (W.loc[W["weak_event_id"] == "generic_x", "event_kind"] == "generic_topic").all()
    split = S.set_index(W["weak_event_id"])["split"]
    assert set(split[["generic_x", "ev_c", "ev_d"]]) == {config.QUARANTINE}
    assert ev.loc["ev_a", "event_n_articles"].tolist() == [3, 3, 3]
    assert ev.loc["ev_a", "event_n_measure_names"].tolist() == [2, 2, 2]
    # the near-duplicate titles of two different events form one unit, so they land in one partition
    f, g = S[W["weak_event_id"] == "ev_f"].iloc[0], S[W["weak_event_id"] == "ev_g"].iloc[0]
    assert f["split_unit"] == g["split_unit"] and f["near_dup_group"] == g["near_dup_group"]
    assert f["unit_n_events"] == 2 and f["split"] == g["split"]
    assert T["stats"]["near_dup_pairs_across_events"] == 1
    # a paraphrase below the near-duplicate threshold still joins the unit, but not the near-duplicate group
    h, j = S[W["weak_event_id"] == "ev_h"].iloc[0], S[W["weak_event_id"] == "ev_j"].iloc[0]
    assert h["split_unit"] == j["split_unit"] and h["split"] == j["split"]
    assert h["near_dup_group"] != j["near_dup_group"]
    assert T["stats"]["unit_link_pairs_across_events"] == 1 and T["stats"]["units_with_several_events"] == 2
    # nothing is inferred into the source table
    assert A["text"].isna().all() and A["pub_time"].isna().all() and A["locations"].isna().all()
    assert (A["extraction_status"] == "not_attempted").all() and (A["gkg_join_status"] == "not_joined").all()
    for name, sch in (("articles", schema.ARTICLES), ("weak_labels", schema.WEAK_LABELS), ("splits", schema.SPLITS)):
        assert schema.table(T[name], sch).schema.equals(sch)


def test_pilot_and_review_read_only_dev_and_quarantine(gold):
    T = build.make(gold)
    S = T["splits"]
    assert set(S.loc[S["in_pilot"], "split"]) <= {"dev", config.QUARANTINE}
    assert set(T["event_review"]["split"]) <= set(config.READABLE)
    assert (T["pilot_review"]["article_id"].isin(S.loc[S["in_pilot"], "article_id"])).all()


def test_rebuild_is_deterministic(gold):
    a, b = build.make(gold), build.make(gold)
    for k in ("articles", "weak_labels", "splits", "event_review", "pilot_review"):
        pd.testing.assert_frame_equal(a[k], b[k])


def test_many_events_split_whole_and_balanced(tmp_path):
    rows = list(ROWS)
    words = [f"w{k}" for k in range(600)]
    for i in range(60):                                     # 60 singleton events with titles sharing no word
        rows.append((f"g{100 + i:04d}", W2, " ".join(words[i * 6:(i + 1) * 6]), f"m{i}", f"single_{i}"))
    T = build.make(write_gold(tmp_path / "gold", rows))
    S, W = T["splits"], T["weak_labels"]
    assert all(hard(T["checks"]).values())
    assert S.groupby(W["weak_event_id"])["split"].nunique().max() == 1
    singles = S[(S["size_bucket"] == "1") & (S["split"] != config.QUARANTINE)]      # 60 + ev_b + ev_e
    assert len(singles) == 62
    assert singles["split"].value_counts().to_dict() == {"teacher_train": 28, "dev": 13, "heldout_eval": 12,
                                                         "human_annotation": 9}


def test_largest_bucket_balanced_on_articles():
    U = pd.DataFrame({"n_articles": [228, 129, 87, 52, 37], "size_bucket": "21+", "reason": "assigned",
                      "order": list("abcde")}, index=list("ABCDE"))
    s = build.assign_splits(U)
    assert s["A"] == "teacher_train"                       # the biggest event goes where most articles are wanted
    assert s.nunique() >= 3                                # not every big event in one partition
    assert build.largest_remainder(7, np.array([0.2, 0.45, 0.2, 0.15])).sum() == 7


@pytest.mark.parametrize("breakage, message", [
    ("measure", "not in event_map"),
    ("label_id", "in no gold week file"),
    ("dup_id", "gold ids repeated"),
])
def test_refuses_inputs_that_do_not_join(tmp_path, breakage, message):
    d = write_gold(tmp_path / "gold")
    if breakage == "measure":
        with (d / config.LABELS).open("a") as f:
            f.write(json.dumps({"id": "g0001x", "impact": "none", "evidence": "signal", "measure_name": "unmapped",
                                "confidence": "low", "note": ""}) + "\n")
        G = pd.read_csv(d / config.week_file(W2))
        pd.concat([G, pd.DataFrame([_article("g0001x", W2, 30, "Unmapped story", gid="x")])]).to_csv(
            d / config.week_file(W2), index=False)
    elif breakage == "label_id":
        with (d / config.LABELS).open("a") as f:
            f.write(json.dumps({"id": "g9999", "impact": "none", "evidence": "signal",
                                "measure_name": "B rice export ban", "confidence": "low", "note": ""}) + "\n")
    else:
        write_gold(d, extra_weeks={W1: [_article("g0003", W1, 40, "A copy with a reused id")]})
    with pytest.raises(SystemExit, match=message):
        build.make(d)


def test_build_writes_an_immutable_run_and_keeps_it(gold, tmp_path):
    out = tmp_path / "out"
    m = build.build(gold, out)
    d, cur = runs.current(out)
    assert cur["run_id"] == m["run_id"] and runs.valid(d, cur)
    assert {i["file"] for i in m["inputs"]} == set(config.input_files())
    assert pq.read_schema(d / "articles.parquet").equals(schema.ARTICLES)
    assert pq.read_schema(d / "splits.parquet").equals(schema.SPLITS)
    for name, f in m["files"].items():
        assert runs.sha256(d / name) == f["sha256"]
    assert build.build(gold, out)["run_id"] == m["run_id"]           # same inputs and settings: kept
    with (gold / config.GUIDELINE).open("a") as f:
        f.write("changed\n")
    m2 = build.build(gold, out)
    assert m2["run_id"] != m["run_id"] and runs.history(out) == sorted([m["run_id"], m2["run_id"]])


@pytest.mark.skipif(not (config.GOLD_DIR / config.LABELS).exists(), reason="committed gold files not mounted")
def test_committed_gold_files():
    T = build.make(config.GOLD_DIR)
    s = T["stats"]
    assert (s["articles"], s["events"], s["singleton_events"], s["generic_articles"]) == (1034, 152, 85, 89)
    assert s["near_dup_pairs_across_events"] == 0 and s["missing"]["gkg_record_id"] == 157
    assert all(T["checks"].values())
    assert set(s["pilot"]["reasons"]) == {"multi_article_event", "large_event", "singleton_event",
                                          "similar_title_other_event", "map_conflict", "generic_topic"}
    assert s["unit_link_pairs_across_events"] > 0 and s["units_with_several_events"] == 2
