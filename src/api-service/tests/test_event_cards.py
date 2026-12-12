"""Event cards (v2/stories.py, unit "event") and storyline summaries (v2/summaries.py): one card per BGE event,
counted by unique article over every membership, the representative apart from the article matched to the reader,
stories without a mention as other news, events mentioned only in passing in the detail, and a summary that is
cached, cites only what it was given and falls back to a timeline."""

import pytest
from fastapi.testclient import TestClient

from trade_risk_api import config, nl
from trade_risk_api.api import create_app
from trade_risk_api.v2 import matching, routes, stories, storylines, summaries

from test_grouping_bge import mem, story

PROFILE = {"role": "importer", "home": "US", "origins": ["CN", "VN"],
           "products": [{"label": "steel pipes", "hs": ["7306"]}]}


def user() -> matching.Profile:
    return routes._user(routes.ProfileIn(**PROFILE), "")


@pytest.fixture
def feed(tmp_path):
    """The seed's stories that touch the profile's lanes, grouped by a membership written for the test:
    a and b in ev-1 (a's primary), c primary in ev-2 and also in ev-1 and ev-3 (ev-3: no primary member), d in no
    event (other news)."""
    seed = routes.story_store()
    # stories on the goods themselves: the route channels are capped in the shortlist
    hit = [s for s in seed.rows if (h := matching.recall(user(), s)) and h.channel not in stories.CHANNEL_CAP]
    assert len(hit) >= 4
    a, b, c, d = (s["id"] for s in hit[:4])
    st = stories.Stories(meta=seed.meta, rows=seed.rows)
    m = mem(tmp_path, {a: ["ev-1"], b: ["ev-1"], c: ["ev-2", "ev-1", "ev-3"]}, seed.rows)
    st._lines = storylines.build(st.rows, m)
    return st, (a, b, c, d)


def cards(d: dict) -> dict[str, dict]:
    return {i["event"]["id"]: i for i in d["items"]}


def test_one_card_per_event_counted_over_every_membership(feed):
    st, (a, b, c, d) = feed
    out = stories.for_user(st, user(), 50, 60, unit="event")
    assert out["unit"] == "event" and out["method"] == "rules"
    by = cards(out)
    assert "ev-1" in by and "ev-2" in by and "ev-3" not in by      # a passing mention makes no card
    e1 = by["ev-1"]
    assert e1["storyline"]["id"] == "ev-1" and e1["storyline"]["storyline_id"].startswith("sl-")
    assert e1["storyline"]["reports"] == 3 and e1["event"]["supporting_n"] == 3
    assert (e1["event"]["primary"], e1["event"]["secondary"]) == (2, 1)
    listed = {e1["storyline"]["lead"]["id"], *(x["id"] for x in e1["similar"])}
    assert listed == {a, b, c} and len(e1["similar"]) == 2           # every member once, the representative apart
    assert next(x for x in e1["similar"] if x["id"] == c)["primary"] is False      # c is in ev-1 in passing
    # the event mentioned only in passing is in the detail of the cards whose reports mention it
    assert [x["event_id"] for x in by["ev-2"]["event"]["also_mentioned"]] == ["ev-3"]
    assert "ev-3" in [x["event_id"] for x in e1["event"]["also_mentioned"]]
    # the story without a mention is other news, with the same shape
    assert d in [s["id"] for s, _, _ in stories.shortlist(user(), st, 10**9, "event", "other")]
    assert d not in [i["id"] for i in out["items"]] and out["others"]
    assert all(o["event"]["source"] == "unassigned" and o["storyline"]["reports"] == 1 for o in out["others"])


def test_the_default_unit_is_event_only_when_a_membership_is_served(feed, monkeypatch):
    monkeypatch.setattr(stories, "UNIT", "event")
    st, _ = feed
    assert stories.for_user(st, user(), 50, 60)["unit"] == "event"
    plain = stories.Stories(meta=st.meta, rows=st.rows)                  # no membership: conftest pins none
    out = stories.for_user(plain, user(), 50, 60)
    assert out["unit"] == "storyline" and out["items"] and "others" not in out


def test_the_storyline_ladder_and_related_events_are_on_the_card(feed):
    st, _ = feed
    by = cards(stories.for_user(st, user(), 50, 60, unit="event"))
    for i in by.values():
        ids = [e["event_id"] for e in i["storyline"]["events"]]
        assert i["event"]["id"] in ids                                    # the card's event is on its storyline
        assert set(i["event"]["related"]) <= set(ids)
        assert all("description" in e for e in i["storyline"]["events"])


