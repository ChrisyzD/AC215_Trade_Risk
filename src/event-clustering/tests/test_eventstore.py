"""Persistent events: stable ids across rolling snapshots, historical members, lifecycle, retention, publication."""

import json

import numpy as np
import pytest
from test_grouping import DAY, _pub, snap  # noqa: F401  fixture used by name
from test_production_job import setup  # noqa: F401  fixture used by name

from trade_risk_event_clustering import eventstore as es
from trade_risk_event_clustering import grouping, io


def unit(*v):
    v = np.array(v, dtype="float32")
    return v / np.linalg.norm(v)


def mem(i, day="20261012", **kw):
    return {"mention_id": f"m{i}", "story_id": f"s{i}", "article_id": f"a{i}", "title": f"title {i}", "url": f"http://x/{i}",
            "source": "x.com", "date": day, "crawl_time": f"{day[:4]}-{day[4:6]}-{day[6:]}T{i % 24:02d}:00:00Z",
            "disruption_status": None, "disruption_type": None, "countries": [], **kw}


def cl(cid, ids, vec, day="20261012", **kw):
    return {"cluster_id": cid, "members": [mem(i, day, **kw) for i in ids], "vectors": np.tile(unit(*vec), (len(ids), 1))}


def ids_of(state):
    return {m["mention_id"]: m["event_id"] for m in state["members"].values()}


A, B = (1, 0, 0, 0), (0, 1, 0, 0)


# ---------------------------------------------------------------- identity


def test_event_id_survives_growth_and_a_new_snapshot_cluster_id():
    s1, r1 = es.reconcile(None, [cl("c-day1", [1, 2], A), cl("c-other", [9], B)], "20261012", "policy")
    [eid] = [e for e, ev in s1["events"].items() if ev["founder_mention_id"] == "m1"]
    assert r1["new_events"] == 2 and eid == es.event_id("policy", "m1")
    s2, r2 = es.reconcile(s1, [cl("c-day2-NEW-ID", [1, 2, 3, 4], A, "20261013"), cl("c-o2", [9], B)], "20261013", "policy")
    assert ids_of(s2)["m1"] == ids_of(s2)["m4"] == eid and r2["new_events"] == 0 and r2["matched_by_overlap"] == 2
    assert s2["events"][eid]["snapshot_cluster_id"] == "c-day2-NEW-ID" and s2["events"][eid]["n_mentions_total"] == 4


def test_running_the_same_snapshot_again_changes_nothing():
    clusters = [cl("c1", [1, 2, 3], A), cl("c2", [7, 8], B)]
    s1, _ = es.reconcile(None, clusters, "20261012", "policy")
    s2, r2 = es.reconcile(s1, clusters, "20261012", "policy")
    s3, _ = es.reconcile(s2, clusters, "20261012", "policy")
    assert r2["new_events"] == 0 and r2["moved_mentions"] == 0
    for s in (s2, s3):
        assert s["events"] == s1["events"] and s["members"] == s1["members"]
        assert {k: v.tolist() for k, v in s["vectors"].items()} == {k: v.tolist() for k, v in s1["vectors"].items()}
    assert len(s3["members"]) == 5 and len({m["mention_id"] for m in s3["members"].values()}) == 5


def test_members_that_leave_the_window_stay_as_history():
    s1, _ = es.reconcile(None, [cl("c1", [1, 2], A, "20261012")], "20261012", "policy")
    # eight days later the window holds only the newest mention of the same event
    s2, _ = es.reconcile(s1, [cl("c9", [2, 5], A, "20261020")], "20261020", "policy")
    [eid] = s2["events"]
    assert s2["events"][eid]["n_mentions_total"] == 3 and s2["events"][eid]["n_articles_total"] == 3
    old = s2["members"]["m1"]
    assert old["in_window"] is False and old["snapshot_cluster_id"] is None and old["url"] == "http://x/1"
    assert old["title"] == "title 1" and old["story_id"] == "s1" and old["source"] == "x.com" and old["date"] == "20261012"
    assert s2["members"]["m5"]["in_window"] is True


# ---------------------------------------------------------------- matching without a shared mention


