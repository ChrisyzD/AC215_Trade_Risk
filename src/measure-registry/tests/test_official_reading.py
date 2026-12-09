"""The model reader's pure parts (official/reading.py): the check that drops values not in the document, how a
document is cut into parts and the parts' answers merged, the text it is given. No model is called."""

from trade_risk_registry.official import reading as rd

DOC = """Document fr:2026-00001
Title: Imposing Duties on Widgets
Published: July 20, 2026

Effective with respect to goods entered for consumption on or after 12:01 a.m. eastern time on Aug. 22, 2026, the
additional duty of 25 percent applies to articles classifiable in subheadings 8703.23.01 and 2208.30.6020, and in
heading 8711. Annex II lists 05080000 and 2504 10 50. Rates of 7.5% and 1,000 percent are noted.
Comments are due September 8, 2026. The Paperwork Reduction Act, 5 CFR 1320.13, applies."""


def test_code_found_ignores_dots_and_spaces_and_keeps_digit_bounds():
    assert rd.code_found("8703.23.01", DOC)
    assert rd.code_found("87032301", DOC)
    assert rd.code_found("0508.00.00", DOC)          # written without dots
    assert rd.code_found("2504.10.50", DOC)          # written with spaces
    assert rd.code_found("8711", DOC)
    assert rd.code_found("2208.30", DOC)             # a shorter code stands for its longer lines
    assert not rd.code_found("8703.24.01", DOC)
    assert not rd.code_found("703.23.01", DOC)       # too short to prove anything
    assert not rd.code_found("2208.30.60201", DOC)   # longer than what is written
    assert not rd.code_found("0320.13", DOC)         # digits inside a longer number do not count


def test_numbers_and_dates_in_text():
    nums = rd.numbers_in(DOC)
    assert {25.0, 7.5, 1000.0} <= nums
    assert 26.0 not in nums                          # '2026' is one number, not '20' and '26'
    assert 50.0 in nums                              # '2504 10 50': any number counts, so a rate's check is weak
    dates = rd.dates_in(DOC)
    assert {"2026-07-20", "2026-08-22", "2026-09-08"} <= dates
    assert rd.dates_in("Effective August, 15, 2025 and Sept. 2, 2025.") == {"2025-08-15", "2025-09-02"}
    assert rd.dates_in("2026-08-22") == set()        # an ISO date is not a form the rules read


def test_quote_found_normalises_and_allows_gaps():
    hay = rd.norm(DOC)
    assert rd.quote_found("the additional duty of 25 percent applies", hay)
    assert rd.quote_found("THE ADDITIONAL DUTY ... applies to articles classifiable", hay)
    assert rd.quote_found("“Comments are due September 8, 2026.”", hay)
    assert not rd.quote_found("the additional duty of 50 percent", hay)
    assert not rd.quote_found("of ... 25", hay)       # a piece shorter than three characters proves nothing
    assert not rd.quote_found("", hay)


def answer(**kw) -> dict:
    base = {"step": {"value": "decides", "quote": "the additional duty of 25 percent applies"},
            "legal_basis": [], "countries": [{"country": "CA", "role": "subject", "quote": "not in the text"}],
            "all_partners": {"value": False, "quote": ""}, "goods": [], "product": {"words": "", "quote": ""},
            "rates": [], "dates": [], "other_documents": [], "notes": ""}
    return {**base, **kw}


