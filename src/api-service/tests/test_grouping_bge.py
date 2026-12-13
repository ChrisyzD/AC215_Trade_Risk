"""Storylines from event-clustering membership (v2/storylines.py, v2/membership.py): BGE decides the events, the
relation rules link them, every membership is kept, counts are by unique article, and a broken file never replaces a
good one."""

import gzip
import json

import pytest

from trade_risk_api.v2 import membership, storylines


def story(i, title, hour, category="policy", **kw):
    day, h = divmod(hour, 24)
    base = {"id": i, "title": title, "summary": "", "category": category, "source": f"src-{i}", "url": f"u/{i}",
            "stage": "ongoing", "crawl_time": f"2026-10-{12 + day:02d}T{h:02d}:00:00+00:00"}
    if category == "policy":
        base |= {"implementers": ["US"], "affected": ["CN"], "instrument": "import_barrier"}
    return base | kw


def rows_of(assign: dict[str, list[str]], scope="policy") -> list[dict]:
    """Membership rows: story id -> its clusters, primary first."""
    return [{"story_id": s, "scope": scope, "cluster_id": c, "mention_id": f"{s}:{'m' if scope == 'policy' else 'd'}{k:02d}",
             "article_id": f"a-{s}", "mention_index": k, "is_primary": k == 0, "salience_score": 3 - k,
             "description": f"{s} {c}", "modality": "actual", "via": "gkg"}
            for s, cs in assign.items() for k, c in enumerate(cs)]


def write(path, rows, story_ids=()):
    meta = {"schema": "event-membership-v1", "created_at": "2026-12-10T00:00:00+00:00",
            "stories": {"ids_sha256": membership.ids_sha256(story_ids), "n": len(story_ids)},
            "runs": {"policy": {"run_id": "r1", "method": "bge-pretrained", "model_version": "bge-small-test",
                                "complete_window": True, "window": {"days": ["20261012"]}}},
            "guards": {"largest": []}}
    with gzip.open(path, "wt") as fh:
        fh.write(json.dumps({"meta": meta}) + "\n")
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return path


def mem(tmp_path, assign, stories=(), scope="policy", name="m.jsonl.gz"):
    return membership.read(write(tmp_path / name, rows_of(assign, scope), [s["id"] for s in stories]))


# --- events and storylines ----------------------------------------------------------------------------------------