def test_the_representative_is_chosen_from_the_event_not_from_the_reader(tmp_path):
    S = [story("a", "Opinion: what duties mean", 0, label="uncertain"),
         story("b", "US imposes duties on Chinese plywood", 1, label="relevant"),
         story("c", "US may weigh more duties", 2, label="relevant")]
    m = mem(tmp_path, {"a": ["ev-1"], "b": ["ev-1"], "c": ["ev-1"]}, S)
    for x in m.by_story["c"]:
        x["modality"] = "hypothetical"
    m.by_story["b"][0]["description"] = "The US imposed duties on Chinese plywood."
    e = storylines.build(S, m).events[0]
    rep, mention = e.lead()
    assert rep["id"] == "b" and mention["mention_id"] == "b:m00"
    assert e.description == "The US imposed duties on Chinese plywood."


def test_the_model_judges_an_event_through_its_matched_article_and_its_representative(feed, monkeypatch):
    st, (a, b, c, d) = feed
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", "projects/p/locations/us/endpoints/1")
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setattr(config, "adc_available", lambda: True)
    asked = []

    def fake(system, msgs):
        asked.extend(msgs)
        return [stories.Judgment(relevance="direct", urgency="high", why="It matters.") for _ in msgs]

    monkeypatch.setattr(stories, "judge", fake)
    out = stories.for_user(st, user(), 50, 60, unit="event")
    assert out["method"] == "tuned" and out["failed"] == 0 and out["others"]
    e1 = cards(out)["ev-1"]
    assert e1["relevance"] == "direct" and e1["id"] == e1["event"]["best_match"]   # the card stays on the matched one
    rep = st.lines.events[st.lines.events_of[a][0]].representative
    assert any(rep["card"] in m for m in asked)


def test_the_route_serves_event_cards_by_default(feed, monkeypatch):
    st, _ = feed
    monkeypatch.setattr(stories, "UNIT", "event")
    monkeypatch.setattr(routes, "story_store", lambda: st)
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    d = TestClient(create_app()).post("/v2/stories", json={"profile": PROFILE, "limit": 50}).json()
    assert d["unit"] == "event" and "others" in d and cards(d)


# --- summaries ------------------------------------------------------------------------------------------------------

@pytest.fixture
def ladder(tmp_path, monkeypatch):
    monkeypatch.setenv("API_SUMMARY_CACHE_DIR", str(tmp_path / "cache"))
    summaries._MEMO.clear()
    S = [story("a", "US weighs duties on Chinese plywood imports", 0, stage="proposal"),
         story("b", "US weighs new duties on Chinese plywood", 1, stage="proposal"),
         story("c", "US imposes duties on Chinese plywood imports", 50, stage="passed")]
    L = storylines.build(S, mem(tmp_path, {"a": ["ev-p"], "b": ["ev-p"], "c": ["ev-x"]}, S))
    assert len(L.lines) == 1
    return L


def test_without_the_model_the_summary_is_a_timeline(ladder, monkeypatch):
    monkeypatch.delenv("API_STORYLINE_SUMMARY_LLM", raising=False)
    monkeypatch.setattr(nl, "_generate", lambda *a: pytest.fail("the model must not be called"))
    out = summaries.for_event(ladder, 0)
    assert out["method"] == "timeline" and out["events"] == 2 and out["linked"] == 1 and len(out["sentences"]) == 2
    assert out["sentences"][0]["text"].startswith("2026-10-12 (proposal)")
    # the representative of a two-report event is its newer report
    assert out["sentences"][0]["cites"][0] == {"kind": "event", "id": "ev-p", "title": "US weighs new duties on Chinese plywood",
                                               "url": "u/b"}


def test_the_model_summary_keeps_cited_sentences_and_is_cached(ladder, monkeypatch):
    monkeypatch.setenv("API_STORYLINE_SUMMARY_LLM", "1")
    calls = []

    def gen(prompt, schema):
        calls.append(prompt)
        assert '"E1"' in prompt and '"A1"' in prompt and "full text" not in prompt
        assert "not by cause" in prompt and '"this_event": true' in prompt
        return schema(sentences=[summaries.Sentence(text="The US proposed duties, then adopted them.", cites=["E1", "E2", "A1"]),
                                 summaries.Sentence(text="An invented claim.", cites=["X9"]),
                                 summaries.Sentence(text="No citation.", cites=[])])

    monkeypatch.setattr(nl, "_generate", gen)
    out = summaries.for_event(ladder, 0)
    assert out["method"] == "llm" and not out["cached"] and len(out["sentences"]) == 1
    assert [c["id"] for c in out["sentences"][0]["cites"]] == ["ev-p", "ev-x", "b"]
    again = summaries.for_event(ladder, 0)
    assert again["cached"] and again["sentences"] == out["sentences"] and len(calls) == 1
    summaries._MEMO.clear()                                            # a restart reads the cache file
    assert summaries.for_event(ladder, 0)["cached"] and len(calls) == 1


