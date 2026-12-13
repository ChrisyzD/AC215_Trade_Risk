"""Classification rules: instrument, stage and role of Federal Register, White House and CBP documents."""

from trade_risk_registry.official import classify

PROC_232 = ("BY THE PRESIDENT OF THE UNITED STATES OF AMERICA A PROCLAMATION ... NOW, THEREFORE, I, DONALD J. TRUMP, by "
            "the authority vested in me by the Constitution and the laws of the United States, including section 232 "
            "of the Trade Expansion Act of 1962, section 604 of the Trade Act of 1974, and section 301 of title 3, "
            "United States Code, do hereby proclaim as follows: an additional ad valorem duty of 25 percent ...")
EO_IEEPA = ("By the authority vested in me by the Constitution and the laws of the United States of America, including "
            "the International Emergency Economic Powers Act (50 U.S.C. 1701 et seq.), it is hereby ordered: articles "
            "of Canada shall be subject to an additional 25 percent ad valorem rate of duty.")


def test_presidential_roots_members_and_endings():
    root = classify.presidential("Proclamation", "Adjusting Imports of Polysilicon and Its Derivatives Into the United "
                                                 "States", PROC_232)
    assert (root["instrument"], root["stage"], root["role"]) == ("s232", "passed", "root")
    member = classify.presidential("Proclamation", "Temporary Suspension of Additional Duties To Offset Canadian "
                                                   "Discrimination", PROC_232.replace("section 232", "section 338"))
    assert (member["instrument"], member["stage"], member["role"]) == ("s338", "passed", "member")
    ended = classify.presidential("Executive Order", "Ending Certain Tariff Actions", EO_IEEPA)
    assert (ended["stage"], ended["role"]) == ("ended", "member")
    directive = classify.presidential("Executive Order", "Addressing the Threat to National Security From Imports of "
                                                         "Copper", PROC_232)
    assert (directive["stage"], directive["role"]) == ("proposal", "root")


def test_presidential_out_of_scope():
    assert classify.presidential("Proclamation", "World Trade Week, 2025", PROC_232)["instrument"] is None
    assert classify.presidential("Executive Order", "Advancing Women's Health", "it is hereby ordered: research")[
        "rule"] == "out.no_trade_authority"
    memo = classify.presidential("Memorandum", "Reciprocal Trade and Tariffs", EO_IEEPA)
    assert (memo["stage"], memo["role"]) == ("procedural", "member")
    action = classify.presidential("Memorandum", "Actions by the United States in the Investigations Under Section 301 "
                                                 "of the Trade Act of 1974", "authority vested in me ... including "
                                                 "section 301 of the Trade Act of 1974, it is hereby directed: duties "
                                                 "on products of China")
    assert (action["instrument"], action["stage"], action["role"]) == ("s301", "passed", "root")


def test_duties_that_are_not_customs_duties_are_out_of_scope():
    """An order under IEEPA that is not about imports: the word 'duties' there is a person's or an agency's (the
    order on cybersecurity of January 2025, the end of the Syria sanctions of June 2025)."""
    ieepa = ("By the authority vested in me as President by the Constitution and the laws of the United States of "
             "America, including the International Emergency Economic Powers Act (50 U.S.C. 1701 et seq.), it is "
             "hereby ordered: ")
    for body in ("agencies shall adopt role-based access controls, least privilege, and separation of duties.",
                 "This order shall not affect any proceeding based on any act committed prior to July 1, 2025, or any "
                 "rights or duties that matured or penalties that were incurred prior to that date."):
        out = classify.presidential("Executive Order", "Providing for the Revocation of Syria Sanctions", ieepa + body)
        assert (out["instrument"], out["rule"]) == (None, "out.no_duty_language")
    for body in ("all articles of Brazil shall be subject to an additional ad valorem rate of duty of 40 percent.",
                 "the duties imposed by Executive Order 14257 shall not apply to such articles.",
                 "products of India shall be subject to the duties described in section 2 of this order.",
                 "antidumping duties and countervailing duties continue to apply."):
        assert classify.presidential("Executive Order", "Addressing Threats to the United States", ieepa + body)[
            "instrument"] == "ieepa"


def test_product_phrase_and_words():
    assert classify.product_phrase("Adjusting Imports of Polysilicon and Its Derivatives Into the United States") == \
        "Polysilicon and Its Derivatives"
    assert classify.product_phrase("Further Adjusting the Tariff Regimes for Imports of Aluminum, Steel, and Copper") == \
        "Aluminum, Steel, and Copper"
    assert classify.product_words("Automobiles and Automobile Parts") == frozenset({"automobile"})


