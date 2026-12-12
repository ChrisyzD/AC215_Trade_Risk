"""The next official date of a measure in process (step 3 of docs/official-verification/PLAN_V2.md): the dates a
notice sets, what closes each, a date that has passed with no document, a countervailing case aligned with its
antidumping companion, USITC's schedule, and a case Commerce renumbered."""

from datetime import UTC, date, datetime, timedelta

from test_official_build import Archive, _built, _notice

from trade_risk_registry.official import documents, measures, text as tx

WIDGETS = "Widgets From the People's Republic of China"


def at(*ymd) -> datetime:
    return datetime(*ymd, tzinfo=UTC)


# ---------------------------------------------------------------- reading a notice

def test_dates_a_notice_lists():
    body = ("SUMMARY: ... DATES: May 29, 2026: USTR will open the docket for submission of written comments. "
            "June 22, 2026: To be assured of consideration, submit requests to appear at the hearing, along with a "
            "summary of the testimony, by this date. July 6, 2026, at 11:59 p.m. EDT: Submit written comments by this "
            "date. July 7, 2026: The Section 301 Committee will convene a public hearing in the main hearing room, "
            "beginning at 10:00 a.m. If necessary, the hearing may continue on July 8, 2026. Seven calendar days after "
            "the last day of the public hearing: Submit post-hearing rebuttal comments. ADDRESSES: You should submit ...")
    section = tx.dates_section(body)
    assert section.startswith("May 29, 2026") and "ADDRESSES" not in section
    assert [(d["date"], d["kind"]) for d in tx.listed_dates(section)] == [
        ("2026-06-22", "hearing_requests_close"), ("2026-07-06", "comments_close"), ("2026-07-07", "hearing")]
    # a safeguard notice names comments and requests on one day: it is the comment deadline
    one = tx.listed_dates("June 1, 2026, at 11:59 p.m. EST: Deadline for submission of written comments, requests to "
                          "testify, and summaries of written testimony. June 16, 2026: The TPSC will hold a public hearing.")
    assert [(d["date"], d["kind"]) for d in one] == [("2026-06-01", "comments_close"), ("2026-06-16", "hearing")]
    assert tx.listed_dates("Comments may be submitted at any time but must be received by August 6, 2025.") == []
    assert tx.listed_dates("November 27, 2026: Comment period opens.") == []
    paged = tx.dates_section("DATES: January 14, 2027: The Section 301 Committee will convene a public [[Page 77283]] "
                             "hearing in Conference Rooms 1 and 2. ADDRESSES: ...")
    assert [(d["date"], d["kind"]) for d in tx.listed_dates(paged)] == [("2027-01-14", "hearing")]


def test_commerce_deadlines_stated_and_counted():
    def one(body, **kw):
        return [(d["kind"], d["date"], d["basis"]) for d in tx.commerce_deadlines(body, **kw)]

    start = "205(b)(1), unless postponed, we will make our preliminary determination no later than 140 days after the date of this initiation."
    assert one(start, applicable=date(2026, 5, 27)) == [
        ("commerce_preliminary", "2026-10-14", "140 days after the initiation on 2026-05-27")]
    assert one(start.replace("140", "65"), applicable=date(2026, 5, 28)) == [        # August 1 is a Saturday: Monday
        ("commerce_preliminary", "2026-08-03", "65 days after the initiation on 2026-05-28")]
    assert one(start) == []                                                          # no date to count from
    # a postponement states the day; the old deadline in its footnote is not it
    post = ("\\1\\ Currently, the preliminary determination is due no later than December 1, 2026. ... As a result, "
            "Commerce will issue its preliminary determination no later than January 20, 2027.")
    assert one(post) == [("commerce_preliminary", "2027-01-20", "stated")]
    ie = ("Commerce is postponing the due date for the preliminary determination of this investigation to 130 days "
          "after the date on which this investigation was initiated, i.e., September, 28, 2026.\\6\\ Pursuant to")
    assert one(ie) == [("commerce_preliminary", "2026-09-28", "stated")]
    assert one("The postponed deadline for the preliminary determinations is October 20, 2025.") == [
        ("commerce_preliminary", "2025-10-20", "stated")]
    assert one("Commerce will issue its preliminary determination no later than [[Page 38736]] October 14, 2025.") == [
        ("commerce_preliminary", "2025-10-14", "stated")]                             # a page mark inside the sentence
    # a preliminary determination counts from its publication (a postponed final) or from its signature
    late = ("Section 735(a)(2) of the Act provides that a final determination may be postponed until not later than "
            "135 days after the date of the publication of the preliminary determination if ... Accordingly, Commerce "
            "will make its final determination no later than 135 days after the date of publication of this "
            "preliminary determination.")
    assert one(late, published=date(2026, 10, 20)) == [
        ("commerce_final", "2027-03-04", "135 days after the publication of the preliminary determination on 2026-10-20")]
    signed = ("Accordingly, Commerce will make its final determination no later than 75 days after the signature date "
              "of this preliminary determination. ... Dated: November 4, 2026. Jane Doe, Assistant Secretary.")
    assert one(signed, published=date(2026, 11, 10)) == [                             # January 18, 2027: a Monday
        ("commerce_final", "2027-01-18", "75 days after the signature of the preliminary determination on 2026-11-04")]
    aligned = tx.commerce_deadlines("Consequently, the final CVD determination will be issued on the same date as the "
                                    "final LTFV determination, which is currently scheduled to be issued no later "
                                    "July 14, 2025, unless postponed.")                 # "than" is missing in the original
    assert [(d["date"], d["aligned"]) for d in aligned] == [("2025-07-14", True)]
    until = ("Commerce is postponing the deadline for issuing the final determination in the less-than-fair-value "
             "investigation of widgets from China until October 5, 2026, and is extending the provisional measures.")
    assert one(until) == [("commerce_final", "2026-10-05", "stated")]
    fixed = "This notice corrects the postponed deadline for the final determination from March 9, 2026, to March 2, 2026."
    assert one(fixed) == [("commerce_final", "2026-03-02", "stated")]


