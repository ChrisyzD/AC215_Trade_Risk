"""The model's readings in the official record (official/readings.py, step 5 of PLAN_READING.md): the count of a
reading as the scorer counted it, the block set beside the rules' values on a measure, official-build with and
without readings, and the runner's cache, ledger and caps. No model is called: a fake client answers."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from trade_risk_registry.official import build, documents, readings
from trade_risk_registry.official import reading as rd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import reading_pilot as rp  # noqa: E402
import reading_score as rs  # noqa: E402
from test_official_build import AUTH_232, Archive, _fr  # noqa: E402

FIXED = datetime(2026, 12, 9, 21, 0, tzinfo=UTC)


def test_the_reader_is_reading_v4_as_it_was_scored():
    """A change to the prompt, the schema, the model or its settings moves the fingerprint: the readings in the
    cache would no longer be the ones scored, and the 120 development documents must be read and scored again
    (scripts/reading_score.py) before the build takes the new reader's values."""
    assert readings.VERSION == rd.V4 == rd.PROMPT_VERSION
    assert readings.FINGERPRINT == rd.fingerprint(version=rd.V4) == "a9c6e05c9afe2b46"
    assert (rd.MODEL, rd.LOCATION, rd.THINKING) == ("gemini-3.8-flash", "us", "LOW")


KEPT = {"countries": [{"country": "cn", "role": "subject", "quote": "products of China"},
                      {"country": "CA", "role": "exempt", "quote": "shall not apply to Canada"}],
        "all_partners": {"value": False, "quote": ""}, "goods": [],
        "rates": [{"rate_percent": 25, "applies_to": "China", "applies_to_kind": "country", "status": "sets",
                   "quote": "25 percent"},
                  {"rate_percent": 25, "applies_to": "Hong Kong", "applies_to_kind": "country", "status": "sets",
                   "quote": "25 percent"},
                  {"rate_percent": 10, "applies_to": "all", "applies_to_kind": "all", "status": "mentions",
                   "quote": "10 percent"},
                  {"rate_percent": 0, "applies_to": "Annex II", "applies_to_kind": "product", "status": "conditional",
                   "quote": "zero"},
                  {"rate_percent": 50, "applies_to": "all", "applies_to_kind": "all", "status": "proposes",
                   "quote": "50 percent"}],
        "dates": [{"kind": "effective", "date": "2026-08-22", "time": "12:01 a.m.", "what": "duties start",
                   "quote": "August 22, 2026"},
                  {"kind": "comments_close", "date": "2026-09-08", "time": "", "what": "comments", "quote": "x"}]}


def test_a_reading_is_counted_as_the_scorer_counted_it():
    v = readings.values(KEPT)
    got = readings.counted(v)
    want = rs.of_reading(KEPT, "")
    assert got == {"rates": want["rates"], "countries": want["subject"], "dates": want["dates"]}
    assert got == {"rates": {25.0, 0.0, 50.0}, "countries": {"CN"},
                   "dates": {"effective 2026-08-22", "comments_close 2026-09-08"}}
    # a rate given for two things is kept for each, with the words it was read from
    assert [(x["rate"], x["applies_to"]) for x in v["rates"]] == [(25.0, "China"), (25.0, "Hong Kong"),
                                                                  (0.0, "Annex II"), (50.0, "all")]


def test_the_rules_values_of_a_document_are_the_scorers(monkeypatch):
    monkeypatch.setattr(rp, "attached", lambda doc_id: [])               # the scorer's exempt codes: not compared
    row = {"doc_id": "x:1", "source": "none", "number": "1", "rates": [25, 7.5], "countries": ["CN", "US"], "effective_times": [{"at": "2026-08-22T04:01:00+00:00"}],
           "in_transit_until": "2026-10-01T04:01:00+00:00", "expires_at": None,
           "deadlines": [{"kind": "commerce_final", "date": "2026-11-02", "basis": "stated"},
                         {"kind": "hearing", "date": "2026-09-10", "basis": "stated"},
                         {"kind": "comments_close", "date": "2026-09-01", "basis": "counted"}]}
    got = readings.rules_of(row)
    old = rp.rules_values(row)
    assert got["rates"] == old["rates"] and got["countries"] == old["countries"] - {"US"}
    assert got["dates"] == {f"{k} {d}" for k, d in old["dates"]} == {
        "effective 2026-08-22", "in_transit_cutoff 2026-10-01", "determination_due 2026-11-02", "hearing 2026-09-10"}