def test_a_new_cluster_continues_a_close_stored_event_but_not_a_distant_or_ambiguous_one():
    s1, _ = es.reconcile(None, [cl("c1", [1, 2], A), cl("c2", [3], B)], "20261012", "policy")
    a_id, b_id = ids_of(s1)["m1"], ids_of(s1)["m3"]
    near = (0.95, 0.1, 0, 0)                                    # cosine about 0.994 to A, far from B
    s2, r2 = es.reconcile(s1, [cl("n1", [20, 21], near, "20261022")], "20261022", "policy")
    assert ids_of(s2)["m20"] == a_id and r2["matched_by_similarity"] == 1 and r2["new_events"] == 0
    far = (0.2, 0.2, 0.9, 0.3)
    s3, r3 = es.reconcile(s1, [cl("n2", [30], far, "20261022")], "20261022", "policy")
    assert ids_of(s3)["m30"] not in (a_id, b_id) and r3["new_events"] == 1 and r3["matched_by_similarity"] == 0
    # two stored events equally close: no clear margin, so a new event and a "continues" link
    t1, _ = es.reconcile(None, [cl("c1", [1], A), cl("c2", [2], unit(0.99, 0.05, 0, 0))], "20261012", "policy")
    t2, r = es.reconcile(t1, [cl("n", [40], (1, 0.02, 0, 0), "20261022")], "20261022", "policy")
    new = ids_of(t2)["m40"]
    assert new not in (ids_of(t1)["m1"], ids_of(t1)["m2"]) and r["ambiguous_matches"] >= 1
    assert {x["type"] for x in t2["events"][new]["related"]} >= {"continues"}


def test_identity_fields_block_a_similar_but_incompatible_disruption_event():
    kw = {"disruption_status": "ongoing", "disruption_type": "strike"}
    s1, _ = es.reconcile(None, [cl("c1", [1], A, countries=["EG"], **kw)], "20261012", "disruption")
    same, _ = es.reconcile(s1, [cl("n", [5], A, "20261022", countries=["EG", "US"], **kw)], "20261022", "disruption")
    other, _ = es.reconcile(s1, [cl("n", [5], A, "20261022", countries=["PA"], **kw)], "20261022", "disruption")
    assert ids_of(same)["m5"] == ids_of(s1)["m1"] and ids_of(other)["m5"] != ids_of(s1)["m1"]


# ---------------------------------------------------------------- split and merge: minimal, recorded, no duplicates


def test_split_and_merge_keep_the_best_match_and_link_the_rest():
    s1, _ = es.reconcile(None, [cl("c1", [1, 2, 3, 4], A)], "20261012", "policy")
    first = ids_of(s1)["m1"]
    s2, r2 = es.reconcile(s1, [cl("x", [1, 2, 3], A, "20261013"), cl("y", [4, 5], B, "20261013")], "20261013", "policy")
    other = ids_of(s2)["m4"]
    assert ids_of(s2)["m1"] == first and other != first and r2["splits"] == 1 and r2["moved_mentions"] == 1
    assert {"event_id": first, "type": "split_from"} == {k: v for k, v in s2["events"][other]["related"][0].items() if k != "score"}
    s3, r3 = es.reconcile(s2, [cl("z", [1, 2, 3, 4], A, "20261014")], "20261014", "policy")      # m5 stays with the other
    assert r3["merge_candidates"] == 1 and len(s3["events"]) == 2 and ids_of(s3)["m4"] == first and ids_of(s3)["m5"] == other
    assert r3["conflicts"][0]["type"] == "merge_candidate"
    s4, r4 = es.reconcile(s2, [cl("z", [1, 2, 3, 4, 5], A, "20261014")], "20261014", "policy")   # everything of it moved
    assert list(s4["events"]) == [first] and r4["absorbed_events"] == 1 and {c["type"] for c in r4["conflicts"]} >= {"absorbed"}
    for st in (s3, s4):
        assert len(st["members"]) == 5 and all(m["event_id"] in st["events"] for m in st["members"].values())


# ---------------------------------------------------------------- lifecycle and retention


def _disruption(statuses, as_of="20261012", day="20261012"):
    ids = list(range(1, len(statuses) + 1))
    c = {"cluster_id": "c", "members": [mem(i, day, disruption_status=s) for i, s in zip(ids, statuses)],
         "vectors": np.tile(unit(*A), (len(ids), 1))}
    return es.reconcile(None, [c], as_of, "disruption")