def test_case_renumbers():
    text = ("Correction 1 In the Federal Register of April 14, 2025, in FR Doc 2025-06285, on page 15544, in the first "
            "column, correct the case number from ``A-570- 203'' to ``A-570-207''. Correction 2 In the Federal Register "
            "of April 14, 2025, in FR Doc 2025-06284, on page 15555, correct the case number from ``C-570- 204'' to "
            "``C-570-208''.")
    assert tx.case_renumbers(text) == [{"doc": "2025-06285", "old": "A-570-203", "new": "A-570-207"},
                                       {"doc": "2025-06284", "old": "C-570-204", "new": "C-570-208"}]


def test_usitc_schedule_and_a_vote_recorded_without_determinations():
    rec = {"phase": "Preliminary", "status": "Completed", "subs": [{"determinations": [], "votes": ["Affirmative"]}],
           "dates": {"Start Date": "2026-05-07", "Hearing/Conf Start Date": "2026-05-28", "Vote Date": "2026-06-20",
                     "Determination Date": "2026-06-22"}, "orders": []}
    events = documents.ids_events(rec)
    assert events[-1] == {"date": "2026-06-20", "stage": "proposal", "what": "ITC preliminary vote: affirmative"}
    assert documents.ids_schedule(rec) == [
        {"date": "2026-05-28", "kind": "itc_conference", "what": "ITC staff conference (preliminary phase)"},
        {"date": "2026-06-22", "kind": "itc_determination", "what": "ITC preliminary determination due to Commerce"}]
    final = {"phase": "Final", "dates": {"Hearing/Conf Start Date": "2027-02-09", "Vote Date": "2027-03-30",
                                         "Determination Date": "2027-03-30"}}
    assert [x["kind"] for x in documents.ids_schedule(final)] == ["itc_hearing"]    # the day of the vote adds nothing


# ---------------------------------------------------------------- a case from its initiation to its final phase