def test_check_drops_values_not_in_the_document_and_counts_them():
    a = answer(
        goods=[{"role": "covered", "under_heading": "", "quote": "applies to articles classifiable in subheadings",
                "codes": ["8703.23.01", "8703.99.99", "8711"]},
               {"role": "exempt", "under_heading": "", "quote": "Annex II lists", "codes": ["9999.99.99"]}],
        rates=[{"rate_percent": 25, "applies_to": "all", "applies_to_kind": "all", "status": "sets",
                "quote": "the additional duty of 25 percent"},
               {"rate_percent": 45, "applies_to": "all", "applies_to_kind": "all", "status": "sets", "quote": "x"}],
        dates=[{"kind": "effective", "date": "2026-08-22", "time": "12:01 a.m.", "what": "duties",
                "quote": "on or after 12:01 a.m. eastern time on Aug. 22, 2026"},
               {"kind": "comments_close", "date": "2026-09-09", "time": "", "what": "", "quote": ""},
               {"kind": "other", "date": "soon", "time": "", "what": "", "quote": ""}])
    out = rd.check(a, rd.Haystack(DOC))
    kept = out["kept"]
    assert [g["codes"] for g in kept["goods"]] == [["8703.23.01", "8711"]]      # the empty exempt list is gone
    assert [r["rate_percent"] for r in kept["rates"]] == [25]
    assert [d["date"] for d in kept["dates"]] == ["2026-08-22"]
    assert sorted((x["field"], str(x["value"])) for x in out["dropped"]) == [
        ("dates", "2026-09-09"), ("dates", "soon"), ("goods", "8703.99.99"), ("goods", "9999.99.99"), ("rates", "45")]
    c = out["counts"]
    assert c["goods"] == {"given": 4, "kept": 2, "quoted": 2}
    assert c["rates"] == {"given": 2, "kept": 1, "quoted": 1}
    assert c["dates"] == {"given": 3, "kept": 1, "quoted": 1}
    assert c["countries"] == {"given": 1, "kept": 1, "quoted": 0}             # a bad quote is counted, not dropped
    assert c["step"] == {"given": 1, "kept": 1, "quoted": 1}
    assert a["goods"][0]["codes"] == ["8703.23.01", "8703.99.99", "8711"]      # the answer itself is not changed


def test_parts_cut_long_sections_and_give_later_parts_context():
    body = "\n".join(f"line {i} " + "x" * 50 for i in range(60))             # about 3,500 characters
    annex = "ANNEX II\nNote: not covered by the duties.\n" + "\n".join(f"{i:04d}.10.00 thing" for i in range(1, 400))
    secs = [rd.Section("document", body), rd.Section("attachment Annex-II.pdf", annex)]
    ps = rd.parts("fr:x", secs, limit=4000, context=100, attachment_context=40)
    assert [p.index for p in ps] == list(range(1, len(ps) + 1)) and all(p.of == len(ps) for p in ps)
    assert ps[0].text.startswith("===== document =====")
    assert "[This is part" not in ps[0].text
    later = ps[2]
    assert later.text.startswith(f"[This is part 3 of {len(ps)} of document fr:x. For context only")
    assert "attachment Annex-II.pdf (continued)" in later.text
    assert "[For context only, attachment Annex-II.pdf begins:]\nANNEX II\nNote: not covered" in later.text
    # every line of the input is read once, outside the context blocks
    read = "".join(p.text.split("[end of context]")[-1] for p in ps)
    assert all(f"{i:04d}.10.00 thing" in read for i in range(1, 400))


def test_parts_pack_short_sections_together():
    secs = [rd.Section("document", "a" * 100), rd.Section("attachment A.pdf", "b" * 100)]
    ps = rd.parts("wh:y", secs, limit=1000)
    assert len(ps) == 1
    assert "===== attachment A.pdf =====" in ps[0].text


def test_merge_takes_the_step_of_the_first_part_and_joins_the_lists():
    a = answer(rates=[{"rate_percent": 25, "applies_to": "all", "status": "sets"}], notes="first")
    b = answer(step={"value": "none", "quote": ""}, rates=[{"rate_percent": 25, "applies_to": "All", "status": "sets"},
                                                           {"rate_percent": 10, "applies_to": "x", "status": "sets"}],
               goods=[{"role": "exempt", "codes": ["0508.00.00"]}], all_partners={"value": True, "quote": "all"},
               notes="second")
    m = rd.merge([a, b])
    assert m["step"]["value"] == "decides"
    assert [r["rate_percent"] for r in m["rates"]] == [25, 10]
    assert m["goods"] == [{"role": "exempt", "codes": ["0508.00.00"]}]
    assert m["all_partners"]["value"] is True
    assert m["notes"] == "first | second"
    assert rd.merge([]) == {}


def test_layout_keeps_lines_and_drops_markup():
    raw = ("<html><head><style>p {x}</style></head><body><pre>[[Page 14709]]\nDATES: Applicable\n"
           "April 3, 2025.\n\n\n\n<p>A &amp; B</p><table><tr><td>8703.23.01</td><td>2.5%</td></tr></table>")
    t = rd.layout(raw)
    assert "[[Page" not in t and "<" not in t and "{x}" not in t
    assert "DATES: Applicable\nApril 3, 2025." in t
    assert "\n\n\n" not in t
    assert "A & B" in t and "8703.23.01  2.5%" in t