def test_disruption_is_resolved_only_with_explicit_and_consistent_end_evidence():
    assert _disruption(["ongoing"] * 3)[0]["events"].popitem()[1]["lifecycle"] == "ongoing"
    assert _disruption(["unknown", "unknown"])[0]["events"].popitem()[1]["lifecycle"] == "unknown"
    assert _disruption(["ongoing", "ongoing", "resolved"])[0]["events"].popitem()[1]["lifecycle"] == "ongoing"   # one report
    e = _disruption(["ongoing", "resolved", "resolved"])[0]["events"].popitem()[1]
    assert e["lifecycle"] == "resolved" and e["status"] == "closed" and e["resolved_at"] and e["lifecycle_basis"] == "disruption_status"
    assert _disruption(["resolved"])[0]["events"].popitem()[1]["lifecycle"] == "resolved"


def test_a_recent_resolved_then_ongoing_conflict_is_unknown_not_resolved():
    """A chained cluster (the Hormuz case) reports over and ongoing again; its last three statuses alone said resolved."""
    for seq in (["resolved", "ongoing", "resolved"], ["ongoing", "resolved", "ongoing", "ongoing", "resolved", "resolved"]):
        e = _disruption(seq)[0]["events"].popitem()[1]
        assert e["lifecycle"] == "unknown" and e["status"] == "active" and e["resolved_at"] is None
        assert e["lifecycle_basis"] == "conflicting_status"
    # a flip older than the five most recent statuses does not count; ongoing -> resolved is a normal ending
    e = _disruption(["resolved", "ongoing"] + ["resolved"] * 5)[0]["events"].popitem()[1]
    assert e["lifecycle"] == "resolved"


def test_policy_without_end_evidence_stays_unknown_and_quiet_is_not_resolved():
    s, _ = es.reconcile(None, [cl("c", [1, 2], A, "20261001")], "20261012", "policy")
    [e] = s["events"].values()
    assert e["lifecycle"] == "unknown" and e["resolved_at"] is None and e["activity"] == "quiet" and e["status"] == "dormant"
    d, _ = _disruption(["ongoing", "ongoing"], as_of="20261030", day="20261012")
    [e] = d["events"].values()
    assert e["activity"] == "quiet" and e["lifecycle"] == "ongoing" and e["status"] == "dormant" and "evt" in e["event_id"]
    # still matchable, and nothing was dropped after months of silence
    again, _ = es.reconcile(d, [], "20261231", "disruption")
    assert list(again["events"]) == list(d["events"])


def test_resolved_events_are_kept_30_days_then_removed():
    s, _ = _disruption(["resolved", "resolved"], as_of="20261012")
    [(eid, e)] = s["events"].items()
    at = e["resolved_at"]
    kept, r = es.reconcile(s, [], "20261111", "disruption")           # 30 days after: kept
    assert eid in kept["events"] and kept["events"][eid]["resolved_at"] == at and not r["removed_resolved"]
    gone, r = es.reconcile(s, [], "20261112", "disruption")           # 31 days: removed, with its members and vector
    assert not gone["events"] and not gone["members"] and not gone["vectors"] and r["removed_resolved"] == 1
    # a new report that says ongoing reopens it
    again, r = es.reconcile(s, [{"cluster_id": "n", "members": [mem(1, "20261013", disruption_status="ongoing"),
                                                              mem(2, "20261013", disruption_status="ongoing"),
                                                              mem(3, "20261013", disruption_status="ongoing")],
                                 "vectors": np.tile(unit(*A), (3, 1))}], "20261013", "disruption")
    assert again["events"][eid]["lifecycle"] == "ongoing" and again["events"][eid]["resolved_at"] is None and r["reopened"] == 1


# ---------------------------------------------------------------- files, publication, rollback


