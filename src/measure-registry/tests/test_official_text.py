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


def test_a_start_counted_from_the_signing():
    """'7 days after the date of this order': read only with the day the order was signed (the trackers' August 6 for
    the duties on Brazil, signed July 30, 2025)."""
    order = ("This rate of duty shall be effective with respect to goods entered for consumption, or withdrawn from "
             "warehouse for consumption, on or after 12:01 a.m. eastern daylight time 7 days after the date of this "
             "order, except for goods that were loaded onto a vessel before 12:01 a.m. eastern daylight time 7 days "
             "after the date of this order and are entered before 12:01 a.m. eastern daylight time on October 5, 2025. "
             "DONALD J. TRUMP THE WHITE HOUSE, July 30, 2025.")
    assert tx.signed_day(order) == date(2025, 7, 30) and tx.signed_day("Dated: July 30, 2025.") is None
    assert tx.effective_starts(order) == []                                    # no day to count from: nothing is read
    starts = tx.effective_starts(order, tx.signed_day(order))
    assert [(s["at"], s["precision"], s["counted_from"]) for s in starts] == [
        (datetime(2025, 8, 6, 4, 1, tzinfo=UTC), "minute", "2025-07-30")]
    kinds = [(t["kind"], t["at"].date()) for t in tx.times_1201(order, date(2025, 7, 30))]
    assert kinds == [("start", date(2025, 8, 6)), ("cutoff", date(2025, 8, 6)), ("cutoff", date(2025, 10, 5))]
    annex = "on or after 12:01 a.m. eastern daylight time 21 days after the date of the executive order, excluding the day"
    assert [s["at"] for s in tx.effective_starts(annex, date(2025, 8, 6))] == [datetime(2025, 8, 27, 4, 1, tzinfo=UTC)]
    stated = tx.effective_starts(CANADA, date(2026, 8, 18))                    # a stated day carries no `counted_from`
    assert [set(x) for x in stated] == [{"at", "precision", "span"}]


def test_the_time_a_suspension_begins_is_not_a_start():
    """USTR's notice of November 2025 on the maritime action: 'suspended, as of 12:01 a.m. ... through 11:59 p.m.'."""
    def kinds(t):
        return [x["kind"] for x in tx.times_1201(t)]

    assert kinds("DATES: November 10, 2025: The actions taken in this investigation are suspended, as of 12:01 a.m. "
                 "Eastern Standard Time on November 10, 2025, through 11:59 p.m. Eastern Standard Time on November 9, "
                 "2026.") == ["suspension"]
    assert kinds("Therefore, the U.S. Trade Representative is suspending the responsive actions in this investigation "
                 "from 12:01 a.m. Eastern Standard Time on November 10, 2025, through 11:59 p.m.") == ["suspension"]
    assert kinds("the proposal to suspend the responsive actions from 12:01 a.m. Eastern Standard Time on November 10, "
                 "2025") == ["suspension"]
    assert kinds("are hereby suspended for a period of 90 days beginning at 12:01 a.m. on April 10, 2025.") == ["suspension"]
    assert tx.effective_starts("The actions are suspended, effective 12:01 a.m. eastern standard time on November 10, "
                               "2025.") == []
    # what a suspension runs until, and what applies again after it, starts then
    assert kinds("shall continue to be suspended until 12:01 a.m. eastern standard time on November 10, 2025.") == ["start"]
    assert kinds("The duties suspended by Proclamation 11056 shall apply from 12:01 a.m. eastern daylight time on August "
                 "22, 2026.") == ["start"]
    assert kinds("As a result of the suspension in Proclamation 11056, the additional duties went into effect on 12:01 "
                 "a.m. eastern time on August 22, 2026.") == ["start"]
    # a suspension in the sentence before is not this sentence's
    assert kinds("enforcement of section 3(a) is suspended until 12:01 a.m. eastern daylight time on July 9, 2025. "
                 "Effective at 12:01 a.m. eastern daylight time on April 10, 2025, the rate is 10 percent.") == ["start", "start"]