def _doc(doc_id, **rules):
    return {"doc_id": doc_id, "available_at": "2026-08-01T12:00:00+00:00", "rates": rules.get("rates", []),
            "countries": rules.get("countries", []), "effective_times": rules.get("effective_times", []),
            "deadlines": [], "in_transit_until": None, "expires_at": None}


def _reading(rates=(), countries=(), dates=()):
    kept = {"rates": [{"rate_percent": r, "applies_to": "all", "applies_to_kind": "all", "status": "sets",
                       "quote": f"{r} percent"} for r in rates],
            "countries": [{"country": c, "role": "subject", "quote": c} for c in countries],
            "dates": [{"kind": k, "date": d, "time": "", "what": "", "quote": d} for k, d in dates]}
    return {"values": readings.values(kept), "dropped": 0, "read_at": "2026-12-09T20:00:00+00:00",
            "model_version": "gemini-3.8-flash"}


def test_block_adds_where_the_rules_read_nothing_and_holds_where_they_differ_but_adds_every_rate():
    docs = [_doc("a", rates=[25], countries=["CN"], effective_times=[{"at": "2026-08-22T04:01:00+00:00"}]),
            _doc("b"), _doc("c", rates=[10]), _doc("d"), _doc("e")]
    read = {"a": _reading([25], ["CN"], [("effective", "2026-08-22"), ("hearing", "2026-09-10")]),
            "b": _reading([50], ["VN"], [("comments_close", "2026-09-01")]),
            "c": _reading([15]),
            "d": _reading([99], ["MX"]),
            "e": None}                                                     # covered, not read yet
    drawn = {"rates": {"a", "b", "c"}, "countries": {"a"}, "dates": {"a", "b", "c", "d"}}
    rules = {"rates": {25.0, 10.0}, "countries": {"CN"}, "dates": {"effective 2026-08-22"}}
    b = readings.block(docs, drawn, rules, read)
    assert (b["documents"], b["documents_read"], b["read_by"], b["fingerprint"]) == (5, 4, "model", readings.FINGERPRINT)
    # rates: a agrees; b had none from the rules, so its 50 is added; c's rules read 10, the model 15: a rate is
    # added all the same (the rules' rates took scope text and background figures: KNOWN_ISSUES.md), and marked
    assert [(x["rate"], x["doc_id"]) for x in b["rates"]["added"]] == [(50.0, "b"), (15.0, "c")]
    assert b["rates"]["agrees"] == [25.0]
    assert b["rates"]["held"] == []
    assert [x["rate"] for x in b["rates"]["elsewhere"]] == [99.0]          # d is not a document rates draw on
    # countries draw on the root act only (a): b's and d's countries are kept apart
    assert b["countries"]["added"] == [] and b["countries"]["agrees"] == ["CN"]
    assert sorted(x["country"] for x in b["countries"]["elsewhere"]) == ["MX", "VN"]
    # dates: a's hearing is held (the rules read a's start), b's deadline is added
    assert [x["kind"] + " " + x["date"] for x in b["dates"]["added"]] == ["comments_close 2026-09-01"]
    assert [x["kind"] for x in b["dates"]["held"]] == ["hearing"]
    assert {(r["field"], r["doc_id"]) for r in b["review"]} == {("rates", "c"), ("dates", "a")}
    assert all(x["read_by"] == "model" and x["quote"] for f in readings.FIELDS for x in b[f]["added"])


def test_a_case_whose_country_the_rules_lack_takes_the_models_only_when_it_names_one():
    docs = [_doc("a")]
    drawn = {"rates": set(), "countries": {"a"}, "dates": set()}
    rules = {"rates": set(), "countries": set(), "dates": set()}
    one = readings.block(docs, drawn, rules, {"a": _reading(countries=["IN"])}, one_country=True)
    assert [x["country"] for x in one["countries"]["added"]] == ["IN"]
    two = readings.block(docs, drawn, rules, {"a": _reading(countries=["IN", "VN"])}, one_country=True)
    assert two["countries"]["added"] == [] and len(two["countries"]["elsewhere"]) == 2