def test_ita_stages():
    def ita(title, dockets=("A-570-198",)):
        r = classify.ita({"title": title, "docket_ids": list(dockets)})
        return r["instrument"], r["stage"]

    assert ita("Steel Fencing From the People's Republic of China: Initiation of Less-Than-Fair-Value Investigation") == \
        ("adcvd", "proposal")
    assert ita("Steel Fencing From China: Preliminary Affirmative Determination of Sales at Less Than Fair Value, "
               "Postponement of Final Determination, and Extension of Provisional Measures") == ("adcvd", "proposal")
    assert ita("Steel Fencing From China: Postponement of Preliminary Determination in the Less-Than-Fair-Value "
               "Investigation") == ("adcvd", "procedural")
    assert ita("Steel Fencing From China: Final Affirmative Determination of Sales at Less Than Fair Value") == \
        ("adcvd", "passed")
    assert ita("Steel Fencing From China: Antidumping Duty Order") == ("adcvd", "in_force")
    assert ita("Steel Fencing From China: Final Negative Determination of Sales at Less Than Fair Value") == \
        ("adcvd", "ended")
    assert ita("Steel Fencing From China: Final Results of Antidumping Duty Administrative Review") == (None, None)
    assert ita("Steel Fencing From China: Antidumping Duty Order", dockets=()) == (None, None)


def test_a_finding_on_critical_circumstances_is_not_the_determination():
    """Eleven affirmative finals of 2025 and 2026 were read as terminations for the words 'Final Negative' in
    'Final Negative Determination of Critical Circumstances'."""
    def ita(title):
        r = classify.ita({"title": title, "docket_ids": ["A-201-862"]})
        return r["stage"], r.get("stage_rule")

    fair = "Certain Glass Wine Bottles From Mexico: Final Affirmative Determination of Sales at Less Than Fair Value"
    assert ita(f"{fair} and Final Negative Determination of Critical Circumstances") == ("passed", "ita.final_affirmative")
    assert ita("Certain Epoxy Resins From the Republic of Korea: Final Affirmative Countervailing Duty Determination "
               "and Final Negative Critical Circumstances Determination") == ("passed", "ita.final_affirmative")
    assert ita(f"{fair} and Final Affirmative Determination of Critical Circumstances, in Part") == (
        "passed", "ita.final_affirmative")
    # a negative final stays one, whatever it finds on critical circumstances
    assert ita("Ceramic Tile From India: Final Negative Determination of Sales at Less Than Fair Value and Final "
               "Negative Determination of Critical Circumstances") == ("ended", "ita.termination")
    assert ita("Paper File Folders From Cambodia: Final Negative Determination of Sales at Less Than Fair Value") == (
        "ended", "ita.termination")
    assert ita("Widgets From China: Preliminary Affirmative Determination of Sales at Less Than Fair Value, Preliminary "
               "Negative Determination of Critical Circumstances, and Postponement of Final Determination") == (
        "proposal", "ita.preliminary")
    # a notice on critical circumstances alone is a step of the case, not its preliminary determination
    for alone in ("Preliminary Affirmative Determination of Critical Circumstances, in Part, in the Countervailing Duty "
                  "Investigation", "Preliminary Affirmative Determination, in Part, of Critical Circumstances",
                  "Preliminary Negative Critical Circumstances Determination in the Less-Than-Fair-Value Investigation"):
        assert ita(f"Widgets From China: {alone}") == ("procedural", "ita.critical_circumstances")


def test_bis_ustr_cbp_csms():
    inv = classify.bis({"title": "Notice of Request for Public Comments on Section 232 National Security Investigation "
                                 "of Imports of Polysilicon and Its Derivatives", "type": "Notice"})
    assert (inv["instrument"], inv["stage"], inv["role"]) == ("s232", "proposal", "root")
    rule = classify.bis({"title": "Additions to the Entity List", "type": "Rule"})
    assert (rule["instrument"], rule["stage"]) == ("export_control", "passed")
    assert classify.bis({"title": "Technical Advisory Committee; Notice of Partially Closed Meeting",
                         "type": "Notice"})["instrument"] is None
    ustr = classify.ustr({"title": "Notice of Action in the Section 301 Investigation of Brazil's Acts, Policies, and "
                                   "Practices", "abstract": "", "action": ""}, "")
    assert (ustr["instrument"], ustr["stage"]) == ("s301", "passed")
    assert classify.cbp({"title": "Accreditation of Laboratory", "type": "Notice"}, "")["instrument"] is None
    msg = classify.csms("CSMS # 70314289 - Further Modifying Section 338 Additional Duties on Certain Goods of Canada",
                        "heading 9903.03.14")
    assert (msg["instrument"], msg["stage"], msg["role"]) == ("s338", "in_force", "join_only")
    assert classify.csms("CSMS # 70566355 - Information: Quota Bulletin 27-217 2027 Chocolate Crumb", "")[
        "instrument"] is None