def test_fingerprint_and_cache_key_change_with_what_they_cover():
    assert rd.fingerprint() == rd.fingerprint()
    assert rd.fingerprint(pdf=True) != rd.fingerprint()
    assert rd.fingerprint(model="gemini-3.5-flash-lite") != rd.fingerprint()
    k = rd.cache_key(rd.sha("text"), rd.MODEL, rd.fingerprint())
    assert k == rd.cache_key(rd.sha("text"), rd.MODEL, rd.fingerprint())
    assert k != rd.cache_key(rd.sha("text 2"), rd.MODEL, rd.fingerprint())


def test_ledger_refuses_calls_at_the_cap(tmp_path):
    led = rd.Ledger(tmp_path / "ledger.jsonl", cap=0.01)
    led.allow()
    led.add(doc_id="x", usd=0.006)
    led.allow()
    led.add(doc_id="y", usd=0.006)
    try:
        led.allow()
    except rd.BudgetExceeded:
        pass
    else:
        raise AssertionError("the ledger let a call through past its cap")
    assert led.total() == 0.012
    assert rd.usd("gemini-3.8-flash", 1_000_000, 0, 0, 0, "global") == 1.5
    assert round(rd.usd("gemini-3.8-flash", 0, 0, 1_000_000, 0, "us"), 4) == 8.25


# ---------------------------------------------------------------- reading-v2

TABLE = """Annex A. Effective with respect to goods entered on or after 12:01 a.m. eastern time on July 24, 2026:
Exporter   Margin (percent)
ABC Co. Ltd. . . . . . . . . 159.74
Vietnam-wide Entity ........... 511.16
9903.94.33 Automobile parts the product 10% 10% No change of the United Kingdom as provided for in
subdivision (q) of U.S. note 33 to this subchapter
The additional duty is 25 percent ad valorem. Requests are due May 13, 2025.
Annex II: 0101.21.00 0101.29.00 0102.21.00 9903.01.25 0201.10.05 0201.10.10. Annex III: 7206.10.00 7206.90.00."""


def test_the_pinned_fingerprints_of_the_pilots_readings():
    """The cached readings are filed under these: a change to a prompt, a schema or a part's size moves them, and
    the pilot's answers would be paid for again."""
    assert rd.fingerprint(version=rd.V1) == "a955d3db42c08d1d"
    assert rd.fingerprint(pdf=True, version=rd.V1) == "3e56eddc7e083ec5"
    assert rd.fingerprint(version=rd.V2) == "fc1d050db8f471dd"
    assert rd.fingerprint(version=rd.V3) == "0577011f96c8b105"
    assert rd.fingerprint(version=rd.V4) == "a9c6e05c9afe2b46"
    assert rd.PROMPT_VERSION == rd.V4


def test_quote_span_takes_table_leaders_cell_bars_and_gaps_in_order():
    flat = rd.Haystack(TABLE).flat
    assert rd.quote_span("ABC Co. Ltd. 159.74", flat)                         # leaders took the full stop with them
    assert rd.quote_span("Vietnam-wide Entity........... | 511.16", flat)     # a bar between cells is a gap
    assert rd.quote_span("additional duty ... 25 percent ad valorem", flat)
    assert rd.quote_span("25 percent ad valorem ... additional duty", flat) is None      # in order only
    assert rd.quote_span("on or after 12:01 a.m. ... Requests are due May 13, 2025", flat) is None   # too far apart
    assert rd.quote_span("duty", flat) is None                                # too short to prove anything
    assert rd.quote_span("additional duty is 30 percent", flat) is None


def test_quote_scattered_finds_a_table_row_the_text_mixes_and_nothing_else():
    flat = rd.Haystack(TABLE).flat
    row = "Automobile parts the product of the United Kingdom as provided for in subdivision (q) of U.S. note 33 | 10%"
    assert rd.quote_span(row, flat) is None
    assert rd.quote_scattered(row, flat)
    assert rd.quote_scattered(row.replace("10%", "15%"), flat) is None        # a word that is nowhere
    assert rd.quote_scattered(row.replace("United Kingdom", "European Union"), flat) is None
    assert rd.quote_scattered("10% 10% 10% No change", flat) is None          # a word twice must be there twice
    assert rd.quote_scattered("10% duty", flat) is None                       # too few words
    far = TABLE + " x" * 2000 + " European Union"
    assert rd.quote_scattered(row.replace("United Kingdom", "European Union"), rd.Haystack(far).flat) is None