def test_a_measure_on_every_partner_keeps_its_reach():
    """The countries a model reads in a measure the rules read as reaching every partner are the ones its documents
    name (the partners whose exemptions end, or the ones it exempts): they are held, and nothing is added."""
    docs = [_doc("a")]
    drawn = {"rates": {"a"}, "countries": {"a"}, "dates": {"a"}}
    rules = {"rates": set(), "countries": set(), "dates": set()}
    got = readings.block(docs, drawn, rules, {"a": _reading([25], ["CA", "MX"])}, every_partner=True)
    assert got["countries"]["added"] == [] and [x["country"] for x in got["countries"]["held"]] == ["CA", "MX"]
    assert [x["rate"] for x in got["rates"]["added"]] == [25.0] and got["review"] == []
    named = readings.block(docs, drawn, rules, {"a": _reading([25], ["CA", "MX"])})
    assert [x["country"] for x in named["countries"]["added"]] == ["CA", "MX"]


def test_a_shared_document_gives_a_case_only_the_dates_that_are_not_plainly_another_cases():
    """A notice an AD/CVD case shares with other cases: a start or end that names only the other kind, or a day that
    names only another case's country, is that case's. Hearings, votes and deadlines that name neither stay, and a
    deadline naming the other kind stays too (an aligned CVD final falls on the AD final's day)."""
    def day(kind, date, what):
        return {"kind": kind, "date": date, "time": "", "what": what, "quote": date}
    kept = {"rates": [], "countries": [], "dates": [
        day("end", "2025-10-18", "end of CVD provisional measures"),
        day("end", "2026-02-14", "end of AD provisional measures period"),
        day("effective", "2025-06-20", "provisional measures suspension of liquidation began"),
        day("other", "2026-05-13", "Q&V questionnaire responses for Chinese producers/exporters"),
        day("other", "2026-05-14", "Q&V questionnaire responses for Taiwan and China"),
        day("determination_due", "2026-10-05", "final AD determination due"),
        day("hearing", "2026-06-02", "ITC hearing"),
        day("end", "2026-03-01", "ad valorem duty period ends")]}
    read = {"a": {"values": readings.values(kept), "dropped": 0, "read_at": "", "model_version": "x"}}
    docs, rules = [_doc("a")], {"rates": set(), "countries": set(), "dates": set()}
    drawn = {"rates": set(), "countries": set(), "dates": {"a"}}

    def days(b, bucket):
        return sorted(x["date"] for x in b["dates"][bucket])
    cvd = readings.block(docs, drawn, rules, read,
                         case=readings.Case("CVD", "TW", {"a": (frozenset({"AD"}), frozenset({"CN"}))}))
    assert days(cvd, "elsewhere") == ["2026-02-14", "2026-05-13"]
    assert days(cvd, "added") == ["2025-06-20", "2025-10-18", "2026-03-01", "2026-05-14", "2026-06-02", "2026-10-05"]
    ad = readings.block(docs, drawn, rules, read,
                        case=readings.Case("AD", "TW", {"a": (frozenset({"CVD"}), frozenset({"CN"}))}))
    assert days(ad, "elsewhere") == ["2025-10-18", "2026-05-13"]
    # a case whose country the rules do not know keeps the days that name countries ("from Germany and Qatar" may be
    # its own); the other kind's provisional period is still not its
    unknown = readings.block(docs, drawn, rules, read,
                             case=readings.Case("AD", None, {"a": (frozenset({"CVD"}), frozenset({"CN"}))}))
    assert days(unknown, "elsewhere") == ["2025-10-18"]
    # a document the case holds alone, or no case at all: every date is added, as before
    alone = readings.block(docs, drawn, rules, read, case=readings.Case("AD", "TW", {}))
    assert alone["dates"]["elsewhere"] == [] and len(alone["dates"]["added"]) == 8
    assert readings.block(docs, drawn, rules, read)["dates"] == alone["dates"]