def test_itc_notices():
    body = ("[Investigation Nos. 701-TA-754 and 731-TA-1732 (Final)] Determinations On the basis of the record, the "
            "Commission determines that an industry in the United States is materially injured by reason of imports "
            "of temporary steel fencing from China. Background ...")
    r = classify.itc({"title": "Temporary Steel Fencing From China; Determinations"}, body)
    assert (r["instrument"], r["stage"], r["role"]) == ("adcvd", "passed", "join_only")
    # the title often leaves 'Determinations' out, and the text is one line: the heading is found by what follows it
    plain = {"title": "Temporary Steel Fencing From China"}
    assert classify.itc(plain, body)["stage_rule"] == "itc.final_determination_affirmative"
    negative = ("[Investigation Nos. 731-TA-1662-1663 (Final)] Glass Wine Bottles From China and Mexico Determinations "
                "On the basis of the record \\1\\ developed in the subject investigations, the United States "
                "International Trade Commission determines that an industry in the United States is not materially "
                "injured or threatened with material injury by reason of imports of glass wine bottles from China and "
                "Mexico. Background ...")
    r = classify.itc({"title": "Glass Wine Bottles From China and Mexico"}, negative)
    assert (r["stage"], r["stage_rule"]) == ("ended", "itc.final_determination_negative")
    schedule = "[Investigation Nos. 701-TA-754 and 731-TA-1732 (Final)] ... the Commission scheduled the final phase ..."
    assert classify.itc(plain, schedule)["stage"] == "procedural"
    # two printed variants of the header: no opening bracket, and 'Inv. No.'
    chile = ("INTERNATIONAL TRADE COMMISSION Investigation No. 731-TA-1661 (Final)] Glass Wine Bottles From Chile; "
             "Termination of Investigation ... (Investigation No. 731-TA-1661 (Final)) is terminated.")
    r = classify.itc({"title": "Glass Wine Bottles From Chile; Termination of Investigation"}, chile)
    assert (r["stage"], r["stage_rule"]) == ("ended", "itc.termination")
    assert classify.ITC_HEADER.search(chile).group(1) == "731-TA-1661"
    closed = "[Inv. No. 701-TA-768 (Final)] Steel Concrete Reinforcing Bar From Algeria; Closure of Investigation ..."
    r = classify.itc({"title": "Steel Concrete Reinforcing Bar From Algeria; Closure of Investigation"}, closed)
    assert (r["stage"], r["stage_rule"]) == ("ended", "itc.termination")
    review = "[Investigation No. 731-TA-1114 (Third Review)] Steel Nails From China ..."
    assert classify.itc({"title": "Steel Nails From China"}, review)["rule"] == "out.itc_no_header"
    safeguard = classify.itc({"title": "Quartz Surface Products: Institution and Scheduling of Safeguard "
                                       "Investigation"}, "")
    assert (safeguard["instrument"], safeguard["stage"]) == ("s201", "proposal")
    assert classify.itc({"title": "Certain Video Devices; Institution of Investigation (Section 337)"}, "")[
        "instrument"] is None


def test_wants_text():
    assert classify.wants_text({"subtype": "Proclamation", "title": "Adjusting Imports of Copper"}, "president")
    assert not classify.wants_text({"subtype": "Proclamation", "title": "National Seafood Month, 2026"}, "president")
    assert not classify.wants_text({"subtype": "Notice", "title": "Continuation of the National Emergency"}, "president")


def test_bis_rule_under_a_proclamation_is_section_232():
    r = classify.bis({"title": "Measures To Restrict Stockpiling of Polysilicon and Polysilicon Derivatives Under "
                               "Proclamation 11052", "type": "Rule"})
    assert (r["instrument"], r["stage"], r["role"]) == ("s232", "passed", "member")


def test_ustr_press_releases():
    """A release is read when its headline announces a Section 301 step; only a new investigation may start a
    measure, and the stage is the lowest the headline supports."""
    start = classify.ustr_release("USTR Announces Initiation of Section 301 Investigation of Freedonia’s Acts, "
                                  "Policies, and Practices Related to Widgets")
    assert (start["instrument"], start["stage"], start["role"], start["kinds"]) == ("s301", "proposal", "root", ["initiated"])
    action = classify.ustr_release("USTR Announces Section 301 Action on Freedonia’s Widget Practices")
    assert (action["stage"], action["role"], action["kinds"]) == ("passed", "join_only", ["final"])
    both = classify.ustr_release("USTR Modifies Section 301 Action and Proposes Further Action on Sylvanian Ships")
    assert both["stage"] == "proposal" and set(both["kinds"]) == {"modified", "proposed"}
    assert classify.ustr_release("USTR Extends Exclusions From Section 301 Tariffs on Sylvania")["stage"] == "procedural"
    for out in ("American Farmers Applaud Section 301 Action on Freedonia",                 # a reaction
                "Statement by the Ambassador on the Section 301 Determination",             # a statement
                "USTR Releases 2026 Special 301 Report on Intellectual Property",           # another law
                "USTR Seeks Public Comment on Section 301 Investigation of Sylvania’s Technology Transfer",
                "USTR Announces Trade Deal With Freedonia"):
        r = classify.ustr_release(out)
        assert r["instrument"] is None and r["rule"] == "out.ustr_release" and not classify.ustr_release_wanted(out)