def test_check2_holds_a_rate_and_a_date_to_their_own_quote():
    answer = {
        "goods": [{"role": "exempt", "first_code": "0101.21.00", "last_code": "0201.10.10", "codes": [], "quote": "Annex II"},
                  {"role": "covered", "first_code": "8703.23.01", "last_code": "8703.90.01", "codes": ["8704.10.00"]}],
        "countries": [{"country": "VN", "role": "subject", "quote": "Vietnam-wide Entity"}],
        "rates": [
            {"rate_percent": 25, "quote": "The additional duty is 25 percent ad valorem"},
            {"rate_percent": 511.16, "quote": "Vietnam-wide Entity | 511.16"},
            {"rate_percent": 10, "quote": "Automobile parts the product of the United Kingdom | 10%"},
            {"rate_percent": 50, "quote": "The additional duty is 25 percent ad valorem"},      # not in its quote
            {"rate_percent": 30, "quote": "The additional duty is 30 percent ad valorem"},      # not in the text
            {"rate_percent": 159.74, "quote": "Ltd. ABC Co. 159.74"},                           # no % and out of order
        ],
        "dates": [
            {"kind": "effective", "date": "2026-07-24", "quote": "on or after 12:01 a.m. eastern time on July 24, 2026"},
            {"kind": "comments_close", "date": "2025-05-13", "quote": "Requests are due"},      # beside its quote
            {"kind": "end", "date": "2026-07-24", "quote": "The additional duty is 25 percent"},  # nowhere near
            {"kind": "hearing", "date": "2026-08-01", "quote": "a hearing on August 1, 2026"},
            {"kind": "other", "date": "soon", "quote": "Requests are due"},
        ],
    }
    out = rd.check2(answer, rd.Haystack(TABLE))
    kept, counts = out["kept"], out["counts"]
    assert [g["role"] for g in kept["goods"]] == ["exempt"] and kept["goods"][0]["found_first"]
    assert counts["goods"] == {"given": 2, "kept": 1, "quoted": 1, "both_ends": 1}
    assert [r["rate_percent"] for r in kept["rates"]] == [25, 511.16, 10]
    assert [bool(r.get("loose")) for r in kept["rates"]] == [False, False, True]
    assert counts["rates"] == {"given": 6, "kept": 3, "quoted": 2, "marked": 2, "loose": 1}
    assert [(d["date"], bool(d.get("near"))) for d in kept["dates"]] == [("2026-07-24", False), ("2025-05-13", True)]
    assert counts["dates"] == {"given": 5, "kept": 2, "quoted": 2, "near": 1, "loose": 0}
    why = sorted((x["field"], x["why"]) for x in out["dropped"])
    assert why == [("dates", "date not in or near its quote"), ("dates", "not a date"), ("dates", "quote not in text"),
                   ("goods", "no code of the list in text"), ("rates", "number not in its quote"),
                   ("rates", "quote not in text"), ("rates", "quote not in text")]
    assert all("quote" in x for x in out["dropped"] if x["field"] != "goods")
    assert answer["rates"][2].get("loose") is None                            # the answer itself is not touched


def test_list_codes_reads_a_list_from_the_text_between_its_ends():
    lists = [{"role": "exempt", "first_code": "0101.21.00", "last_code": "0201.10.10", "codes": []},
             {"role": "covered", "first_code": "7206.10.00", "last_code": "7206.90.00", "codes": []},
             {"role": "exempt", "first_code": "0101.21.00", "last_code": "0102.21.00", "codes": []},    # given again
             {"role": "covered", "first_code": "8703.23.01", "last_code": "8703.90.01", "codes": []},   # not there
             {"role": "removed", "first_code": "0101.21.00", "last_code": "0201.10.10",
              "codes": ["0101.29.00", "9903.01.25"]}]                                                    # its own codes
    got = rd.list_codes(lists, TABLE)
    assert got[0] == ["0101.21.00", "0101.29.00", "0102.21.00", "0201.10.05", "0201.10.10"]   # chapter 99 is no good
    assert got[1] == ["7206.10.00", "7206.90.00"]
    assert got[2] == ["0101.21.00", "0101.29.00", "0102.21.00"]
    assert got[3] == []
    assert got[4] == ["0101.29.00"]