def test_files_round_trip_and_are_deterministic(tmp_path):
    s, _ = es.reconcile(None, [cl("c1", [1, 2], A), cl("c2", [3], B)], "20261012", "policy")
    s2, _ = es.reconcile(s, [cl("c1", [1, 2], A), cl("c2", [3], B)], "20261012", "policy")
    meta = {"schema": es.SCHEMA, "as_of": "20261012"}
    w1, w2 = es.write(tmp_path / "a", {"policy": s}, meta, "t"), es.write(tmp_path / "b", {"policy": s2}, meta, "t")
    assert w1["sha256"] == w2["sha256"] and w1["vectors_sha256"] == w2["vectors_sha256"]
    back = es.read_state(w1["out"], w1["vectors_out"])["policy"]
    assert back["members"].keys() == s["members"].keys() and back["events"].keys() == s["events"].keys()
    again, r = es.reconcile(back, [cl("c1", [1, 2], A), cl("c2", [3], B)], "20261012", "policy")
    assert r["new_events"] == 0 and ids_of(again) == ids_of(s)
    lines = [json.loads(x) for x in __import__("gzip").open(w1["out"], "rt")]
    assert "meta" in lines[0] and {x["kind"] for x in lines[1:]} == {"event", "member"}
    ev = next(x for x in lines if x.get("kind") == "event")
    assert {"event_id", "snapshot_cluster_id", "status", "lifecycle", "first_seen", "last_seen", "n_articles_total",
            "representative", "related"} <= set(ev)


def _store_step(snap, vector_cache):
    r = io.current(snap["out"] / "policy/bge-pretrained")[0].name
    return es.run(snap["data"], snap["grouping"], DAY, {"policy": r}, [], snap["data"] / "work", outputs=snap["out"],
                  vector_cache=vector_cache)


def test_the_store_is_published_with_the_revision_and_survives_a_refused_one(snap, tmp_path):
    res = _store_step(snap, snap["setup"]["vector_cache"])
    exports = {es.SCHEMA: {"path": res["out"], "rows": res["rows"]}, es.VECTORS: {"path": res["vectors_out"]}}
    rev1 = _pub(snap, exports=exports)
    assert set(rev1["exports"]) == {es.SCHEMA, es.VECTORS} and res["base_revision"] is None
    state, base = es.read_prior(snap["grouping"])
    [eid] = state["policy"]["events"]
    assert base == rev1["revision"] and eid == es.event_id("policy", f"{'a' * 16}:m00")
    # a later revision published WITHOUT the store (the step was refused): the ids are read from the one before
    rev2 = _pub(snap, covers_through_batch=f"{DAY}003000")
    assert es.SCHEMA not in rev2["exports"]
    again = _store_step(snap, snap["setup"]["vector_cache"])
    assert again["base_revision"] == rev1["revision"] and again["scopes"]["policy"]["new_events"] == 0
    assert list(es.read_state(again["out"], again["vectors_out"])["policy"]["events"]) == [eid]
    # a corrupted export is not trusted: the previous good one is used, and with none the store starts empty
    (snap["grouping"] / "revisions" / rev1["revision"] / "event-store-vectors-v1-bad").write_bytes(b"")
    f = snap["grouping"] / rev1["exports"][es.SCHEMA]["file"]
    f.write_bytes(f.read_bytes() + b"x")
    assert es.read_prior(snap["grouping"]) == ({}, None)
    # rollback moves the pointer to a revision that carries its own store files
    f.write_bytes(f.read_bytes()[:-1])
    grouping.rollback(snap["grouping"], rev1["revision"])
    assert es.read_prior(snap["grouping"])[1] == rev1["revision"]
    ptr = grouping.pointer(snap["grouping"])
    assert ptr["exports"][es.SCHEMA]["file"] == rev1["exports"][es.SCHEMA]["file"]


def test_a_run_that_does_not_match_the_requested_day_is_refused(snap, tmp_path):
    r = io.current(snap["out"] / "policy/bge-pretrained")[0].name
    with pytest.raises(es.Refused, match="window ends 20261012, not 20261013"):
        es.run(snap["data"], snap["grouping"], "20261013", {"policy": r}, [], tmp_path / "o", outputs=snap["out"],
               vector_cache=snap["setup"]["vector_cache"])
    with pytest.raises(es.Refused, match="no clustering run"):
        es.run(snap["data"], snap["grouping"], DAY, {"policy": "absent"}, [], tmp_path / "o", outputs=snap["out"])
    assert not (tmp_path / "o").exists()