def test_release_and_notice_name_the_same_kind_of_step():
    assert "initiated" in classify.notice_kinds("Initiation of Section 301 Investigation and Request for Public "
                                                "Comments: Freedonia's Acts, Policies, and Practices Related to Widgets")
    assert "final" in classify.notice_kinds("Notice of Implementation of Actions: Freedonia's Acts, Policies, and Practices")
    a = classify.subject_words("USTR Announces Initiation of Section 301 Investigation of Freedonia’s Acts, "
                               "Policies, and Practices Related to Widgets")
    assert a == classify.subject_words("Initiation of Section 301 Investigation and Request for Public Comments: "
                                       "Freedonia's Acts, Policies, and Practices Related to Widget") == {"freedonia", "widget"}


def test_ustr_notices_by_subject_and_in_a_safeguard_case():
    # a notice of action that never says "Section 301": its title names the investigation by subject
    act = classify.ustr({"title": "Notice of Action: Freedonia's Acts, Policies, and Practices Related to Labor Rights",
                         "abstract": "", "action": "Notice."}, "")
    assert (act["instrument"], act["rule"], act["stage"]) == ("s301", "in.title_301_subject", "passed")
    impl = classify.ustr({"title": "Notice of Implementation of Actions in the Section 301 Investigation of Sylvania",
                          "abstract": "", "action": ""}, "")
    assert (impl["stage"], impl["role"], impl["stage_rule"]) == ("passed", "root", "final.title_implementation_of_action")
    # USTR's step in a Section 201 case: comments and a hearing on the President's action; a member, never a root
    hearing = classify.ustr({"title": "Request for Comments and Public Hearing About the Administration's Action "
                                      "Following a Determination of Import Injury With Regard to Granite Slabs"}, "")
    assert (hearing["instrument"], hearing["stage"], hearing["role"]) == ("s201", "proposal", "member")
    late = classify.ustr({"title": "Notice of Extended Deadline for Written Responses About the Administration's Action "
                                   "Following a Determination of Import Injury With Regard to Granite Slabs"}, "")
    assert (late["instrument"], late["stage"]) == ("s201", "procedural")
    assert classify.wants_text({"title": "Request for Comments About the Administration's Action Following a "
                                         "Determination of Import Injury With Regard to Granite Slabs"}, "ustr")


def test_itc_safeguard_notices_by_docket():
    """A safeguard notice is titled by its product alone: the docket carries the investigation number."""
    docket = ["Investigation No. TA-201-99"]
    inst = classify.itc({"title": "Granite Slabs; Institution of Investigation, Scheduling of Public Hearings, and "
                                  "Determination That the Investigation Is Extraordinarily Complicated",
                         "docket_ids": docket}, "")
    assert (inst["instrument"], inst["stage"], inst["role"], inst["stage_rule"]) == (
        "s201", "proposal", "root", "itc_201.institution")           # "Determination" is not a "Termination"
    report = classify.itc({"title": "Granite Slabs", "docket_ids": docket},
                          "The Commission determined that granite slabs are being imported in such increased "
                          "quantities ... \\1\\ Commissioner X made a negative determination.")
    assert (report["stage"], report["role"], report["stage_rule"]) == ("proposal", "member", "itc_201.report")
    negative = classify.itc({"title": "Granite Slabs", "docket_ids": docket},
                            "the Commission determines that granite slabs are not being imported into the United "
                            "States in such increased quantities as to be a substantial cause of serious injury")
    assert (negative["stage"], negative["stage_rule"]) == ("ended", "itc_201.negative_determination")
    assert classify.itc({"title": "Granite Slabs; Termination of Investigation", "docket_ids": docket}, "")["stage"] == "ended"
    after = classify.itc({"title": "Solar Cells: Monitoring Developments in the Domestic Industry",
                          "docket_ids": ["Investigation No. TA-204-14"]}, "")
    assert (after["instrument"], after["stage"], after["role"]) == ("s201", "procedural", "member")
    assert classify.itc({"title": "Practice and Procedure: Rules of General Application", "docket_ids": docket}, "")[
        "instrument"] is None


def test_product_of_an_investigation_title():
    assert classify.product_phrase("Notice of Request for Public Comments on Section 232 National Security "
                                   "Investigation of Imports of Trucks") == "Trucks"
