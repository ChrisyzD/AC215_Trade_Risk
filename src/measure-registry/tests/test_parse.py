"""Docket normalisation, filing time, scope, investigation and date extraction, on real FR strings."""

from datetime import UTC, date, datetime

import pytest

from trade_risk_registry import parse


@pytest.mark.parametrize("raw, expected", [
    ("Docket No. USTR-2018-0005", ["USTR-2018-0005"]),
    ("Docket Number USTR-2018-0018", ["USTR-2018-0018"]),
    (["Docket Nos. USTR-2024-0024 and USTR-2024-0025"], ["USTR-2024-0024", "USTR-2024-0025"]),
    (["Docket Nos. USTR-2024-0004, USTR-2024-0005"], ["USTR-2024-0004", "USTR-2024-0005"]),
    ("docket number USTR–2019–0009 and again USTR-2019-0009", ["USTR-2019-0009"]),  # en dashes, repeat
    ("USTR-2020-37", ["USTR-2020-0037"]),
    ([], []),
    (None, []),
])
def test_normalise_dockets(raw, expected):
    assert parse.normalise_dockets(raw) == expected


def test_public_inspection_time_from_url():
    doc = {"public_inspection_pdf_url": "https://public-inspection.federalregister.gov/2018-17709.pdf?1534337131",
           "publication_date": "2018-08-16"}
    # filed_at 2018-08-15T08:45:00-04:00 on the public-inspection endpoint
    assert parse.public_inspection_at(doc) == datetime(2018, 8, 15, 12, 45, 31, tzinfo=UTC)
    assert parse.available_at(doc)[1] == "public_inspection"


def test_public_inspection_time_rejected_when_after_publication():
    doc = {"public_inspection_pdf_url": "https://x/2018-17709.pdf?1734337131", "publication_date": "2018-08-16"}
    assert parse.public_inspection_at(doc) is None
    at, src = parse.available_at(doc)
    assert (at, src) == (datetime(2018, 8, 16, 12, tzinfo=UTC), "publication_date_noon_utc")


@pytest.mark.parametrize("title, in_scope, rule", [
    ("Request for Comments and Notice of a Public Hearing Regarding the 2025 Special 301 Review", False,
     "out.special_301"),
    ("2019 Special 301 Out-of-Cycle Review of Notorious Markets: Comment Request", False, "out.special_301"),
    ("Notice of Action in the Section 301 Investigation of Spain's Digital Services Tax", True, "in.mentions_301"),
    ("Notice of Product Exclusions: China's Acts, Policies, and Practices Related to Technology Transfer, "
     "Intellectual Property, and Innovation", True, "in.china_301_title"),
    ("Generalized System of Preferences: Notice of Review", False, "out.no_301_signal"),
])
def test_scope(title, in_scope, rule):
    assert parse.scope({"title": title}, term_hit=False) == (in_scope, rule)


def test_scope_search_only():
    assert parse.scope({"title": "Something else"}, term_hit=True) == (True, "in.fr_search_only")


@pytest.mark.parametrize("title, key", [
    ("Notice of Action in the Section 301 Investigation of Spain's Digital Services Tax", "dst_spain"),
    ("Initiation of Section 301 Investigations of Digital Services Taxes", "dst_multi"),
    ("Termination of Actions in the Section 301 Digital Services Tax Investigations of Austria, France, Italy, "
     "Spain, and the United Kingdom and Further Monitoring", "dst_multi"),
    ("Notice of Determination Pursuant to Section 301: Vietnam's Acts, Policies, and Practices Related to "
     "Currency Valuation", "vietnam_currency"),
    ("Initiation of Section 301 Investigation: China's Acts, Policies, and Practices Targeting the Maritime, "
     "Logistics, and Shipbuilding Sectors for Dominance", "china_shipbuilding"),
    ("Notice of Modification of Section 301 Action: Enforcement of U.S. WTO Rights in Large Civil Aircraft Dispute",
     "large_civil_aircraft"),
])
def test_investigation(title, key):
    assert parse.investigation({"title": title})[0] == key


def test_dates_on_or_after():
    text = ("The additional duties set out in Annex A to this notice are effective with respect to products that "
            "are entered for consumption, or withdrawn from warehouse for consumption, on or after August 23, 2018.")
    got = parse.extract_effective_dates(text, "dates")
    assert [g["date"] for g in got] == [date(2018, 8, 23)]
    assert "on or after August 23, 2018" in got[0]["span"]
    assert got[0]["rule"] == "date.dates.effect_sentence"


def test_dates_am_does_not_split_the_sentence():
    text = ("On March 2, 2019 at 12:01 a.m. Eastern Standard Time, the rate of additional duty will increase to 25 "
            "percent with respect to products covered by the September 2018 action.")
    assert [g["date"] for g in parse.extract_effective_dates(text, "dates")] == [date(2019, 3, 2)]


def test_dates_skip_comment_deadlines_and_references():
    text = ("To be assured of consideration, you must submit written comments by July 6, 2018. "
            "In a notice published on April 6, 2018, the Trade Representative proposed duties. "
            "The rate of additional duty will increase to 25 percent on January 1, 2019.")
    assert [g["date"] for g in parse.extract_effective_dates(text, "abstract")] == [date(2019, 1, 1)]


def test_dates_exclusion_and_suspension_flags():
    got = parse.extract_effective_dates(
        "The product exclusions are effective on or after September 20, 2019. "
        "The additional duties are effective June 2, 2021, but are suspended for up to 180 days.", "dates")
    assert [(g["date"], g["about_exclusion"], g["suspended"]) for g in got] == [
        (date(2019, 9, 20), True, False), (date(2021, 6, 2), False, True)]


def test_tranche_markers():
    assert parse.tranche_markers("goods covered by the $300 billion action (List 4A)", None) == [
        "$300 billion", "List 4A"]