# ---------------------------------------------------------------- official-build

WIDGETS = ("widget articles shall be subject to an additional 25 percent ad valorem duty, effective with respect to "
           "goods entered for consumption on or after 12:01 a.m. eastern daylight time on March 12, 2026. Widget "
           "articles that are the product of the United Kingdom shall be subject to an additional 10 percent ad "
           "valorem duty.")
GUIDANCE = ("Pursuant to the proclamation Adjusting Imports of Widgets Into the United States, importers of widget "
            "articles must report heading 9903.81.01. Products of the United Kingdom report heading 9903.81.02. "
            "Widget articles of Australia remain subject to the section 232 zero tariff. Entries of widget articles "
            "in transit may be made until April 15, 2026, and CBP will publish further guidance as needed.")


@pytest.fixture
def widgets(tmp_path) -> Path:
    """A Section 232 proclamation and CBP's guidance on it: the rules read the proclamation's rates, country and
    start, and nothing but a country from the guidance."""
    a = Archive(tmp_path)
    a.white_house("adjusting-imports-of-widgets", "Adjusting Imports of Widgets Into the United States",
                  "2026-03-02T22:00:00+00:00", AUTH_232 + WIDGETS)
    a.csms("70900001", "Guidance: Section 232 Duties on Widgets", "2026-03-10T14:00:00+00:00", GUIDANCE)
    a.save()
    return tmp_path