def test_a_failed_model_call_falls_back_and_is_not_cached(ladder, monkeypatch):
    monkeypatch.setenv("API_STORYLINE_SUMMARY_LLM", "1")

    def boom(prompt, schema):
        raise RuntimeError("quota")

    monkeypatch.setattr(nl, "_generate", boom)
    assert summaries.for_event(ladder, 0)["method"] == "timeline"
    assert not list((summaries.cache_dir()).glob("*.json"))


def test_the_summary_route(ladder, monkeypatch):
    monkeypatch.delenv("API_STORYLINE_SUMMARY_LLM", raising=False)
    st = stories.Stories(meta={}, rows=[m for e in ladder.events for m in e.all_members])
    st._lines = ladder
    monkeypatch.setattr(routes, "story_store", lambda: st)
    api = TestClient(create_app())
    assert api.get("/v2/events/ev-p/summary").json()["method"] == "timeline"
    assert api.get("/v2/events/ev-nope/summary").status_code == 404
    assert api.get("/v2/events/nope/summary").status_code == 422


def test_a_round_up_whose_fields_disagree_with_its_event_does_not_recall_it(tmp_path):
    """A report matched to the reader whose primary mention is another development (its layer-3 fields disagree with
    most of that event's primary members) must not bring that event to the reader; on 2026-10-12 a markets round-up
    brought the US-Russia diesel deal to an EU car importer."""
    seed = routes.story_store()
    p = user()
    x = next(s for s in seed.rows if s["category"] == "policy" and (h := matching.recall(p, s))
             and h.channel not in stories.CHANNEL_CAP and s["id"] in storylines.build(seed.rows, None).witnesses)
    far = [s for s in seed.rows if s["category"] == "policy" and s["id"] != x["id"] and not matching.recall(p, s)
           and not storylines.compatible(x, s)][:3]
    assert len(far) == 3
    st = stories.Stories(meta=seed.meta, rows=seed.rows)
    st._lines = storylines.build(st.rows, mem(tmp_path, {s["id"]: ["ev-far"] for s in far + [x]}, seed.rows))
    assert x["id"] not in st.lines.witnesses
    out = stories.for_user(st, p, 50, 10**6, unit="event")
    assert "ev-far" not in cards(out) and x["id"] not in [i["id"] for i in out["items"] + out["others"]]


# --- persistent events (event-store-v1, Session C) ------------------------------------------------------------------

def _store(path, scope="policy"):
    import gzip
    import json
    rows = [{"meta": {"schema": "event-store-v1", "as_of": "20261012"}},
            {"kind": "event", "event_id": "evt-000000000001", "scope": scope, "snapshot_cluster_id": "ev-1", "status": "active",
             "lifecycle": "unknown", "first_seen": "2026-10-01T00:00:00Z", "n_articles_total": 5,
             "related": [{"event_id": "evt-000000000009", "type": "continues"}]},
            {"kind": "member", "event_id": "evt-000000000001", "story_id": "old-1", "title": "An earlier report", "url": "u/old-1",
             "source": "s", "crawl_time": "2026-10-01T00:00:00Z", "in_window": False, "snapshot_cluster_id": None},
            {"kind": "member", "event_id": "evt-000000000001", "story_id": "a", "in_window": True, "snapshot_cluster_id": "ev-1"}]
    with gzip.open(path, "wt") as fh:
        fh.write("\n".join(json.dumps(r) for r in rows) + "\n")
    return path