def _widgets(tmp_path) -> Archive:
    a = Archive(tmp_path)
    counted = "unless postponed, we will make our preliminary determination no later than {} days after the date of this initiation."
    a.fr_doc("ita", _notice("2026-11000", f"{WIDGETS}: Initiation of Less-Than-Fair-Value Investigation", "2026-06-02",
                            docket_ids=["A-570-300"], dates="Applicable May 27, 2026."), counted.format(140))
    a.fr_doc("ita", _notice("2026-11001", f"{WIDGETS}: Initiation of Countervailing Duty Investigation", "2026-06-02",
                            docket_ids=["C-570-301"], dates="Applicable May 27, 2026."), counted.format(65))
    a.fr_doc("ita", _notice("2026-15000", f"{WIDGETS}: Postponement of Preliminary Determination in the Countervailing "
                                          "Duty Investigation", "2026-07-20", docket_ids=["C-570-301"]),
             "\\1\\ Currently, the preliminary determination is due no later than July 31, 2026. As a result, Commerce "
             "will issue its preliminary determination no later than October 5, 2026.")
    a.fr_doc("ita", _notice("2026-19000", f"{WIDGETS}: Preliminary Affirmative Countervailing Duty Determination and "
                                          "Alignment of Final Determination With Final Antidumping Duty Determination",
                            "2026-10-09", docket_ids=["C-570-301"]),
             "Consequently, the final CVD determination will be issued on the same date as the final LTFV "
             "determination, which is currently scheduled to be issued no later than December 28, 2026, unless postponed.")
    a.fr_doc("ita", _notice("2026-20000", f"{WIDGETS}: Preliminary Affirmative Determination of Sales at Less Than Fair "
                                          "Value, Postponement of Final Determination, and Extension of Provisional "
                                          "Measures", "2026-10-20", docket_ids=["A-570-300"]),
             "Accordingly, Commerce will make its final determination no later than 135 days after the date of "
             "publication of this preliminary determination.")
    sub = [{"number": "701-900", "country": "China", "category": "CVD", "determinations": [], "votes": ["Affirmative"]},
           {"number": "731-1900", "country": "China", "category": "AD", "determinations": [], "votes": ["Affirmative"]}]
    base = {"case_id": 9100, "number": "701-TA-900", "type": "Import Injury", "categories": ["AD", "CVD"],
            "countries": ["China"], "topic": "Widgets", "orders": [], "hts": []}
    a.usitc([{**base, "investigation_id": 9101, "phase": "Preliminary", "status": "Completed",
              "title": "Widgets from China (Preliminary)", "subs": [{**s, "phase": "Preliminary"} for s in sub],
              "dates": {"Start Date": "2026-05-07", "Hearing/Conf Start Date": "2026-05-28", "Vote Date": "2026-06-20"}},
             {**base, "investigation_id": 9102, "phase": "Final", "status": "Active", "title": "Widgets from China (Final)",
              "subs": [{**s, "phase": "Final", "votes": []} for s in sub],
              "dates": {"Start Date": "2026-10-09", "Commerce Preliminary CVD Determination Date": "2026-10-09",
                        "Hearing/Conf Start Date": "2027-02-09", "Vote Date": "2027-03-30",
                        "Determination Date": "2027-04-12"}}])
    a.save()
    return a


def _case(tmp_path, when: datetime) -> tuple[dict, dict]:
    ms = _built(tmp_path, when)
    return ms["adcvd-a-570-300"], ms["adcvd-c-570-301"]


def _open(m: dict) -> list[tuple[str, str, str]]:
    return [(e["kind"], e["date"], e["status"]) for e in m["dates"] if e["status"] != "closed"]


def test_an_investigation_says_when_its_next_determination_is_due(tmp_path):
    _widgets(tmp_path)
    ad, cvd = _case(tmp_path, at(2026, 7, 1))
    assert (ad["next_date"], ad["next_date_kind"], ad["next_date_label"]) == (
        "2026-10-14T23:59:00+00:00", "commerce_preliminary", "Commerce's preliminary determination due")
    assert cvd["next_date"][:10] == "2026-07-31" and cvd["passed_date"] is None
    counted = next(e for e in cvd["dates"] if e["kind"] == "commerce_preliminary")
    assert (counted["basis"], counted["doc_id"]) == ("65 days after the initiation on 2026-05-27", "fr:2026-11001")
    assert ("itc_conference", "2026-05-28", "closed") in [(e["kind"], e["date"], e["status"]) for e in ad["dates"]]
    # a postponement replaces the deadline it postpones
    _, cvd = _case(tmp_path, at(2026, 8, 5))
    assert cvd["next_date"][:10] == "2026-10-05" and _open(cvd) == [("commerce_preliminary", "2026-10-05", "upcoming")]
    first = next(e for e in cvd["dates"] if e["date"] == "2026-07-31")
    assert (first["status"], first["closed_by"]) == ("closed", "fr:2026-15000")


def test_a_determination_not_printed_yet_is_due_not_passed(tmp_path):
    """Commerce signs on the day and the Federal Register prints days later: inside the grace the date is due, with no
    notice printed yet."""
    _widgets(tmp_path)
    ad, cvd = _case(tmp_path, at(2026, 10, 7))
    assert cvd["next_date"] is None and cvd["stage"] == "proposal" and cvd["passed_date"] is None
    assert (cvd["due_date"], cvd["due_date_kind"], cvd["due_date_label"], cvd["due_date_note"], cvd["due_until"]) == (
        "2026-10-05T23:59:00+00:00", "commerce_preliminary", "Commerce's preliminary determination due",
        "no notice printed yet", "2026-10-13T23:59:00+00:00")
    assert _open(cvd) == [("commerce_preliminary", "2026-10-05", "due")]
    assert ad["due_date"] is None and ad["passed_date"] is None and ad["next_date"][:10] == "2026-10-14"
    # the determination settles it, and sets the next one
    _, cvd = _case(tmp_path, at(2026, 10, 15))
    assert cvd["passed_date"] is None and cvd["due_date"] is None
    due = next(e for e in cvd["dates"] if e["date"] == "2026-10-05")
    assert (due["status"], due["closed_by"]) == ("closed", "fr:2026-19000")
    assert ("commerce_final", "2026-12-28", "upcoming") in _open(cvd)