def _frozen(monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return FIXED
    monkeypatch.setattr(build, "datetime", Frozen)


def _outputs(out: Path) -> dict[str, bytes]:
    return {n: (out / n).read_bytes() for n in ("documents.parquet", "measures.parquet", "measures.json",
                                                "manifest.json")}


def _answer(doc, **fields):
    return {"answer": {"countries": [], "all_partners": {"value": False, "quote": ""}, "goods": [], "rates": [],
                       "dates": [], "notes": "", **fields},
            "fingerprint": readings.FINGERPRINT, "version": readings.VERSION, "model_version": "gemini-3.8-flash",
            "read_at": "2026-12-09T20:00:00+00:00", "doc_id": doc.row["doc_id"]}


def _cache_readings(out: Path) -> None:
    raw = out / "raw"
    docs = {d["source"]: d for d in readings.in_scope(documents.load(raw))}
    store = readings.Store(out)
    wh = readings.prepare(docs["white_house"], raw)
    store.cache.put(wh.keys[0], _answer(
        wh, countries=[{"country": "GB", "role": "subject", "quote": "the product of the United Kingdom"}],
        rates=[{"rate_percent": 25, "applies_to": "widget articles", "applies_to_kind": "product", "status": "sets",
                "quote": "an additional 25 percent ad valorem duty"},
               {"rate_percent": 10, "applies_to": "United Kingdom", "applies_to_kind": "country", "status": "sets",
                "quote": "an additional 10 percent ad valorem duty"},
               {"rate_percent": 30, "applies_to": "x", "applies_to_kind": "all", "status": "sets",
                "quote": "an additional 30 percent ad valorem duty"}],               # not in the text: dropped
        dates=[{"kind": "effective", "date": "2026-03-12", "time": "12:01 a.m. eastern daylight time",
                "what": "duties start", "quote": "on or after 12:01 a.m. eastern daylight time on March 12, 2026"},
               {"kind": "hearing", "date": "2026-03-12", "time": "", "what": "a hearing",
                "quote": "on or after 12:01 a.m. eastern daylight time on March 12, 2026"}]))
    cbp = readings.prepare(docs["csms"], raw)
    store.cache.put(cbp.keys[0], _answer(
        cbp, countries=[{"country": "AU", "role": "subject", "quote": "Widget articles of Australia"}],
        rates=[{"rate_percent": 0, "applies_to": "Australia", "applies_to_kind": "country", "status": "sets",
                "quote": "remain subject to the section 232 zero tariff"}],
        dates=[{"kind": "in_transit_cutoff", "date": "2026-04-15", "time": "", "what": "goods in transit",
                "quote": "may be made until April 15, 2026"}]))


def test_build_with_no_readings_is_the_build_without_the_step(widgets, monkeypatch):
    _frozen(monkeypatch)
    build.build(widgets)
    before = _outputs(widgets)
    (widgets / "readings" / "cache").mkdir(parents=True)                # an empty cache is no reading
    build.build(widgets)
    assert _outputs(widgets) == before
    data = json.loads(before["measures.json"])
    assert "readings" not in data and all("read" not in m for m in data["measures"])


def test_build_sets_the_models_values_beside_the_rules(widgets, monkeypatch):
    _frozen(monkeypatch)
    build.build(widgets)
    rules_only = json.loads((widgets / "measures.json").read_text())["measures"]
    _cache_readings(widgets)
    manifest = build.build(widgets)
    data = json.loads((widgets / "measures.json").read_text())
    (m,) = data["measures"]
    # the rules' fields are untouched
    assert {k: v for k, v in m.items() if k != "read"} == rules_only[0]
    r = m["read"]
    assert (r["documents"], r["documents_read"], r["prompt"]) == (2, 2, "reading-v4")
    assert r["rates"]["agrees"] == [10.0, 25.0]
    # the CBP message is a decided act's document, and the rules read no rate in it: its zero rate is added
    assert [(x["rate"], x["doc_id"]) for x in r["rates"]["added"]] == [(0.0, "csms:70900001")]
    # countries draw on the proclamation (the root act): the message's Australia is kept apart
    assert r["countries"]["agrees"] == ["GB"] and r["countries"]["added"] == []
    assert [x["country"] for x in r["countries"]["elsewhere"]] == ["AU"]
    # dates: the message's in-transit day is added; the proclamation's hearing is held, for review
    assert [x["kind"] + " " + x["date"] for x in r["dates"]["added"]] == ["in_transit_cutoff 2026-04-15"]
    assert [x["kind"] for x in r["dates"]["held"]] == ["hearing"]
    assert [(x["field"], x["doc_id"][:3]) for x in r["review"]] == [("dates", "wh:")]
    assert manifest["readings"]["documents_read"] == 2 and manifest["readings"]["values_dropped_by_the_check"] == 1
    assert manifest["readings"]["rates"]["measures_added_to"] == 1
    assert manifest["readings"]["dates"]["measures_for_review"] == 1
    import pandas as pd
    assert json.loads(pd.read_parquet(widgets / "measures.parquet").read.iloc[0])["prompt"] == "reading-v4"


FENCE = "Temporary Steel Fencing From the People's Republic of China"
AD_FINAL = ("Commerce determines that temporary steel fencing from China is being sold in the United States at less "
            "than fair value. The estimated weighted-average dumping margins are: Fence Works Co., Ltd. .......... "
            "31.50; China-wide entity .......... 98.90. Commerce will instruct CBP to require cash deposits.")
ORDERS = ("Based on the affirmative determinations of Commerce and the ITC, Commerce is issuing the antidumping duty "
          "order and the countervailing duty order on temporary steel fencing from China. Estimated weighted-average "
          "dumping margins: Fence Works Co., Ltd. .......... 31.50; China-wide entity .......... 98.90. Estimated "
          "countervailable subsidy rates: Fence Works Co., Ltd. ......... 12.00; All others ......... 12.00.")


def test_a_notice_shared_by_ad_and_cvd_cases_lends_neither_its_rates(tmp_path, monkeypatch):
    """AD and CVD orders in one notice list both cases' rates, and the reading does not say whose: they are kept
    apart (`elsewhere`) on both cases. The AD case's own final determination gives it its margins."""
    a = Archive(tmp_path)
    a.fr_doc("ita", _fr("2025-08001", f"{FENCE}: Initiation of Less-Than-Fair-Value Investigation", "2025-05-01",
                        type="Notice", subtype=None, docket_ids=["A-570-198"]))
    a.fr_doc("ita", _fr("2025-08002", f"{FENCE}: Initiation of Countervailing Duty Investigation", "2025-05-01",
                        type="Notice", subtype=None, docket_ids=["C-570-199"]))
    a.fr_doc("ita", _fr("2026-05001", f"{FENCE}: Final Affirmative Determination of Sales at Less Than Fair Value",
                        "2026-03-20", type="Notice", subtype=None, docket_ids=["A-570-198"]), AD_FINAL)
    a.fr_doc("ita", _fr("2026-09001", f"{FENCE}: Antidumping Duty Order and Countervailing Duty Order", "2026-05-13",
                        type="Notice", subtype=None, docket_ids=["A-570-198, C-570-199"]), ORDERS)
    a.save()
    _frozen(monkeypatch)
    raw, store = tmp_path / "raw", readings.Store(tmp_path)
    docs = {d["doc_id"]: d for d in readings.in_scope(documents.load(raw))}

    def rate(r, who, quote):
        return {"rate_percent": r, "applies_to": who, "applies_to_kind": "company", "status": "sets", "quote": quote}
    final, orders = readings.prepare(docs["fr:2026-05001"], raw), readings.prepare(docs["fr:2026-09001"], raw)
    margins = [rate(31.5, "Fence Works Co., Ltd.", "Fence Works Co., Ltd. .......... 31.50"),
               rate(98.9, "China-wide entity", "China-wide entity .......... 98.90")]
    store.cache.put(final.keys[0], _answer(final, rates=margins))
    store.cache.put(orders.keys[0], _answer(orders, rates=margins + [
        rate(12, "Fence Works Co., Ltd.", "Fence Works Co., Ltd. ......... 12.00"),
        rate(12, "All others", "All others ......... 12.00")]))
    build.build(tmp_path)
    ms = {m["measure_id"]: m for m in json.loads((tmp_path / "measures.json").read_text())["measures"]}
    ad, cvd = ms["adcvd-a-570-198"], ms["adcvd-c-570-199"]
    assert "fr:2026-09001" in ad["doc_ids"] and "fr:2026-09001" in cvd["doc_ids"]
    assert ad["rates"] == cvd["rates"] == []                                 # the rules read no margin here
    assert [(x["rate"], x["doc_id"]) for x in ad["read"]["rates"]["added"]] == [(31.5, "fr:2026-05001"),
                                                                                  (98.9, "fr:2026-05001")]
    assert cvd["read"]["rates"]["added"] == []
    for m in (ad, cvd):
        assert {(x["rate"], x["doc_id"]) for x in m["read"]["rates"]["elsewhere"]} == {
            (31.5, "fr:2026-09001"), (98.9, "fr:2026-09001"), (12.0, "fr:2026-09001")}


ORDERS_PERIODS = (ORDERS + " The four-month period of the countervailing duty provisional measures ended on October "
                  "18, 2025. The six-month period of the antidumping duty provisional measures ended on February 14, "
                  "2026. The ITC will hold its hearing on June 2, 2026.")


def test_a_notice_shared_by_ad_and_cvd_cases_gives_each_its_own_provisional_period(tmp_path, monkeypatch):
    """AD and CVD orders in one notice state both cases' provisional periods; the model's words for each date say
    whose it is. A date that names neither (the hearing) stays on both."""
    a = Archive(tmp_path)
    a.fr_doc("ita", _fr("2025-08001", f"{FENCE}: Initiation of Less-Than-Fair-Value Investigation", "2025-05-01",
                        type="Notice", subtype=None, docket_ids=["A-570-198"]))
    a.fr_doc("ita", _fr("2025-08002", f"{FENCE}: Initiation of Countervailing Duty Investigation", "2025-05-01",
                        type="Notice", subtype=None, docket_ids=["C-570-199"]))
    a.fr_doc("ita", _fr("2026-09001", f"{FENCE}: Antidumping Duty Order and Countervailing Duty Order", "2026-05-13",
                        type="Notice", subtype=None, docket_ids=["A-570-198, C-570-199"]), ORDERS_PERIODS)
    a.save()
    _frozen(monkeypatch)
    raw, store = tmp_path / "raw", readings.Store(tmp_path)
    docs = {d["doc_id"]: d for d in readings.in_scope(documents.load(raw))}
    orders = readings.prepare(docs["fr:2026-09001"], raw)

    def day(kind, date, what, quote):
        return {"kind": kind, "date": date, "time": "", "what": what, "quote": quote}
    store.cache.put(orders.keys[0], _answer(orders, dates=[
        day("end", "2025-10-18", "end of CVD provisional measures", "ended on October 18, 2025"),
        day("end", "2026-02-14", "end of AD provisional measures period", "ended on February 14, 2026"),
        day("hearing", "2026-06-02", "ITC hearing", "hold its hearing on June 2, 2026")]))
    build.build(tmp_path)
    ms = {m["measure_id"]: m for m in json.loads((tmp_path / "measures.json").read_text())["measures"]}
    ad, cvd = ms["adcvd-a-570-198"], ms["adcvd-c-570-199"]

    def days(m, bucket):
        return sorted(f"{x['kind']} {x['date']}" for x in m["read"]["dates"][bucket])
    assert days(ad, "added") == ["end 2026-02-14", "hearing 2026-06-02"]
    assert days(cvd, "added") == ["end 2025-10-18", "hearing 2026-06-02"]
    assert days(ad, "elsewhere") == ["end 2025-10-18"] and days(cvd, "elsewhere") == ["end 2026-02-14"]


# ---------------------------------------------------------------- the runner

class FakeClient:
    """Answers every call with an empty reading, or fails the calls whose text holds `fail`."""

    def __init__(self, fail: str | None = None):
        self.calls, self.fail = [], fail
        self.models = self

    def generate_content(self, model, contents, config):
        self.calls.append(contents)
        if self.fail and self.fail in contents:
            raise RuntimeError("refused")
        text = json.dumps({"countries": [], "all_partners": {"value": False, "quote": ""}, "goods": [], "rates": [],
                           "dates": [], "notes": ""})
        return SimpleNamespace(
            usage_metadata=SimpleNamespace(prompt_token_count=4000, cached_content_token_count=0,
                                           candidates_token_count=500, thoughts_token_count=0),
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"),
                                        content=SimpleNamespace(parts=[SimpleNamespace(text=text, thought=False)]))],
            model_version="gemini-3.8-flash-fake")


