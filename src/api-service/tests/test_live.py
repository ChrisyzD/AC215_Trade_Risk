"""The live feed: the folder the processor writes after each 15-minute batch is served without a restart, and
/v2/live says what each batch changed (storylines started or joined, stage before and after, whether it lands on the
user's lanes). The files here have the processor's format (src/data-processor, live.py and stories.py)."""

import json
import threading
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import live, routes

DAY = "20261123"
PROFILE = {"role": "importer", "home": "US", "origins": ["CN"], "products": [{"label": "steel pipes", "hs": ["7306"]}]}
TEXT = "We import steel pipes from China into the US."


def story(batch: str, i: int, title: str, **kw) -> dict:
    t = datetime.strptime(batch, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    s = {"id": f"{batch}-{i}", "day": batch[:8], "crawl_time": str(t).replace("T", " "), "title": title,
         "source": f"site{i}.com", "url": f"https://site{i}.com/{batch}-{i}", "category": "policy",
         "label": "relevant", "summary": title + ".", "sectors": [], "countries": [], "hs_codes": [], "stage": None,
         "chokepoint": None, "dkey": title.lower(), "implementers": [], "affected": [], "instrument": None,
         "direction": None, "products": None, "effective_date": None, "measure_name": None, "disruption_type": None,
         "disruption_countries": [], "place": None, "available_at": str(t), "text_source": "full_text"} | kw
    s["countries"] = sorted({*s["implementers"], *s["affected"], *s["disruption_countries"]})
    return s | {"card": f"Title: {title}\nKind: {s['category']} ({s['label']})"}


def steel(batch: str, i: int, stage: str, word: str) -> dict:
    """A report of one measure, a US duty on Chinese steel pipes, at a stage."""
    return story(batch, i, f"US {word} anti-dumping duty on steel pipes from China", stage=stage,
                 implementers=["US"], affected=["CN"], instrument="trade_defence", direction="restrictive",
                 products="steel pipes", hs_codes=["7306"], measure_name="Steel pipes anti-dumping duty")


def strike(batch: str, i: int) -> dict:
    return story(batch, i, "Dockworkers strike closes the port of Santos", category="disruption", stage="ongoing",
                 disruption_type="strike", disruption_countries=["BR"], place="Port of Santos")


class Folder:
    """What the processor's live path leaves on disk, one batch at a time."""

    def __init__(self, root):
        self.root, self.rows = root, []
        (root / "stories").mkdir(parents=True)

    def batch(self, ts: str, new: list[dict], updated: tuple = (), finished: str | None = None) -> dict:
        self.rows += new
        day = [r for r in self.rows if r["day"] == ts[:8]]
        (self.root / "stories" / f"{ts[:8]}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in day))
        t = datetime.strptime(ts, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        rec = {"batch": ts, "day": ts[:8], "partial": True, "started_at": t.isoformat(),
               "finished_at": finished or t.replace(minute=t.minute + 4).isoformat(), "seconds": 8.5,
               "in_batch": {"collected": 1200, "layer1": 110, "layer2": 14, "stories": len(new)},
               "day_so_far": {"layer1": 110, "layer2": 14, "stories": len(day), "unjudged": 0},
               "new": [r["id"] for r in new], "updated": list(updated), "calls": {}, "usd": 0.05}
        with (self.root / "batches.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        (self.root / "LATEST.json").write_text(json.dumps(rec))
        return rec


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LIVE_DIR", str(tmp_path / "live"))
    monkeypatch.setattr(config, "LIVE_CHECK_S", 0.0)
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", None)
    routes.feed.reset()
    yield Folder(tmp_path / "live")
    routes.feed.reset()


@pytest.fixture(scope="module")
def api() -> TestClient:
    return TestClient(create_app())


def test_without_a_live_folder_the_export_is_served(api, monkeypatch):
    monkeypatch.setattr(config, "LIVE_DIR", None)
    routes.feed.reset()
    d = api.get("/v2/live").json()
    assert d["source"] == "seed" and d["latest"] is None and d["batches"] == [] and d["stories"] > 900
    assert api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()["source"] == "seed"
    routes.feed.reset()


def test_an_empty_live_folder_falls_back_to_the_export(api, folder):
    assert api.get("/v2/live").json()["source"] == "seed"


def test_a_new_batch_is_served_without_a_restart(api, folder):
    folder.batch(DAY + "000000", [steel(DAY + "000000", 0, "proposal", "proposes")])
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()
    assert d["source"] == "live" and d["stories"] == 1 and d["days"] == [DAY]
    assert d["as_of"] == "2026-11-23T00:00:00+00:00" and [i["id"] for i in d["items"]] == [DAY + "000000-0"]
    assert routes.story_store().meta["student_system"].startswith("Decide whether this trade event matters")
    folder.batch(DAY + "001500", [strike(DAY + "001500", 0)])
    d = api.post("/v2/stories", json={"profile": PROFILE, "text": TEXT}).json()
    assert d["stories"] == 2 and d["as_of"] == "2026-11-23T00:15:00+00:00"


def test_a_new_batch_does_not_hold_requests_up(api, folder, monkeypatch):
    """2026-12-08: a week of news took the better part of a minute to group into storylines, on the request that
    noticed the batch and with every other request waiting behind it. The page's calls timed out after each batch."""
    folder.batch(DAY + "000000", [steel(DAY + "000000", 0, "proposal", "proposes")])
    assert len(routes.story_store().rows) == 1
    go, read = threading.Event(), live.load

    def slow(seed):
        go.wait(10)
        return read(seed)
    monkeypatch.setattr(live, "load", slow)
    monkeypatch.setattr(config, "LIVE_SWAP_WAIT_S", 0.05)
    folder.batch(DAY + "001500", [strike(DAY + "001500", 0)])
    t = time.monotonic()
    assert len(routes.story_store().rows) == 1 and api.get("/v2/live").json()["stories"] == 1    # the stories before
    assert time.monotonic() - t < 5
    build = routes.feed._build
    go.set()
    build.join(10)
    st = routes.story_store()
    assert len(st.rows) == 2 and st._lines is not None       # served once ready, storylines already grouped


def test_a_feed_that_cannot_be_read_keeps_what_is_served_and_is_read_again(api, folder):
    folder.batch(DAY + "000000", [steel(DAY + "000000", 0, "proposal", "proposes")])
    assert len(routes.story_store().rows) == 1
    (folder.root / "stories" / f"{DAY}.jsonl").write_text("{not json")
    (folder.root / "LATEST.json").write_text("{}")
    routes.story_store()
    routes.feed._build.join(10)
    assert len(routes.story_store().rows) == 1               # what was served stays
    routes.feed._build.join(10)
    folder.batch(DAY + "001500", [strike(DAY + "001500", 0)])        # the processor's next run writes the day whole
    routes.story_store()
    routes.feed._build.join(10)
    assert len(routes.story_store().rows) == 2


def test_a_pod_is_ready_once_its_first_feed_is_read_and_grouped(api, folder, monkeypatch):
    """2026-12-12: a new pod on the cluster read and grouped its first week of news when the first request came, about
    a minute, and the web app's proxy gave up after 60 seconds (504; the deploy's integration test failed on it).
    /ready starts that as the pod starts and says ready once it is done, so no request is sent before."""
    folder.batch(DAY + "000000", [steel(DAY + "000000", 0, "proposal", "proposes")])
    go, build = threading.Event(), live.stories.storylines.build

    def slow(rows):
        go.wait(10)
        return build(rows)
    monkeypatch.setattr(live.stories.storylines, "build", slow)
    r = api.get("/ready")
    assert r.status_code == 503 and r.json() == {"status": "warming"}
    warm = routes.feed._warm
    assert api.get("/ready").status_code == 503 and routes.feed._warm is warm        # one warm-up, not one per probe
    go.set()
    warm.join(10)
    assert api.get("/ready").json() == {"status": "ready"}
    st = routes.story_store()
    assert st.meta["source"] == "live" and st._lines is not None                      # the first request waits for none


def test_a_warm_up_that_fails_is_tried_again(api, folder, monkeypatch):
    folder.batch(DAY + "000000", [steel(DAY + "000000", 0, "proposal", "proposes")])
    status = live.status

    def fails(*a, **kw):
        raise OSError("the bucket is not mounted yet")
    monkeypatch.setattr(live, "status", fails)
    assert api.get("/ready").status_code == 503
    routes.feed._warm.join(10)
    assert api.get("/ready").status_code == 503                                       # not ready; started again
    routes.feed._warm.join(10)
    monkeypatch.setattr(live, "status", status)
    assert api.get("/ready").status_code == 503
    routes.feed._warm.join(10)
    assert api.get("/ready").status_code == 200


def test_the_folder_is_looked_at_every_few_seconds_not_per_request(api, folder, monkeypatch):
    folder.batch(DAY + "000000", [steel(DAY + "000000", 0, "proposal", "proposes")])
    assert len(routes.story_store().rows) == 1
    monkeypatch.setattr(config, "LIVE_CHECK_S", 3600.0)
    folder.batch(DAY + "001500", [strike(DAY + "001500", 0)])
    assert len(routes.story_store().rows) == 1               # not looked at yet
    monkeypatch.setattr(config, "LIVE_CHECK_S", 0.0)
    assert len(routes.story_store().rows) == 2


def test_a_story_seen_on_two_days_is_served_once_and_old_days_drop_out(api, folder, monkeypatch):
    a = steel("20261122234500", 0, "proposal", "proposes")
    folder.batch("20261122234500", [a])
    folder.batch(DAY + "000000", [steel(DAY + "000000", 3, "proposal", "proposes"), strike(DAY + "000000", 1)])
    rows = routes.story_store().rows
    assert [r["id"] for r in rows] == ["20261122234500-0", DAY + "000000-1"]   # the earlier copy of the same story
    monkeypatch.setattr(config, "LIVE_DAYS", 1)
    routes.feed.reset()
    assert [r["day"] for r in routes.story_store().rows] == [DAY, DAY]


def test_what_each_batch_changed(api, folder):
    b1, b2, b3 = DAY + "000000", DAY + "001500", DAY + "003000"
    folder.batch(b1, [steel(b1, 0, "proposal", "proposes"), steel(b1, 1, "proposal", "weighs"), strike(b1, 2)])
    folder.batch(b2, [])
    folder.batch(b3, [steel(b3, 0, "passed", "approves"), steel(b3, 1, "passed", "adopts")])
    now = datetime(2026, 11, 23, 0, 40, tzinfo=UTC)
    d = live.status(routes.story_store(), routes._user(routes.ProfileIn(**PROFILE), TEXT), 8, now)
    assert d["source"] == "live" and d["stories"] == 5 and d["storylines"] == 2
    assert d["latest"] | {} == {"batch": "2026-11-23T00:30:00+00:00", "finished_at": "2026-11-23T00:34:00+00:00",
                                "age_seconds": 600, "delay_seconds": 240, "run_seconds": 8.5,
                                "in_batch": {"collected": 1200, "layer1": 110, "layer2": 14, "stories": 2},
                                "day_so_far": {"layer1": 110, "layer2": 14, "stories": 5, "unjudged": 0}}
    assert [b["batch"][11:16] for b in d["batches"]] == ["00:30", "00:15", "00:00"]     # newest first
    third, second, first = d["batches"]
    assert second["new_stories"] == 0 and second["storylines"] == []
    assert first["new_stories"] == 3 and first["for_you"] == 1 and first["stage_changes"] == 0
    mine, other = first["storylines"]                        # the one on the user's lane comes first
    assert mine["started"] and mine["reports"] == 2 and mine["stage_before"] is None and mine["stage"] == "proposal"
    assert mine["for_you"]["lane"]["good"] == "steel pipes" and mine["for_you"]["relevance"] == "direct"
    assert "odds" not in mine                                 # the one-week odds are gone (PLAN.md, step 7)
    assert other["started"] and other["for_you"] is None and other["stage"] is None
    assert [x["title"] for x in other["new"]] == ["Dockworkers strike closes the port of Santos"]
    assert third["for_you"] == 1 and third["stage_changes"] == 1
    (line,) = third["storylines"]                            # the two new reports joined the same storyline
    assert line["storyline"] == mine["storyline"]
    assert not line["started"] and line["reports"] == 4 and line["reports_before"] == 2
    assert line["stage_before"] == "proposal" and line["stage"] == "passed"
    assert {x["id"] for x in line["new"]} == {b3 + "-0", b3 + "-1"}

    web = api.get("/v2/live", params={"batches": 1}).json()  # without a user: the same batches, nothing marked
    assert len(web["batches"]) == 1 and web["batches"][0]["for_you"] == 0
    assert api.post("/v2/live", json={"profile": PROFILE, "text": TEXT, "batches": 3}).json()["batches"][2]["for_you"] == 1


def test_a_story_is_listed_under_the_batch_it_was_seen_in(api, folder):
    """A run that starts with two batches on disk reports both batches' stories; so does a run that gets an answer
    the model failed to give a batch earlier."""
    b1, b2, b3 = DAY + "000000", DAY + "001500", DAY + "003000"
    folder.batch(b2, [steel(b1, 0, "proposal", "proposes"), strike(b2, 0)])       # the first run: b1 has no entry
    d = api.get("/v2/live").json()
    (only,) = d["batches"]
    assert only["new_stories"] == 1 and [x["new"][0]["id"] for x in only["storylines"]] == [b2 + "-0"]
    assert d["stories"] == 2                                                       # both are served all the same
    late = story(b2, 5, "EU opens a safeguard probe on aluminium", implementers=["EU"], stage="proposal")
    folder.batch(b3, [late])                                                       # answered one run late
    newest, earlier = api.get("/v2/live").json()["batches"]
    assert newest["new_stories"] == 0 and newest["storylines"] == []
    assert earlier["new_stories"] == 2 and {x["new"][0]["id"] for x in earlier["storylines"]} == {b2 + "-0", b2 + "-5"}


def test_a_batch_run_twice_is_one_entry(api, folder):
    b = DAY + "000000"
    folder.batch(b, [strike(b, 0)])
    folder.batch(b, [], updated=(b + "-0",))                 # the page loaded on the second run: the card changed
    (only,) = live.batches(8)
    assert only["new"] == [b + "-0"] and only["updated"] == [b + "-0"]
    d = api.get("/v2/live").json()
    assert d["batches"][0]["new_stories"] == 1 and d["batches"][0]["updated_stories"] == 1