def test_a_published_event_store_gives_events_their_persistent_id_lifecycle_and_history(tmp_path):
    import json

    from test_grouping_bge import rows_of, write

    from trade_risk_api.v2 import membership

    root = tmp_path / "grouping"
    root.mkdir()
    S = [story("a", "US weighs duties on Chinese plywood", 0), story("b", "US plans plywood levy", 1),
         story("c", "Brazil cuts coffee export tax", 2, implementers=["BR"], affected=["ALL"], instrument="export_barrier")]
    f = write(root / "m.jsonl.gz", rows_of({"a": ["ev-1"], "b": ["ev-1"], "c": ["ev-2"]}), [s["id"] for s in S])
    g = _store(root / "s.jsonl.gz")

    def point(store_sha):
        (root / "CURRENT.json").write_text(json.dumps({"schema": "event-grouping-pointer-v1", "revision": store_sha[:4], "exports": {
            "event-membership-v1": {"file": "m.jsonl.gz", "sha256": membership._sha256(f)},
            "event-store-v1": {"file": "s.jsonl.gz", "sha256": store_sha}}}))

    point(membership._sha256(g))
    st = membership.Store(path=str(root), check_s=0)
    m, status = st.get({"a"})
    assert status["event_store"]["events"] == 1
    L = storylines.build(S, m)
    e = L.events[L.events_of["a"][0]]
    assert (e.id, e.cluster_id) == ("evt-000000000001", "ev-1")                   # the persistent id, the cluster kept
    assert L.events[L.events_of["c"][0]].id == "ev-2"                             # not in the store: the cluster id
    assert [h["story_id"] for h in e.history] == ["old-1"]
    sl = stories.Stories(meta={}, rows=S)
    sl._lines = L
    card = stories._event_card(sl, L.events_of["a"][0], "a")
    ev = card["event"]
    assert card["storyline"]["id"] == "evt-000000000001" and ev["persistent"] and ev["lifecycle"] == "unknown"
    assert ev["history_n"] == 1 and ev["history"][0]["url"] == "u/old-1"
    assert ev["store_related"] == [{"event_id": "evt-000000000009", "type": "continues"}]
    # a later revision whose store does not match its published hash keeps the last good store
    (root / "m.jsonl.gz").touch()
    point("0" * 64)
    m2, _ = st.get({"a"})
    assert m2.events is m.events


# --- presentation: titles and the event's own neighbourhood --------------------------------------------------------

def test_the_title_is_the_mention_cut_to_its_main_clause():
    t = stories.event_title
    assert t("United States President Donald Trump lifted sanctions on Russian diesel exports.") == \
        "United States President Donald Trump lifted sanctions on Russian diesel exports"
    # just over the limit: whole
    near = "Three tankers struck naval mines north of Oman's Musandam peninsula near the strait, causing explosions and fires."
    assert t(near) == near.rstrip(".")
    # well over: cut where the main clause ends, else at a word
    clause = ("Three tankers struck naval mines north of Oman's Musandam peninsula near the strait, causing explosions, fires "
              "and the evacuation of their crews.")
    assert t(clause) == "Three tankers struck naval mines north of Oman's Musandam peninsula near the strait"
    long = ("The European Commission proposed a regulation to cap imports of hybrid and electric vehicles made in China at "
            "350,000 a year from 2027 onwards under its new safeguard procedure.")
    assert t(long).endswith("…") and len(t(long)) <= stories.TITLE_MAX + 1


def test_cards_that_would_read_the_same_are_told_apart():
    def card(title, day, src):
        return {"storyline": {"topic": title, "first_seen": f"2026-11-{day}T10:00:00+00:00", "lead": {"source": src}},
                "event": {"title": title}}
    items = [card("Tankers hit", "30", "a.com"), card("Tankers hit", "30", "b.com"), card("Tankers hit", "29", "c.com"),
             card("Port closed", "30", "d.com")]
    out = stories._titled({"items": items, "others": []})["items"]
    assert [i["storyline"]["topic"] for i in out] == ["Tankers hit (30 Nov, a.com)", "Tankers hit (30 Nov, b.com)",
                                                      "Tankers hit (29 Nov)", "Port closed"]
    assert all(i["event"]["title"] == i["storyline"]["topic"] for i in out)


def test_an_event_detail_and_summary_read_its_nearest_linked_events_only(tmp_path):
    """A hub linked to seven events shows five: those sharing most articles with it, then the largest, oldest first."""
    S = [story("h", "hub", 0)] + [story(f"x{k}", f"other {k}", 1 + k) for k in range(7)] + [story("y", "y", 20)]
    assign = {"h": ["ev-h"], **{f"x{k}": [f"ev-{k}"] for k in range(7)}, "y": ["ev-6"]}
    L = storylines.build(S, mem(tmp_path, assign, S))
    hub = L.find_event("ev-h")
    L.related = [(min(hub, j), max(hub, j)) for j in range(len(L.events)) if j != hub]     # a hub, as chains make
    near = L.nearest_related(hub, 5)
    # ev-6 is the largest (two articles); then the four closest in time; listed oldest first
    assert [L.events[j].id for j in near] == ["ev-0", "ev-1", "ev-2", "ev-3", "ev-6"]
    rows, _ = summaries.evidence(L, hub)
    assert len(rows) == 6 and sum(r["this_event"] for r in rows) == 1