@pytest.fixture
def no_genai(monkeypatch):
    monkeypatch.setattr(rd.Reader, "_config", lambda self: None)       # google-genai is not a test dependency


def test_a_run_needs_a_cap(widgets):
    with pytest.raises(ValueError):
        readings.run(widgets, client_=FakeClient())


def test_a_dry_run_prices_and_calls_nothing(widgets, no_genai):
    c = FakeClient()
    r = readings.run(widgets, dry_run=True, client_=c, now=lambda: FIXED)
    assert (r["documents"], r["parts"], c.calls) == (2, 2, [])
    assert r["estimate_usd"] == round(sum(readings.estimate(len(p.text), 1, FIXED)
                                          for d in readings.in_scope(documents.load(widgets / "raw"))
                                          for p in readings.prepare(d, widgets / "raw").parts), 2)
    assert not (widgets / "readings" / "ledger.jsonl").exists()


def test_a_run_reads_what_the_cache_lacks_newest_first_once(widgets, no_genai):
    c = FakeClient()
    r = readings.run(widgets, cap=1.0, workers=1, client_=c, now=lambda: FIXED)
    assert (r["read"], r["parts_read"], r["parts_failed"]) == (2, 2, 0)
    assert "CBP Cargo Systems Messaging Service" in c.calls[0]          # the message is the newer document
    led = rd.Ledger(widgets / "readings" / "ledger.jsonl").lines()
    assert len(led) == 2 and all(x["variant"] == "build" and x["usd"] > 0 for x in led)
    assert len(list((widgets / "readings" / "cache").glob("*.json"))) == 2
    again = readings.run(widgets, cap=1.0, client_=c, now=lambda: FIXED)
    assert (again["documents"], again["left_out"]["cached"], len(c.calls)) == (0, 2, 2)
    runs = (widgets / "readings" / "runs.jsonl").read_text().splitlines()
    assert len(runs) == 1 and json.loads(runs[0])["documents_read"] == 2