def test_merge2_joins_a_list_a_later_part_continues():
    a = {"all_partners": {"value": False, "quote": ""}, "notes": "one",
         "goods": [{"role": "exempt", "under_heading": "9903.01.32", "count": 30, "first_code": "0101.21.00",
                    "last_code": "0201.10.10", "codes": ["0101.21.00"]}],
         "countries": [{"country": "br", "role": "subject"}],
         "rates": [{"rate_percent": 40, "applies_to": "Products of Brazil", "status": "sets"}],
         "dates": [{"kind": "effective", "date": "2026-08-06", "what": "the duty"}]}
    b = {"all_partners": {"value": True, "quote": "all trading partners"}, "notes": "",
         "goods": [{"role": "exempt", "under_heading": "9903.01.32", "count": 25, "first_code": "0202.10.00",
                    "last_code": "0303.11.00", "codes": ["0202.10.00"], "continued": True},
                   {"role": "covered", "under_heading": "9903.01.77", "count": 2, "first_code": "7206.10.00",
                    "last_code": "7206.90.00", "codes": [], "continued": True}],     # nothing to continue: a list
         "countries": [{"country": "BR", "role": "subject"}, {"country": "CA", "role": "exempt"}],
         "rates": [{"rate_percent": 40, "applies_to": "products of  Brazil", "status": "sets"}],
         "dates": [{"kind": "effective", "date": "2026-08-06", "what": "The duty"}]}
    m = rd.merge2([a, b])
    assert m["all_partners"]["value"] is True and m["notes"] == "one"
    assert [(g["role"], g["count"], g["first_code"], g["last_code"]) for g in m["goods"]] == [
        ("exempt", 55, "0101.21.00", "0303.11.00"), ("covered", 2, "7206.10.00", "7206.90.00")]
    assert m["goods"][0]["codes"] == []                                       # past 40, the text gives the codes
    assert [c["country"] for c in m["countries"]] == ["br", "CA"]
    assert len(m["rates"]) == 1 and len(m["dates"]) == 1
    assert rd.merge2([]) == {}


def test_a_zero_rate_may_be_written_as_the_word():
    assert rd.rate_in_quote(0.0, "subject to the section 232 zero tariff") == (True, False)
    assert rd.rate_in_quote(0.0, "a zero percent ad valorem rate") == (True, True)
    assert rd.rate_in_quote(0.0, "duty-free treatment")[0] is False         # "Free" without a number is no rate
    assert rd.rate_in_quote(0.0, "the zeroing methodology")[0] is False


def test_a_date_of_publication_is_quoted_from_the_header_and_the_body():
    head = "Document fr:2025-1\nTitle: Notice of something\nSource: Federal Register\nPublished: March 7, 2025\n\n"
    hay = rd.Haystack(head + "Background. " + "x " * 400 + "This notice is effective on the date of publication.")
    answer = {"goods": [], "rates": [], "countries": [], "dates": [
        {"kind": "effective", "date": "2025-03-07", "what": "notice", "quote":
         "Published: March 7, 2025 ... effective on the date of publication"},
        {"kind": "effective", "date": "2025-03-07", "what": "notice", "quote":
         "Background ... effective on the date of publication"}]}
    out = rd.check2(answer, hay)
    assert [d["quote"][:9] for d in out["kept"]["dates"]] == ["Published"]
    assert rd.published_span("effective on the date of publication ... Published: March 7, 2025", hay.flat) is None


def test_an_email_address_and_its_obfuscation_read_alike():
    hay = rd.Haystack("Requests to appear should be emailed to\n[email protected] (DO NOT FILE ON EDIS) on or before noon")
    assert rd.quote_span("emailed to preliminaryconferences@usitc.gov (DO NOT FILE ON EDIS) on or before", hay.flat)


def test_a_table_row_whose_name_wraps_is_kept_loose():
    hay = rd.Haystack("Exporter  Margin  Cash deposit\nKumho P&B Chemicals Inc...........  7.60  7.59\n"
                      "Kukdo Chemical Co., Ltd/Kukdo  5.68  5.62\n Finechem \\10\\....................\n")
    answer = {"goods": [], "countries": [], "dates": [], "rates": [
        {"rate_percent": 5.68, "quote": "Kukdo Chemical Co., Ltd/Kukdo Finechem | 5.68 | 5.62"},
        {"rate_percent": 5.68, "quote": "Kukdo Chemical Co., Ltd/Kukdo Finechem 5.68"},       # not a row, no percent
        {"rate_percent": 9.99, "quote": "Kukdo Chemical Co., Ltd/Kukdo Finechem | 9.99"}]}   # a number not there
    out = rd.check2(answer, hay)
    assert [(r["rate_percent"], r.get("loose")) for r in out["kept"]["rates"]] == [(5.68, True)]
    assert rd.SYSTEM_V4 != rd.SYSTEM_V3 and "prehearing conference is other" in rd.SYSTEM_V4