def _rates(t: str) -> list[float]:
    return [r["rate"] for r in tx.rates(t)]


def test_rates_keep_duty_percentages_only():
    t = ("an additional 25 percent ad valorem rate of duty; 50 percent of the value of the steel content; "
         "goods containing 15 percent or less by weight; in 2025 percent of nothing")
    assert [r["rate"] for r in tx.rates(t)] == [25.0]
    assert tx.rates("unemployment rose 4 percent") == []


def test_a_rate_is_a_percentage_with_a_duty_word_attached():
    # the phrasings of the documents a measure's rates come from (docs/official-verification/KNOWN_ISSUES.md, issue 1)
    assert _rates("shall be subject to a 25 percent tariff with respect to goods entered for consumption") == [25.0]
    assert _rates("it is necessary to impose an additional ad valorem duty of 50 percent on certain products of Canada") == [50.0]
    assert _rates("shall be subject to an additional ad valorem rate of duty of 25 percent.") == [25.0]
    assert _rates("I impose a temporary import surcharge of 10 percent ad valorem, as described below") == [10.0]
    assert _rates("The rate of duty on goods from the Russian Federation shall be increased by 500 percent ad valorem") == [500.0]
    assert _rates("I have determined that it is appropriate that the ad valorem duty rate be 20 percent on imports") == [20.0]
    assert _rates("the applicable rate of duty under clause (4) of this proclamation shall be 10 percent.") == [10.0]
    assert _rates("the applicable rate of duty under Column 1 of the HTSUS (Column 1 Duty Rate) shall be equal to 15 "
                  "percent.") == [15.0]
    assert _rates("The ad valorem duty rate for patented pharmaceuticals, as listed in Annex I to this proclamation, "
                  "shall be 15 percent for products of Japan") == [15.0]
    assert _rates("the tariff rate that applies to originating wood products of the European Union and Japan subject "
                  "to this proclamation shall not exceed 15 percent.") == [15.0]
    assert _rates("the Trade Representative proposed section 301 tariffs of 12.5 percent ad valorem.") == [12.5]
    assert _rates("a tariff of 25 percent may be imposed on all goods imported from any country that imports "
                  "Venezuelan oil") == [25.0]
    assert tx.rates("an additional 25% tariff")[0]["span"] == "an additional 25% tariff"       # its words, as evidence


def test_the_later_rates_of_a_clause_and_the_rate_another_replaces():
    assert _rates("The tariff will be set at zero percent on January 1, 2026 and will increase to 10 percent on "
                  "January 1, 2027, and to 15 percent on January 1, 2028. Imports rose to 40 percent.") == [15.0, 10.0]
    assert _rates("Effective January 1, 2026, the duty rate in clause 2 shall increase to 30 percent and the duty rate "
                  "in clause 3 shall increase to 50 percent") == [50.0, 30.0]
    # the old rate is not the rate set
    assert _rates("to increase the tariff rate from 10 percent ad valorem to 25 percent ad valorem.") == [25.0]
    assert _rates("The additional rate of duty on potash that is not subject to subsection (a) of this section shall "
                  "be reduced to 10 percent in lieu of 25 percent.") == [10.0]


def test_numbers_that_are_not_duty_rates_are_left_out():
    for t in (
        "The United States suffers 50 percent import penetration in Class 8 trucks, despite the tariffs in place.",
        "Following the initial imposition of tariffs, the U.S. steel capacity utilization rate increased to above 80 "
        "percent.",
        "imports from the European Union have increased 11.2 percent to 14.8 percent since the tariff exemption.",
        "For example, imports from Canada increased 18 percent since Canada was excluded from the section 232 tariffs.",
        "Since the duties began, imports of U.S. motor vehicles to Canada decreased by approximately 22 percent.",
        "Some comments argued that the 2.5 percentage point difference between the two tariff rates is not enough.",
        "the ad valorem equivalent rate of duty would be obtained by dividing 50 cents by $10, yielding 5 percent.",
        "The merchandise subject to the antidumping duty order is silicon metal containing less than 99.99 percent "
        "silicon.",
        "a single foreign country controls over 50 percent of global smelting capacity, tariffs notwithstanding.",
    ):
        assert _rates(t) == [], t