def test_a_run_stops_at_its_cap_and_at_the_days_cap(widgets, no_genai):
    c = FakeClient()
    r = readings.run(widgets, cap=0.001, client_=c, now=lambda: FIXED)          # less than one call's estimate
    assert (r["read"], r["parts_refused"], c.calls) == (0, 2, [])
    one = readings.run(widgets, cap=1.0, workers=1, client_=c, now=lambda: FIXED,
                       select=lambda row: row["source"] == "csms")
    spent = one["usd"]
    assert one["read"] == 1 and spent > 0
    # the day's ledger already holds `spent`: a daily cap at that refuses the next call
    r = readings.run(widgets, daily_cap=spent, client_=c, now=lambda: FIXED)
    assert (r["read"], r["parts_refused"], len(c.calls)) == (0, 1, 1)
    # the next UTC day starts afresh
    r = readings.run(widgets, daily_cap=1.0, client_=c, now=lambda: datetime(2026, 12, 10, 1, tzinfo=UTC))
    assert r["read"] == 1


def test_a_part_that_failed_twice_waits_for_retry_failed(widgets, no_genai):
    c = FakeClient(fail="CBP Cargo Systems Messaging Service")
    for _ in range(2):
        r = readings.run(widgets, cap=1.0, client_=c, now=lambda: FIXED, sleep=lambda s: None)
        assert r["parts_failed"] == 1
    r = readings.run(widgets, cap=1.0, client_=c, now=lambda: FIXED, sleep=lambda s: None)
    assert (r["documents"], r["left_out"]["failed_before"]) == (0, 1)
    r = readings.run(widgets, cap=1.0, client_=FakeClient(), now=lambda: FIXED, retry_failed=True)
    assert r["read"] == 1