def test_an_aligned_countervailing_case_follows_its_antidumping_companion(tmp_path):
    _widgets(tmp_path)
    ad, cvd = _case(tmp_path, at(2026, 11, 1))
    for m in (ad, cvd):                           # the antidumping notice of October 20 moved both finals to March 4
        final = [e for e in m["dates"] if e["kind"] == "commerce_final" and e["status"] != "closed"]
        assert [(e["date"], e["doc_id"]) for e in final] == [("2027-03-04", "fr:2026-20000")]
        assert (m["next_date"][:10], m["next_date_kind"]) == ("2027-02-09", "itc_hearing")      # USITC's hearing is first
        assert ("itc_vote", "2027-03-30", "upcoming") in _open(m) and ("itc_determination", "2027-04-12", "upcoming") in _open(m)
    stated = next(e for e in cvd["dates"] if e["date"] == "2026-12-28")
    assert (stated["status"], stated["closed_by"]) == ("closed", "fr:2026-20000")
    assert next(e for e in cvd["dates"] if e["date"] == "2027-03-04")["basis"].startswith("with the antidumping case: 135 days")
    # March 4 passes with no final determination: the vote is next; the deadline is due for eight days, then passed
    ad, cvd = _case(tmp_path, at(2027, 3, 10))
    for m in (ad, cvd):
        assert (m["next_date_kind"], m["due_date_kind"], m["due_date"][:10], m["passed_date"]) == (
            "itc_vote", "commerce_final", "2027-03-04", None)
        assert ("itc_hearing", "2027-02-09", "closed") in [(e["kind"], e["date"], e["status"]) for e in m["dates"]]
    ad, cvd = _case(tmp_path, at(2027, 3, 13))
    for m in (ad, cvd):
        assert (m["next_date_kind"], m["passed_date_kind"], m["passed_date"][:10], m["due_date"]) == (
            "itc_vote", "commerce_final", "2027-03-04", None)
        assert m["passed_date_label"] == "Commerce's final determination was due"
    # the USITC's own dates take its grace: a vote held on March 30 and not yet in its file is due, not passed
    ad, _ = _case(tmp_path, at(2027, 4, 2))
    assert (ad["due_date_kind"], ad["due_date"][:10], ad["due_date_note"]) == ("itc_vote", "2027-03-30", "no result printed yet")
    assert ad["passed_date_kind"] == "commerce_final"


def test_a_renumbered_case_stays_one_measure(tmp_path):
    """Commerce gave an initiation a case number already in use and corrected it a month later: the later notices
    carry the new number. One measure, and the id it was first published under still resolves."""
    a = Archive(tmp_path)
    a.fr_doc("ita", _notice("2025-06285", f"{WIDGETS}: Initiation of Less-Than-Fair-Value Investigation", "2025-04-14",
                            docket_ids=["A-570-203"], dates="Applicable April 7, 2025."))
    a.fr_doc("ita", _notice("2025-08975", "Less-Than-Fair Value Investigation of Widgets From the People's Republic of "
                                          "China; Correction", "2025-05-20", docket_ids=["A-570-207"]),
             "Correction 1 In the Federal Register of April 14, 2025, in FR Doc 2025-06285, on page 15544, in the first "
             "column, correct the case number from ``A-570- 203'' to ``A-570-207''.")
    a.fr_doc("ita", _notice("2025-16566", f"{WIDGETS}: Preliminary Affirmative Determination of Sales at Less Than Fair "
                                          "Value", "2025-08-28", docket_ids=["A-570-207"]))
    a.save()
    ms = _built(tmp_path)
    assert list(ms) == ["adcvd-a-570-207"] and ms["adcvd-a-570-207"]["aliases"] == ["adcvd-a-570-203"]
    assert [e["doc_id"] for e in ms["adcvd-a-570-207"]["timeline"]] == ["fr:2025-06285", "fr:2025-16566"]
    assert list(_built(tmp_path, at(2025, 5, 1))) == ["adcvd-a-570-203"]             # before the correction


# ---------------------------------------------------------------- comment deadlines and hearings