def test_a_rate_the_clause_does_not_set_is_left_out():
    for t in (
        "The Secretary also recommended a phased universal tariff on refined copper of 15 percent starting in 2027 and "
        "30 percent starting in 2028.",                                                   # a recommendation
        "For example, the Secretary recommended that I impose a 25 percent ad valorem duty on MHDVs and a 10 percent "
        "ad valorem duty on buses.",
        "an additional ad valorem rate of duty — for example, 25 percent — may be imposed on goods imported",
        "Section 122 authorizes the President to impose a temporary import surcharge up to 15 percent ad valorem.",
        "specifying and declaring additional duties not to exceed 50 percent ad valorem (or its equivalent)",
        "the total applied rate on Brazilian ethanol could be as high as 37.5 percent, which would be much higher.",
        "Since April 9, 2025, Canada has maintained a 25 percent tariff rate on imports of U.S. motor vehicles.",
        "Canada applies a 25 percent tariff rate on the value of all goods that do not originate in Canada.",
        "In 2010, Brazil suspended its 20 percent tariff on imported ethanol.",
        "Effective January 1, 2024, Brazil set its tariff rate on ethanol at 18 percent, where it remains.",
        "the European Union (10 percent), India (70 percent), and China (15 percent) impose much higher duties.",
        "the United States has among the lowest simple average MFN tariff rates in the world at 3.3 percent",
        "These tariffs would be additional to the existing 50 percent Section 301 tariff on semiconductors from China.",
        "the President may determine whether imposing a phased universal import duty on refined copper of 15 percent "
        "is warranted.",
        "The Section 301 tariff rate on such goods ranges from 7.5 percent to 100 percent.",
    ):
        assert _rates(t) == [], t
    # ... while the rate set beside it is kept
    assert _rates("The Secretary recommended a 30 percent tariff. I have decided to impose a 50 percent tariff on "
                  "imports of semi-finished copper products.") == [50.0]


def test_a_table_of_rates_under_a_duty_heading():
    annex = ("ANNEX I Countries and Territories Reciprocal Tariff, Adjusted Afghanistan 15% Algeria 30% Angola 15% "
             "Bangladesh 20% Bosnia and Herzegovina 30% Côte d`Ivoire 15% Switzerland 39% Syria 41%")
    assert _rates(annex) == [41.0, 39.0, 30.0, 20.0, 15.0]
    # the same run with no duty word above it is some other table: import shares by country
    assert _rates("Share of imports by origin in 2024: Canada 15% Mexico 30% China 15% Japan 20% Korea 30% Vietnam 12%") == []
    # fewer than five entries is no table
    assert _rates("Reciprocal Tariff, Adjusted Afghanistan 15% Algeria 30%") == []


def test_hts_codes_split_chapter_99():
    hs, ch99 = tx.hts_codes(CANADA + " subheadings 8708.29.50 and 7208.10.1500; headings 8703 and 9903.01.25")
    assert hs == ["7208.10", "8703", "8708.29"]
    assert ch99 == ["9903.01.25", "9903.03.14"]


def test_a_cited_regulation_is_not_goods():
    """'Adjusting Imports of Automobiles' had hs ['1320.13']: Commerce's notice cited the Paperwork Reduction Act's
    emergency clearance, 5 CFR 1320.13."""
    t = ("OMB approved this collection under the emergency processing procedures of 5 CFR 1320.13; see also 19 "
         "U.S.C. 1862 and § 1320.13. Covered parts include subheading 8708.29.50.")
    assert tx.hts_codes(t)[0] == ["8708.29"]