def test_a_public_inspection_filing_waits_for_its_printing(tmp_path, no_genai):
    a = Archive(tmp_path)
    a.white_house("adjusting-imports-of-widgets", "Adjusting Imports of Widgets Into the United States",
                  "2026-03-02T22:00:00+00:00", AUTH_232 + WIDGETS)
    a.save()
    docs = documents.load(tmp_path / "raw")
    filed = [{**d, "source": "public_inspection"} for d in docs]
    r = readings.run(tmp_path, cap=1.0, docs=filed, client_=FakeClient(), now=lambda: FIXED)
    assert (r["documents"], r["left_out"]) == (0, {"public_inspection": 1})


def test_seed_takes_only_reading_v4_answers(tmp_path):
    src = tmp_path / "pilot"
    rd.Cache(src).put("a" * 32, {"fingerprint": readings.FINGERPRINT, "version": rd.V4, "answer": {}})
    rd.Cache(src).put("b" * 32, {"fingerprint": "fc1d050db8f471dd", "version": rd.V2, "answer": {}})
    rd.Cache(src).put("c" * 32, {"fingerprint": readings.FINGERPRINT, "version": rd.V4, "answer": None})
    store = readings.Store(tmp_path / "official")
    assert readings.seed(store, src) == {"copied": 1, "other_reader": 2}
    assert readings.seed(store, src) == {"there": 1, "other_reader": 2}
    assert [p.stem for p in store.cache.folder.glob("*.json")] == ["a" * 32]


def test_a_quota_error_is_not_held_against_the_document(widgets, no_genai):
    class Quota(Exception):
        code = 429

    class Busy(FakeClient):
        def generate_content(self, model, contents, config):
            raise Quota("resource exhausted")

    for _ in range(3):
        r = readings.run(widgets, cap=1.0, client_=Busy(), now=lambda: FIXED, sleep=lambda s: None)
        assert (r["parts_failed"], r["read"]) == (2, 0)
    assert readings.failed_keys(rd.Ledger(widgets / "readings" / "ledger.jsonl")) == {}
    assert readings.run(widgets, cap=1.0, client_=FakeClient(), now=lambda: FIXED)["read"] == 2


def test_a_run_without_credentials_stops_before_any_document(widgets, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setattr(rd, "_CLIENTS", {})
    with pytest.raises(RuntimeError, match="GOOGLE_CLOUD_PROJECT"):
        readings.run(widgets, cap=1.0, now=lambda: FIXED)
    assert not (widgets / "readings" / "ledger.jsonl").exists()