def test_a_hearing_and_its_deadlines_until_the_next_step(tmp_path):
    a = Archive(tmp_path)
    subject = "Vietnam's Acts, Policies, and Practices Related to Widget Subsidies"
    a.fr_doc("ustr", _notice("2026-11296", f"Notice of Determination and Request for Comments Concerning Proposed Action "
                                           f"Pursuant to Section 301: {subject}", "2026-06-05",
                             docket_ids=["Docket No. USTR-2026-0364"], dates="June 22, 2026: To be assured of consideration"),
             "SUMMARY: ... DATES: June 22, 2026: To be assured of consideration, submit requests to appear at the "
             "hearing, along with a summary of the testimony, by this date. July 6, 2026: Submit written comments by "
             "this date. July 7, 2026: The Section 301 Committee will convene a public hearing. ADDRESSES: Submit ...")
    a.fr_doc("ustr", _notice("2026-21000", f"Notice of Action: {subject}", "2026-10-13",
                             docket_ids=["Docket No. USTR-2026-0364"]))
    a.save()
    m = _built(tmp_path, at(2026, 6, 10))["s301-ustr-2026-0364"]
    assert (m["next_date"], m["next_date_kind"]) == ("2026-06-22T23:59:00+00:00", "hearing_requests_close")
    assert _open(m) == [("hearing_requests_close", "2026-06-22", "upcoming"), ("comments_close", "2026-07-06", "upcoming"),
                        ("hearing", "2026-07-07", "upcoming")]
    m = _built(tmp_path, at(2026, 8, 1))["s301-ustr-2026-0364"]          # all three are over, nothing has followed
    assert m["next_date"] is None
    assert (m["passed_date"][:10], m["passed_date_kind"], m["passed_date_label"]) == (
        "2026-07-07", "hearing", "public hearing was scheduled")
    m = _built(tmp_path, at(2026, 12, 1))["s301-ustr-2026-0364"]         # the action followed: nothing is awaited
    assert m["passed_date"] is None and m["next_date"] is None
    assert {(e["status"], e["closed_by"]) for e in m["dates"]} == {("closed", "fr:2026-21000")}


def test_the_grace_is_read_from_the_record_s_own_history():
    """print_delays: of the dates the agency's own notice closed after their day, the delays up to the first gap of a
    week are the printing; the grace is the first whole day past the longest of them."""
    def closed(kind, day, by, days):
        at = measures.ts(day + "T23:59:00+00:00")
        return {"kind": kind, "date": day, "at": measures.iso(at), "status": "closed", "closed_by": by,
                "closed_at": measures.iso(at + timedelta(days=days))}
    rows = [{"dates": [closed("commerce_preliminary", "2026-03-02", "fr:1", 4.5),
                       closed("commerce_final", "2026-04-01", "fr:2", 7.6),
                       closed("commerce_final", "2026-05-01", "fr:3", 18.0),     # a decision taken late
                       closed("commerce_final", "2026-06-01", "fr:4", 2.0),      # ... the USITC's notice: not Commerce's
                       closed("itc_determination", "2026-06-01", "fr:5", 3.0)]},
            {"dates": [closed("commerce_preliminary", "2026-03-02", "fr:1", 4.5)]}]       # the same notice, another case
    docs = [{"doc_id": "fr:1", "agency": "ita"}, {"doc_id": "fr:2", "agency": "ita"}, {"doc_id": "fr:3", "agency": "ita"},
            {"doc_id": "fr:4", "agency": "itc"}, {"doc_id": "fr:5", "agency": "itc"}]
    got = measures.print_delays(rows, docs)
    assert got["ita"] == {"closed_after_the_day": 3, "printing": 2, "longest_printing_days": 7.6,
                          "next_after_the_gap_days": 18.0, "grace_days": 8, "in_use": [8]}
    assert got["itc"]["printing"] == 1 and got["itc"]["in_use"] == [9]          # fr:4 closes no USITC date here


def test_a_comment_deadline_from_the_api_field(tmp_path):
    a = Archive(tmp_path)
    a.fr_doc("bis", _notice("2025-13100", "Notice of Request for Public Comments on Section 232 National Security "
                                          "Investigation of Imports of Polysilicon and Its Derivatives", "2025-07-16",
                            comments_close_on="2025-08-06"))
    a.save()
    m = _built(tmp_path, at(2025, 7, 20))["s232-fr-2025-13100"]
    assert (m["next_date"], m["next_date_kind"], m["next_date_label"]) == (
        "2025-08-06T23:59:00+00:00", "comments_close", "comments close")
    m = _built(tmp_path, at(2025, 9, 1))["s232-fr-2025-13100"]
    assert m["next_date"] is None and (m["passed_date"][:10], m["passed_date_label"]) == ("2025-08-06", "comments closed")