def test_a_list_of_htsus_headings_is_read_whole():
    """CBP's Section 338 bans name their goods as a list of headings: every one is read, a range of one chapter
    written out; a product description's 'of headings 8519 to 8521' is not a list of goods."""
    t = ("Products of Canada classified under Harmonized Tariff Schedule of the United States (HTSUS) headings 0404, "
         "1702, 1703, 2202-2208, and 8711.")
    assert [c for c, _, _ in tx.code_lines(t)] == ["0404", "1702", "1703", *[f"{h}" for h in range(2202, 2209)], "8711"]
    assert [c for c, _, _ in tx.code_lines("parts of apparatus of headings 8519 to 8521")] == ["8519"]


def test_a_list_says_what_it_does_with_its_codes():
    """Roles: codes a list takes off ('removed'), codes a duty says it does not apply to ('exempt'), else covered;
    the chapter 99 heading the list sits under; both end with their list."""
    t = ("Heading 9903.03.13 applies to articles classifiable in the following provisions: 0406.10.04 0406.20.28\n"
         "Part A. - Products No Longer Covered\n9903.03.14\n8433.11.00\n3920.10.00\n"
         "(b) The duties imposed by heading 9903.03.14 shall not apply to articles of civil aircraft classifiable in "
         "the following provisions: 8708.29.50\n")
    assert tx.code_lines(t) == [("0406.10.04", "covered", "9903.03.13"), ("0406.20.28", "covered", "9903.03.13"),
                                ("8433.11.00", "removed", "9903.03.14"), ("3920.10.00", "removed", "9903.03.14"),
                                ("8708.29.50", "exempt", "9903.03.14")]
    assert tx.defined_headings(t) == ["9903.03.13"]
    far = "deleting the following subheadings: 8433.11.00 " + "x" * (tx.LIST_REACH + 10) + " subheading 8703.23.01"
    assert tx.code_lines(far) == [("8433.11.00", "removed", ""), ("8703.23.01", "covered", "")]
    # a duty that "shall not apply to the declared value" lists no exempt goods
    assert tx.code_lines("the duty imposed by heading 9903.01.25 shall not apply to the declared value of 8708.29.50")[0][1] \
        == "covered"


def test_an_annex_reads_its_entries_not_its_descriptions():
    """In an annex (pdftotext's layout) a code after 'heading' or 'not in' inside a description is a reference;
    a code that starts its line is an entry, its description wrapped around it."""
    t = ("Men's or boys' trousers, other than of heading 6203.41.25\n"
         "6203.42.40 Trousers of cotton\n"
         " Plywood sheets, outerply of nonconiferous wood not in 4412.33, face\n"
         "44123432 ply nesoi\n"
         " Black tea (fermented) and partly fermented tea, other than\n"
         "0902.40.00 in immediate packings of a content not exceeding 3 kg\n"
         " Printed circuit assemblies of articles of subheading\n"
         " 8519.81.41, consisting of two or more pieces\n")
    assert [c for c, _, _ in tx.code_lines(t, annex=True)] == ["6203.42.40", "0902.40.00"]


def test_an_annex_note_holds_for_the_whole_annex_and_a_new_annex_starts_afresh():
    """'All products ... listed in this Annex are not covered by the duties': exempt to the end of the annex,
    however long its notes on scope; the next annex ('Annex III: ...') starts again from covered, and a removal
    list's role does not run into it."""
    notes = "Notes on certain HTSUS provisions. " * 60
    t = (" ANNEX II\nNote: All products that are properly classified in the provisions of the HTSUS that are listed "
         f"in this Annex are not covered by the duties imposed by Executive Order 14257.\n{notes}\n"
         "0201.10.05 Carcasses\n0902.40.00 Black tea\n"
         " Annex II: Removed from Scope of Section 232 Steel and Aluminum Derivatives\n"
         "Note: The following articles will not be subject to Section 232 aluminum, steel or copper tariffs.\n"
         "7321.11.10 Cooking appliances\n"
         "\f Annex III: Temporary Reduction List\nNote: The tariff shall be reduced for products listed in this Annex.\n"
         "8432.10.00 Ploughs\n")
    assert tx.code_lines(t, annex=True) == [("0201.10.05", "exempt", ""), ("0902.40.00", "exempt", ""),
                                            ("7321.11.10", "removed", ""), ("8432.10.00", "covered", "")]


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
