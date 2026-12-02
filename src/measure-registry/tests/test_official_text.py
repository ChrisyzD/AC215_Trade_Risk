"""Extraction from official text: effective times (with daylight saving), in-transit cutoffs, rates, HTS codes,
citations, authorities and target countries."""

from datetime import UTC, date, datetime

from trade_risk_registry.official import countries
from trade_risk_registry.official import text as tx

CANADA = ("These changes will be effective with respect to goods entered for consumption, or withdrawn from warehouse "
          "for consumption, on or after 12:01 a.m. eastern daylight time on August 22, 2026. Goods loaded onto a vessel "
          "at the port of loading and in transit on the final mode of transit before 12:01 a.m. eastern daylight time "
          "on August 22, 2026, and entered for consumption before 12:01 a.m. eastern standard time on November 3, 2026, "
          "are not subject to the additional 50 percent ad valorem rate of duty under heading 9903.03.14. See "
          "Proclamations 11046, 11047, and 11048 (91 FR 46639) and Executive Order 14257; CSMS # 70314289.")


def test_eastern_to_utc_follows_daylight_saving():
    assert tx.eastern_to_utc(date(2026, 8, 22)) == datetime(2026, 8, 22, 4, 1, tzinfo=UTC)     # EDT
    assert tx.eastern_to_utc(date(2026, 12, 4)) == datetime(2026, 12, 4, 5, 1, tzinfo=UTC)     # EST
    # 12:01 a.m. on the switch days is still on the old clock: the change happens at 2 a.m.
    assert tx.eastern_to_utc(date(2026, 3, 8)) == datetime(2026, 3, 8, 5, 1, tzinfo=UTC)       # 2nd Sunday of March
    assert tx.eastern_to_utc(date(2026, 11, 1)) == datetime(2026, 11, 1, 4, 1, tzinfo=UTC)     # 1st Sunday of Nov


def test_effective_start_and_in_transit_cutoff():
    starts = tx.effective_starts(CANADA)
    assert [s["at"] for s in starts] == [datetime(2026, 8, 22, 4, 1, tzinfo=UTC)]
    assert starts[0]["precision"] == "minute" and "on or after 12:01" in starts[0]["span"]
    assert tx.in_transit_until(CANADA)["at"] == datetime(2026, 11, 3, 5, 1, tzinfo=UTC)


def test_cutoffs_are_not_starts_and_plain_effective_dates_are_read():
    t = "Duties apply to goods entered before 12:01 a.m. EDT on April 5, 2025. This rule is effective May 1, 2025."
    kinds = [x["kind"] for x in tx.times_1201(t)]
    assert kinds == ["cutoff"]
    starts = tx.effective_starts(t)
    assert [(s["at"].date(), s["precision"]) for s in starts] == [(date(2025, 5, 1), "day")]
    went = "the additional duties went into effect on 12:01 a.m. eastern time on August 22, 2026"
    assert tx.effective_starts(went)[0]["at"] == datetime(2026, 8, 22, 4, 1, tzinfo=UTC)
    pause = "the duties shall be paused and will not take effect until March 4, 2025, at 12:01 a.m. eastern time."
    assert [(t["kind"], t["at"]) for t in tx.times_1201(pause)] == [("start", datetime(2025, 3, 4, 5, 1, tzinfo=UTC))]


def test_rates_keep_duty_percentages_only():
    t = ("an additional 25 percent ad valorem rate of duty; 50 percent of the value of the steel content; "
         "goods containing 15 percent or less by weight; in 2025 percent of nothing")
    assert [r["rate"] for r in tx.rates(t)] == [25.0]
    assert tx.rates("unemployment rose 4 percent") == []


def test_hts_codes_split_chapter_99():
    hs, ch99 = tx.hts_codes(CANADA + " subheadings 8708.29.50 and 7208.10.1500; headings 8703 and 9903.01.25")
    assert hs == ["7208.10", "8703", "8708.29"]
    assert ch99 == ["9903.01.25", "9903.03.14"]


def test_citations():
    c = tx.citations(CANADA + " Docket No. USTR-2025-0001; Inv. Nos. 701-TA-754 and 731-TA-1732; case A-570-198; "
                              "Proc. 11052; RIN 0694-AJ84; TA-201-079")
    assert {"PROC:11046", "PROC:11047", "PROC:11048", "PROC:11052", "FR:91:46639", "EO:14257", "CSMS:70314289",
            "DOCKET:USTR-2025-0001", "INV:701-TA-754", "INV:731-TA-1732", "CASE:A-570-198", "RIN:0694-AJ84",
            "INV:TA-201-79"} <= c
    assert tx.case_numbers(["A-570-170, C-570-171"]) == ["A-570-170", "C-570-171"]


def test_authorities_read_the_clause_and_skip_title_3():
    proc = ("NOW, THEREFORE, I, DONALD J. TRUMP, by the authority vested in me by the Constitution and the laws of the "
            "United States, including section 232 of the Trade Expansion Act of 1962; section 604 of the Trade Act of "
            "1974; and section 301 of title 3, United States Code, do hereby proclaim as follows: (1) Section 301 of "
            "the Trade Act is mentioned later.")
    assert tx.authorities(proc) == (["s232"], "authority.clause")
    eo = ("By the authority vested in me by the Constitution and the laws of the United States of America, including "
          "the International Emergency Economic Powers Act (50 U.S.C. 1701 et seq.) (IEEPA) and section 604 of the "
          "Trade Act of 1974, it is hereby ordered:")
    assert tx.authorities(eo)[0] == ["ieepa"]
    assert tx.authorities("no authority here")[0] == []


def test_target_countries():
    assert tx.target_countries("an additional duty on articles of India and products of Canada") == (["IN", "CA"], False)
    assert tx.target_countries("a duty on imports from all trading partners, and articles of China") == ([], True)


def test_country_names():
    assert countries.countries_in("From the People's Republic of China, the Republic of Korea, and Türkiye") == \
        ["CN", "KR", "TR"]
    assert countries.countries_in("prc steel") == []          # only the capitalised acronym counts
    assert countries.countries_in("Canadian discrimination") == ["CA"]


def test_expiry():
    t = ("effective on or after 12:01 a.m. eastern standard time on February 24, 2026, and shall continue in effect "
         "through 12:01 a.m. eastern daylight time on July 24, 2026, unless such actions are extended by an Act of Congress")
    assert tx.expiry(t)["at"] == datetime(2026, 7, 24, 4, 1, tzinfo=UTC)
    assert [s["at"].date() for s in tx.effective_starts(t)] == [date(2026, 2, 24)]
    assert tx.expiry("goods entered before 12:01 a.m. EDT on April 5, 2025") is None