def test_bge_decides_the_event_even_when_the_words_differ(tmp_path):
    S = [story("a", "US weighs duties on Chinese plywood", 0), story("b", "Washington plans levy on panels from China", 1),
         story("c", "Brazil cuts coffee export tax", 2, implementers=["BR"], affected=["ALL"], instrument="export_barrier")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-1"], "b": ["ev-1"], "c": ["ev-2"]}, S))
    assert len(L.events) == 2 and L.of_story["a"] == L.of_story["b"] != L.of_story["c"]
    e = L.events[L.events_of["a"][0]]
    assert e.id == "ev-1" and e.source == "bge" and [m["id"] for m in e.all_members] == ["a", "b"]
    assert L.grouping["method"] == "bge-pretrained" and L.grouping["story_match"]["exact"]
    assert L.grouping["coverage"]["policy"] == {"stories": 3, "assigned": 3, "unassigned": 0, "multi_event": 0, "events": 2}


def test_words_alike_do_not_merge_what_bge_keeps_apart(tmp_path):
    """The rule grouping made one event of these; BGE's two clusters stay two events. The same-stage candidate is
    not a cross-stage link; only the pair-of-countries thread relates them."""
    S = [story("a", "US imposes duties on Chinese plywood imports", 0, stage="proposal"),
         story("b", "US imposes new duties on Chinese plywood imports", 1, stage="proposal")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-1"], "b": ["ev-2"]}, S))
    assert [e.id for e in L.events] == ["ev-1", "ev-2"] and len(L.related) == 1
    assert [e["reports"] for e in L.summary(0)["events"]] == [1, 1]


def test_another_stage_of_the_same_development_is_a_related_event(tmp_path):
    S = [story("a", "US weighs duties on Chinese plywood imports", 0, stage="proposal"),
         story("b", "US weighs new duties on Chinese plywood", 1, stage="proposal"),
         story("c", "US imposes duties on Chinese plywood imports", 50, stage="passed")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-p"], "b": ["ev-p"], "c": ["ev-x"]}, S))
    assert len(L.events) == 2 and len(L.related) == 1 and len(L.lines) == 1
    sm = L.summary(L.of_story["a"])
    assert [e["stage"] for e in sm["events"]] == ["proposal", "passed"] and sm["reports"] == 3
    assert all(e["source"] == "bge" for e in sm["events"])


def test_a_story_without_a_mention_is_its_own_event_and_can_still_join_a_thread(tmp_path):
    def d(i, title, hour, cp="hormuz"):
        return story(i, title, hour, category="disruption", chokepoint=cp, disruption_countries=["IR"])

    S = [d("a", "Tanker struck off Khasab", 0), d("b", "Trump vows retaliation", 1),
         d("r", "Houthi missile near ship", 1, cp="red_sea_bab_el_mandeb")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-1"]}, S, scope="disruption"))
    ub = L.events[L.events_of["b"][0]]
    assert ub.source == "unassigned" and ub.id.startswith("ev-u-") and len(ub.id) == 17
    assert L.of_story["a"] == L.of_story["b"] != L.of_story["r"]          # the chokepoint thread links them
    cov = L.grouping["coverage"]["disruption"]
    assert cov["assigned"] == 1 and cov["unassigned"] == 2 and L.grouping["story_match"]["served_unnamed"] == 2


def test_without_membership_every_story_is_alone_and_the_status_says_so():
    S = [story("a", "US weighs duties on Chinese plywood imports", 0, stage="proposal"),
         story("b", "US weighs new duties on Chinese plywood", 1, stage="proposal")]
    L = storylines.build(S)                                  # the served store: pinned empty in tests
    assert len(L.events) == 2 and all(e.source == "unassigned" for e in L.events)
    assert L.grouping["method"] == "none" and L.grouping["membership"]["status"] == "missing"


# --- several events in one article -----------------------------------------------------------------------------

def test_an_article_in_two_events_keeps_both_and_counts_once(tmp_path):
    """m mentions the deal (primary) and the sanctions waiver (secondary). Both memberships are kept; the shortlist's
    storyline is the primary one; a storyline counts each article once."""
    S = [story("m", "Deal and waiver announced", 0), story("d", "Diesel deal signed", 1),
         story("w", "Waiver for Russian diesel", 2, instrument="sanctions")]
    L = storylines.build(S, mem(tmp_path, {"m": ["ev-deal", "ev-waiver"], "d": ["ev-deal"], "w": ["ev-waiver"]}, S))
    deal, waiver = (L.events[i] for i in L.events_of["m"])
    assert (deal.id, waiver.id) == ("ev-deal", "ev-waiver") and "m" in deal.primary_ids and "m" not in waiver.primary_ids
    assert [x["id"] for x in waiver.all_members] == ["m", "w"]
    assert L.of_story["m"] == L.storylines_of["m"][0] and L.grouping["coverage"]["policy"]["multi_event"] == 1
    for li in set(L.storylines_of["m"]):
        reps = [x["id"] for i in L.lines[li] for x in L.events[i].members]
        assert len(reps) == len(set(reps))                   # what consumers concatenate holds each report once
        assert L.summary(li)["reports"] == len(set(reps))


def test_two_events_of_one_storyline_share_an_article_without_double_counting(tmp_path):
    S = [story("a", "US weighs duties on Chinese plywood imports", 0, stage="proposal"),
         story("m", "US plywood duties: proposal now passed", 40, stage="passed"),
         story("c", "US imposes duties on Chinese plywood imports", 50, stage="passed")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-p"], "m": ["ev-x", "ev-p"], "c": ["ev-x"]}, S))
    li = L.of_story["a"]
    assert L.of_story["c"] == li and set(L.storylines_of["m"]) == {li}
    sm = L.summary(li)
    assert sm["reports"] == 3 and sm["sources_n"] == 3
    assert sorted(e["reports"] for e in sm["events"]) == [2, 2]          # the ladder counts every member
    owner = {x["id"]: L.events[i].id for i in L.lines[li] for x in L.events[i].members}
    assert owner == {"a": "ev-p", "m": "ev-x", "c": "ev-x"}                # m listed once, in its primary event


def test_an_event_stage_comes_from_its_primary_members(tmp_path):
    S = [story("a", "US plywood duties proposed", 0, stage="proposal"),
         story("m", "Plywood duties passed, steel next", 1, stage="passed")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-p"], "m": ["ev-x", "ev-p"]}, S))
    p = next(e for e in L.events if e.id == "ev-p")
    assert p.stage == "proposal" and p.representative["id"] == "a"


# --- the membership file and the store --------------------------------------------------------------------------

def test_a_malformed_file_or_hash_mismatch_is_refused(tmp_path):
    good = write(tmp_path / "m.jsonl.gz", rows_of({"a": ["ev-1"]}))
    with pytest.raises(membership.MembershipError, match="sha256"):
        membership.read(good, expected_sha256="0" * 64)
    bad = tmp_path / "bad.jsonl.gz"
    bad.write_bytes(b"not gzip")
    with pytest.raises(membership.MembershipError):
        membership.read(bad)
    dup = write(tmp_path / "dup.jsonl.gz", rows_of({"a": ["ev-1"]}) * 2)
    with pytest.raises(membership.MembershipError, match="duplicate"):
        membership.read(dup)


def pointer(root, rev, file, sha):
    root.mkdir(exist_ok=True)
    (root / "CURRENT.json").write_text(json.dumps({"schema": "event-grouping-pointer-v1", "revision": rev,
                                                   "exports": {"event-membership-v1": {"file": file, "sha256": sha}}}))


def test_the_store_keeps_the_last_good_version_when_a_new_one_is_broken(tmp_path):
    root = tmp_path / "grouping"
    root.mkdir()
    f1 = write(root / "r1.jsonl.gz", rows_of({"a": ["ev-1"]}))
    pointer(root, "r1", "r1.jsonl.gz", membership._sha256(f1))
    st = membership.Store(path=str(root), check_s=0)
    m, s = st.get({"a"})
    assert m and m.revision == "r1" and s["status"] == "ok" and s["revision"] == "r1"
    pointer(root, "r2", "r1.jsonl.gz", "0" * 64)                          # a published hash that does not match
    m, s = st.get({"a"})
    assert m.revision == "r1" and s["status"] == "stale" and "sha256" in s["error"]
    f3 = write(root / "r3.jsonl.gz", rows_of({"zzz": ["ev-9"]}))         # another feed's stories
    pointer(root, "r3", "r3.jsonl.gz", membership._sha256(f3))
    m, s = st.get({"a"})
    assert m.revision == "r1" and s["status"] == "stale" and "none of the" in s["error"]
    f4 = write(root / "r4.jsonl.gz", rows_of({"a": ["ev-2"]}))
    pointer(root, "r4", "r4.jsonl.gz", membership._sha256(f4))
    m, s = st.get({"a"})
    assert m.revision == "r4" and s["status"] == "ok" and s["error"] is None


def test_the_store_without_any_good_version_serves_none(tmp_path):
    st = membership.Store(path=str(tmp_path / "absent.jsonl.gz"), check_s=0)
    m, s = st.get({"a"})
    assert m is None and s["status"] == "invalid"
    assert membership.Store(path=None).get()[1]["status"] == "missing"


def test_a_pointer_outside_the_root_or_without_the_export_is_refused(tmp_path):
    root = tmp_path / "grouping"
    pointer(root, "r1", "../escape.jsonl.gz", "0" * 64)
    with pytest.raises(membership.MembershipError, match="leaves"):
        membership.resolve(root)
    (root / "CURRENT.json").write_text(json.dumps({"schema": "event-grouping-pointer-v1", "revision": "r2", "exports": {}}))
    with pytest.raises(membership.MembershipError, match="exports no"):
        membership.resolve(root)


def _served_feed(tmp_path, monkeypatch):
    """A feed over the seed stories a and b, with the event membership file it reads (a alone in ev-1)."""
    from trade_risk_api.v2 import live

    S = [story("a", "US weighs duties on Chinese plywood", 0),
         story("b", "Ottawa plans levy on panels", 1, implementers=["CA"], affected=["BR"])]
    seed = tmp_path / "seed.jsonl.gz"
    with gzip.open(seed, "wt") as fh:
        fh.writelines(json.dumps(s) + "\n" for s in S)
    monkeypatch.setenv("API_STORIES_PATH", str(seed))
    monkeypatch.setattr(live.config, "LIVE_DIR", None)
    monkeypatch.setattr(live.config, "LIVE_CHECK_S", 0)
    f = write(tmp_path / "m.jsonl.gz", rows_of({"a": ["ev-1"]}), ["a", "b"])
    membership.STORE.reset()
    membership.STORE.path, membership.STORE.check_s = str(f), 0
    feed = live.Feed()
    st = feed.get()
    assert st.lines.of_story["a"] != st.lines.of_story["b"]
    return feed, f


def _settled(feed):
    """What the feed serves once the build its last check started (if any) is done."""
    st = feed.get()
    if feed._build is not None:
        feed._build.join(10)
    return feed._stories if feed._build is not None else st


def test_the_served_feed_regroups_when_the_membership_changes(tmp_path, monkeypatch):
    feed, f = _served_feed(tmp_path, monkeypatch)
    write(f, rows_of({"a": ["ev-1"], "b": ["ev-1"]}), ["a", "b"])
    st = _settled(feed)
    assert st.lines.of_story["a"] == st.lines.of_story["b"]
    assert st.lines.grouping["membership"]["status"] == "ok"


def test_a_new_membership_is_grouped_off_the_request_path_and_one_that_comes_meanwhile_is_taken_up(tmp_path,
                                                                                                     monkeypatch):
    """The grouping of a new membership never holds a request up: the storylines before are served until it is
    done. A membership published while a build runs is grouped by the next one."""
    import threading

    from trade_risk_api.v2 import live

    feed, f = _served_feed(tmp_path, monkeypatch)
    before = feed.get()
    go, build = threading.Event(), storylines.build

    def slow(rows, m=True):
        go.wait(10)
        return build(rows, m)
    monkeypatch.setattr(storylines, "build", slow)
    monkeypatch.setattr(live.config, "LIVE_SWAP_WAIT_S", 0.05)
    write(f, rows_of({"a": ["ev-1"], "b": ["ev-1"]}), ["a", "b"])
    assert feed.get() is before                                # the build is under way: the stories before
    running = feed._build
    assert running.is_alive()
    write(f, rows_of({"a": ["ev-2"], "b": ["ev-1"]}), ["a", "b"])    # published during that build
    go.set()
    running.join(10)
    st = _settled(feed)
    assert st is not before and st.lines.of_story["a"] != st.lines.of_story["b"]
    assert st.lines.events[st.lines.events_of["a"][0]].id == "ev-2"


def test_a_refused_membership_keeps_the_last_good_grouping(tmp_path, monkeypatch):
    feed, f = _served_feed(tmp_path, monkeypatch)
    write(f, rows_of({"a": ["ev-1"], "b": ["ev-1"]}), ["a", "b"])
    good = _settled(feed)
    assert good.lines.of_story["a"] == good.lines.of_story["b"]
    with gzip.open(f, "wt") as fh:                             # a half-written file
        fh.write("{not json")
    st = _settled(feed)
    assert st.lines.of_story["a"] == st.lines.of_story["b"]    # still the last good membership
    assert st.lines.grouping["membership"]["status"] == "stale"
    assert _settled(feed) is st                                # and nothing is regrouped until it changes again


def test_live_reports_how_the_stories_are_grouped(tmp_path, monkeypatch):
    from trade_risk_api.v2 import live, stories

    S = [story("a", "US weighs duties on Chinese plywood", 0), story("b", "Ottawa levies", 1, implementers=["CA"])]
    membership.STORE.pin(mem(tmp_path, {"a": ["ev-1"]}, S))
    d = live.status(stories.Stories(meta={}, rows=S))
    g = d["grouping"]
    assert g["method"] == "bge-pretrained" and g["status"] == "ok" and g["runs"]["policy"]["run_id"] == "r1"
    assert g["coverage"]["policy"]["assigned"] == 1 and g["coverage"]["policy"]["unassigned"] == 1
    membership.STORE.pin(None)
    assert live.status(stories.Stories(meta={}, rows=S))["grouping"]["status"] == "missing"


# --- the witness gate on links ------------------------------------------------------------------------------------

def _diesel(i, title, hour):
    return story(i, title, hour, implementers=["US"], affected=["RU"], instrument="sanctions", stage="passed")


def test_a_round_up_whose_fields_disagree_with_its_event_links_nothing(tmp_path):
    """The 2026-10-12 case: a markets round-up whose primary mention is the diesel deal carries layer-3 fields about an
    EU-China tariff. It stays in the diesel event, but it does not join the EU-China thread to the diesel storyline."""
    S = [_diesel("d1", "US eases Russia sanctions for diesel", 0), _diesel("d2", "Diesel deal relief for Russia", 1),
         _diesel("d3", "Treasury licence for Russian diesel", 2),
         story("eu", "China and EU agree to cap hybrid car exports", 3, implementers=["EU"], affected=["CN"]),
         story("mkt", "Stocks mixed as oil slips after energy ceasefire", 4, implementers=["EU"], affected=["CN"])]
    m = mem(tmp_path, {"d1": ["ev-diesel"], "d2": ["ev-diesel"], "d3": ["ev-diesel"], "eu": ["ev-eucn"],
                       "mkt": ["ev-diesel"]}, S)
    L = storylines.build(S, m)
    assert L.events[L.events_of["mkt"][0]].id == "ev-diesel"               # membership unchanged
    assert L.of_story["eu"] != L.of_story["d1"] and L.related == []
    assert storylines.witnesses(S, *storylines._events(sorted(S, key=storylines._t), m)) == {"d1", "d2", "d3", "eu"}


def test_a_story_that_agrees_with_its_event_still_links_another_stage(tmp_path):
    S = [story("a", "US weighs duties on Chinese plywood imports", 0, stage="proposal"),
         story("b", "US weighs new duties on Chinese plywood", 1, stage="proposal"),
         story("x", "Plywood dumping probe opened", 2, stage="proposal"),
         story("c", "US imposes duties on Chinese plywood imports", 50, stage="passed")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-p"], "b": ["ev-p"], "x": ["ev-p"], "c": ["ev-x"]}, S))
    assert len(L.related) == 1 and L.of_story["a"] == L.of_story["c"]
    assert L.grouping["relations"].endswith("witness_majority")
