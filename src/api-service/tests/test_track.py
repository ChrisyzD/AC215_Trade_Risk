"""The news line's track record (track.py, /v2/track-record/news; step 4 of docs/official-verification/PLAN.md): the
forecasts forecast-live issued and settled, counted once per event, by question and probability range beside their
baselines, and listed with their outcomes and the official documents to check them by."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from test_forecast import DELAYED, GRAHAM_BILL, LATE, RATES
from test_links import DAIRY, GRAHAM, PIPES, POLY, record, report

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import forecast, track

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
GRAHAM_DOC = {"date": "2026-10-17", "title": "Implementing the Lindsey O. Graham Sanctioning Russia and Iran Act of "
              "2026", "url": "https://www.federalregister.gov/d/2026-10-17", "source": "Federal Register",
              "stage": "passed"}


def line(question: str, anchor: str, day: str, due: str, p: float, window: int | None = None, measure: str | None = None,
         title: str | None = None, baselines: dict | None = None, **event) -> dict:
    """A forecast as forecast.freeze writes it."""
    ev = {"anchor": anchor, "kind": question, **event, **({"measure_id": measure} if measure else {"storyline": True})}
    return {"forecast_id": ":".join([day, anchor, question, str(window or "-"), measure or "-"]),
            "issued_at": f"{day[:4]}-{day[4:6]}-{day[6:]}T23:59:00+00:00", "question": question, "window_days": window,
            "due": due, "p": p, "word": forecast.word(p), "model": "base_rates:t", "cell": None, "k": 1, "n": 10,
            "baselines": baselines or {}, "anchor": anchor, "storyline_id": f"sl-{anchor}",
            "snapshot": None if measure else f"{day}/{anchor}", "event": ev,
            "measure": {"measure_id": measure, "title": title} if measure else None, "text": f"{question} text"}


def settled(f: dict, outcome: str, **evidence) -> dict:
    return {"forecast_id": f["forecast_id"], "question": f["question"], "issued_at": f["issued_at"], "due": f["due"],
            "p": f["p"], "baselines": f["baselines"], "outcome": outcome,
            "y": {"happened": 1, "did_not_happen": 0}.get(outcome), "settled_at": "2026-12-02T04:30:00+00:00",
            "evidence": evidence}


POLY_A = line("q2", "a1", "20260901", "2026-11-03T23:59:00+00:00", 0.95, 56, "s232-poly", "Polysilicon (Section 232)",
              {"official_date": 1.0, "instrument_stage_rate": 0.95}, by="2026-10-27T23:59:00+00:00")
POLY_B = {**POLY_A, "forecast_id": POLY_A["forecast_id"].replace(":a1:", ":a2:"), "anchor": "a2",
          "event": {**POLY_A["event"], "anchor": "a2"}}               # the same forecast on another thread
DAIRY_Q2 = line("q2", "a1", "20260901", "2026-12-01T23:59:00+00:00", 0.1, 84, "s338-dairy", "Dairy (Section 338)",
                {"official_date": 0.0, "instrument_stage_rate": 0.1}, by="2026-11-24T23:59:00+00:00")
BILL_30 = line("q1", "b1", "20260901", "2026-10-01T23:59:00+00:00", 0.05, 30, baselines={"instrument_rate": 0.05},
               by="2026-10-01T23:59:00+00:00")
BILL_90 = line("q1", "b1", "20260901", "2026-11-30T23:59:00+00:00", 0.2, 90, baselines={"instrument_rate": 0.2},
               by="2026-11-30T23:59:00+00:00")
BILL_LATER = line("q1", "b1", "20261201", "2026-12-31T23:59:00+00:00", 0.05, 30, baselines={"instrument_rate": 0.05},
                  by="2026-12-31T23:59:00+00:00")
RATE = line("q3_rate", "c1", "20261201", "2027-01-15T23:59:00+00:00", 0.3, baselines={"as_announced": 0.0},
            announced_rate=25.0, announced=None)
SETTLED = [settled(POLY_A, "did_not_happen", measure_id="s232-poly", stage="passed", start="2026-12-04T05:01:00+00:00",
                   by="2026-10-27T23:59:00+00:00"),
           settled(DAIRY_Q2, "void", reason="CBP's messages show the measure applied, but the record holds no start"),
           settled(BILL_30, "happened", measure_id="other-graham", first=GRAHAM_DOC, linked=["other-graham"])]


def write(folder, days: dict[str, list[dict]], done: list[dict], snaps: dict[str, list[dict]] | None = None) -> None:
    (folder / "issued").mkdir(parents=True, exist_ok=True)
    for day, lines in days.items():
        (folder / "issued" / f"{day}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    for day, items in (snaps or {}).items():
        (folder / "issued" / f"{day}.storylines.jsonl").write_text("".join(json.dumps(x) + "\n" for x in items))
    (folder / "settled.jsonl").write_text("".join(json.dumps(x) + "\n" for x in done))


SNAPS = {"20260901": [{"day": "20260901", "anchor": "b1", "storyline_id": "sl-b1", "reports": [
    report(1, "Senate passes the Lindsey Graham bill", measure_name="Graham sanctions bill"),
    report(2, "Graham bill heads to the House", measure_name="Graham sanctions bill"),
    report(3, "What the Russia sanctions bill means for oil")]}]}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FORECAST_DIR", str(tmp_path / "forecasts"))
    monkeypatch.setattr(config, "FORECAST_CHECK_S", 0.0)
    track.LOG.reset()
    yield tmp_path / "forecasts"
    track.LOG.reset()


@pytest.fixture
def book(folder):
    write(folder, {"20260901": [POLY_A, POLY_B, DAIRY_Q2, BILL_30, BILL_90], "20261201": [BILL_LATER, RATE]}, SETTLED,
          SNAPS)
    return track.LOG.get()


DATA = record(POLY, DAIRY, GRAHAM)


def by_q(r: dict) -> dict:
    return {q["question"]: q for q in r["questions"]}


def test_the_same_forecast_on_two_threads_is_counted_once(book):
    poly = [it for it in book.items if it.measure_id == "s232-poly"]
    assert len(poly) == 1 and poly[0].ids == (POLY_A["forecast_id"], POLY_B["forecast_id"])
    q2 = by_q(track.news(book, DATA, NOW))["q2"]
    assert (q2["issued"], q2["threads"], q2["measures"], q2["storylines"]) == (2, 3, 2, 2)


def test_counts_by_question_settled_due_and_not_yet_due(book):
    r = track.news(book, DATA, NOW)
    assert r["source"] == "log" and (r["issued"], r["threads"], r["days"]) == (6, 7, 2)
    assert (r["settled"], r["happened"], r["did_not_happen"], r["void"]) == (3, 1, 1, 1)
    assert (r["due"], r["not_due"], r["next_due"]) == (1, 2, "2026-12-31T23:59:00+00:00")   # the 90-day Q1 is due
    q1 = by_q(r)["q1"]
    assert (q1["issued"], q1["storylines"], q1["happened"], q1["due"], q1["not_due"]) == (3, 1, 1, 1, 1)
    assert [q["question"] for q in r["questions"]] == ["q1", "q2", "q3_date", "q3_rate"]       # all four, always
    assert by_q(r)["q3_date"]["issued"] == 0 and by_q(r)["q3_date"]["forecast"]["brier"] is None
    assert r["models"] == {"base_rates:t": 6} and r["first_issued"].startswith("2026-09-01")


def test_ranges_and_brier_beside_each_baseline(book):
    q2 = by_q(track.news(book, DATA, NOW))["q2"]
    bins = {b["label"]: b for b in q2["forecast"]["bins"]}
    assert (bins["Very likely"]["given"], bins["Very likely"]["scored"], bins["Very likely"]["came_true"]) == (1, 1, 0)
    assert (bins["Unlikely"]["given"], bins["Unlikely"]["scored"], bins["Unlikely"]["pending"]) == (1, 0, 0)   # void
    assert q2["forecast"]["brier"] == pytest.approx(0.9025)
    base = {b["name"]: b for b in q2["baselines"]}
    assert list(base) == ["instrument_stage_rate", "official_date"]
    assert base["official_date"]["brier"] == 1.0 and base["official_date"]["bins"][-1]["scored"] == 1
    assert base["official_date"]["label"] == "Trusting the official date" and base["official_date"]["about"]
    q1 = by_q(track.news(book, DATA, NOW))["q1"]["forecast"]["bins"][0]          # under 10%: one settled, one pending
    assert (q1["given"], q1["pending"], q1["scored"], q1["came_true"], q1["said"]) == (2, 1, 1, 1, 0.05)
    assert [b["label"] for b in q2["forecast"]["bins"]] == ["Very unlikely", "Unlikely", "About even", "Likely",
                                                            "Very likely"]
    assert sum(b["given"] for b in q2["forecast"]["bins"]) == q2["issued"]


def test_the_list_filters_orders_and_cites_the_documents(book):
    r = track.news(book, DATA, NOW, outcome="settled")
    assert [i["forecast_id"] for i in r["items"]] == [DAIRY_Q2["forecast_id"], POLY_A["forecast_id"],
                                                     BILL_30["forecast_id"]]          # most recently due first
    void, poly, bill = r["items"]
    assert void["result"].startswith("Cannot be settled: CBP's messages") and void["y"] is None
    assert poly["result"] == "Not in force by 27 Oct 2026: its start is 4 Dec 2026" and poly["threads"] == 2
    assert poly["title"] == "Polysilicon (Section 232)" and poly["word"] == "Very likely"
    assert [d["date"] for d in poly["documents"]] == ["2026-10-15", "2025-07-14"]        # as the record stood at due
    assert bill["result"] == "First official document on 17 Oct 2026" and bill["documents"] == [GRAHAM_DOC]
    assert bill["title"] == "Graham sanctions bill"         # what the storyline's reports named
    pending = track.news(book, DATA, NOW, outcome="pending")
    assert [i["outcome"] for i in pending["items"]] == ["due", "not_due", "not_due"]       # soonest due first
    assert pending["items"][0]["result"] == "Due 30 Nov 2026; being settled"
    assert pending["items"][1]["result"] == "Due 31 Dec 2026" and pending["items"][1]["documents"] == []
    q1 = track.news(book, DATA, NOW, question="q1", limit=2)        # all of them: settled first, then the next due
    assert q1["total"] == 3 and [i["forecast_id"] for i in q1["items"]] == [BILL_30["forecast_id"],
                                                                           BILL_90["forecast_id"]]
    assert track.news(book, DATA, NOW, outcome="happened")["total"] == 1


@pytest.mark.parametrize(("f", "outcome", "evidence", "text"), [
    (POLY_A, "happened", {"start": "2026-10-20T04:01:00+00:00", "in_force_evidence": "cbp"},
     "In force from 20 Oct 2026, confirmed by CBP"),
    (POLY_A, "did_not_happen", {"stage": "proposal", "by": "2026-10-27T23:59:00+00:00"},
     "Not in force by 27 Oct 2026: still proposed"),
    (BILL_90, "did_not_happen", {"linked": []}, "No official document by 30 Nov 2026"),
    (line("q3_date", "d1", "20260901", "2026-11-01T00:00:00+00:00", 0.6, announced="2026-10-01"), "did_not_happen",
     {"start": "2026-10-01T04:01:00+00:00", "announced": "2026-10-01"},
     "Starts 1 Oct 2026, not later than the announced 1 Oct 2026"),
    (line("q3_date", "d1", "20260901", "2026-11-01T00:00:00+00:00", 0.6, announced="2026-10-01"), "happened",
     {"start": "2026-10-14T04:01:00+00:00", "announced": "2026-10-01"},
     "Starts 14 Oct 2026, later than the announced 1 Oct 2026"),
    (line("q3_date", "d1", "20260901", "2026-11-01T00:00:00+00:00", 0.6, announced="2026-10-01"), "happened",
     {"announced": "2026-10-01"}, "No start set by 1 Nov 2026, against the announced 1 Oct 2026"),
    (RATE, "happened", {"announced_rate": 25.0, "rates": []},
     "No decision since the forecast: the announced 25% was not imposed"),
    (RATE, "happened", {"announced_rate": 25.0, "rates": [10.0, 15.0]}, "Decided at 15%, below the announced 25%"),
    (RATE, "did_not_happen", {"announced_rate": 25.0, "rates": [25.0]}, "Decided at 25%, not below the announced 25%"),
])
def test_each_outcome_is_said_in_words(f, outcome, evidence, text):
    it = track.items([f], {})[0]
    assert track.result_text(it, settled(f, outcome, **evidence), NOW) == text


def test_the_endpoint_says_none_without_a_folder_and_reads_new_files_without_a_restart(folder, monkeypatch):
    c = TestClient(create_app())
    r = c.get("/v2/track-record/news").json()
    assert (r["source"], r["issued"], r["items"]) == ("none", 0, [])
    assert [q["question"] for q in r["questions"]] == ["q1", "q2", "q3_date", "q3_rate"]
    write(folder, {"20260901": [BILL_30, BILL_90]}, [])
    r = c.get("/v2/track-record/news").json()
    assert (r["source"], r["issued"], r["settled"]) == ("log", 2, 0)
    write(folder, {"20260901": [BILL_30, BILL_90]}, [SETTLED[2]])          # settle appended a line
    r = c.get("/v2/track-record/news", params={"outcome": "settled"}).json()
    assert (r["settled"], r["total"], r["items"][0]["outcome"]) == (1, 1, "happened")
    assert c.get("/v2/track-record/news", params={"outcome": "bogus"}).status_code == 422
    assert c.get("/v2/track-record/news", params={"limit": 500}).status_code == 422


def test_what_freeze_and_settle_write_is_what_the_track_record_reads(folder):
    """End to end on step 3's files: the Graham bill's three Q1 forecasts, two settled once the action is out."""
    data = record(DELAYED, DAIRY, PIPES, GRAHAM)
    rows = [report(1, "Senate passes the Lindsey Graham bill", **GRAHAM_BILL),
            report(2, "Senate passes the Lindsey Graham bill, says sponsor", **GRAHAM_BILL)]
    forecast.freeze(rows, data, RATES, datetime(2026, 9, 26, 23, 0, tzinfo=UTC), folder)
    forecast.settle_all(record(DELAYED, DAIRY, PIPES, GRAHAM, as_of=LATE), datetime(2026, 12, 2, tzinfo=UTC), folder)
    r = track.news(track.LOG.get(), data, NOW, question="q1", outcome="settled")
    q1 = by_q(r)["q1"]
    assert (q1["issued"], q1["settled"], q1["happened"], q1["not_due"]) == (3, 2, 2, 1)
    assert r["items"][0]["title"] == "Lindsey Graham Sanctioning Russia and Iran Act"
    assert r["items"][0]["documents"][0]["title"].startswith("Implementing the Lindsey O. Graham")
    assert r["items"][0]["result"] == "First official document on 17 Oct 2026"
