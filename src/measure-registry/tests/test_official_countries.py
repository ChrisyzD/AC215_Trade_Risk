"""Whom a measure falls on, where its title does not say (docs/official-verification/KNOWN_ISSUES.md, issue 3): the
economies a Section 301 notice on several of them lists, the destinations an export-control rule's summary names,
Commerce's country codes, and the determinations of one investigation filed under dockets of their own."""

from datetime import UTC, datetime

from test_official_build import Archive, _built, _notice

from trade_risk_registry.official import countries, documents

EXCESS = "Relating to Structural Excess Capacity and Production in Manufacturing Sectors"
SIXTEEN = ("China, the European Union (EU), Singapore, Switzerland, Norway, Indonesia, Malaysia, Cambodia, Thailand, "
           "Korea, Vietnam, Taiwan, Bangladesh, Mexico, Japan, and India")
CODES = ["CN", "EU", "SG", "CH", "NO", "ID", "MY", "KH", "TH", "KR", "VN", "TW", "BD", "MX", "JP", "IN"]
INITIATION = ("The Trade Representative has initiated investigations regarding the acts, policies, and practices of "
              "certain economies. These investigations will focus on economies that appear to exhibit structural "
              f"excess capacity, such as through large or persistent trade surpluses: {SIXTEEN}. The Section 301 "
              "Committee is holding public hearings.")


def test_the_economies_a_summary_lists_after_its_colon_are_all_read():
    assert documents.economies_listed(INITIATION, "") == CODES
    assert documents._countries("ustr", f"Initiation of Section 301 Investigations: Acts of Certain Economies {EXCESS}",
                                INITIATION, {"target_countries": []}) == CODES


def test_an_annex_of_economies_is_read_to_its_end_with_the_names_the_federal_register_prints():
    body = ("the economies listed in Annex A of this notice. III. Request for Public Comments ... Annex A Economies "
            "subject to these investigations: 1. Algeria 2. The Bahamas 3. China, People's Republic of 4. Hong Kong, "
            "China 5. South Korea 6. T[uuml]rkiye 7. Trinidad and Tobago 8. United Arab Emirates "
            "[FR Doc. 2026-05151 Filed 3-16-26; 8:45 am] BILLING CODE 3390-F4-P Japan")
    assert documents.economies_listed("the economies listed in Annex A of this notice.", body) == \
        ["DZ", "BS", "CN", "HK", "KR", "TR", "TT", "AE"]            # Japan is after the annex: not read


def test_a_release_says_which_economies_in_a_sentence():
    body = ("USTR announced determinations today. The 14 economies covered by today’s determinations are China, "
            "the European Union, Singapore, Switzerland, Indonesia, Malaysia, Cambodia, Thailand, Korea, Vietnam, "
            "Taiwan, Bangladesh, Japan, and India. Mexico and Norway remain under investigation.")
    assert documents.economies_listed("", body) == [c for c in CODES if c not in ("NO", "MX")]


def test_a_sentence_with_a_colon_is_not_a_list_of_economies():
    few = "USTR will consult the governments of the following economies: Canada and Mexico."
    assert documents.economies_listed(few, "") == []
    # ... and the notice keeps the first three countries its summary names, as before
    passing = "This notice concerns the practices of Vietnam, compared with Thailand, Malaysia, Indonesia and India."
    assert documents._countries("ustr", "Notice of Determination", passing, {"target_countries": []}) == ["VN", "TH", "MY"]
    assert documents._countries("ustr", "Notice of Action: Brazil's Acts", INITIATION, {"target_countries": []}) == ["BR"]


ENTITY = ("In this rule, the Bureau of Industry and Security (BIS) amends the Export Administration Regulations (EAR) "
          "by adding 32 entities to the Entity List. These entries are listed on the Entity List under the destination "
          "of China, People's Republic of (China) (23), India, (1), Singapore (1), and the United Arab Emirates (UAE) "
          "(2). These entities have been determined by the U.S. Government to be acting contrary to the national "
          "security of the United States. This final rule revises an entry by removing two addresses from one entity "
          "under the destination of Russia. Finally, this rule amends 27 existing entries on the Entity List to "
          "correct typographical errors under the following destinations: Belarus (3), China (11), and Pakistan (1).")


def test_an_export_control_rule_takes_the_destinations_its_summary_names():
    assert documents.destinations(ENTITY) == ["CN", "IN", "SG", "AE"]         # not the entries only corrected or revised
    got = documents._countries("bis", "Additions and Revisions to the Entity List", ENTITY, {"target_countries": []},
                               instrument="export_control")
    assert got == ["CN", "IN", "SG", "AE"]
    removal = "BIS amends the EAR by removing one entity from the Entity List under the destination of Turkey."
    assert documents._countries("bis", "Removal From the Entity List", removal, {"target_countries": []},
                                instrument="export_control") == ["TR"]
    # a title that names the country is enough, as before
    assert documents._countries("bis", "Relaxing Export Controls for Syria", ENTITY, {"target_countries": []},
                                instrument="export_control") == ["SY"]


SYRIA = ("Supplement No. 1 to Part 732 * * * These steps refer to General Prohibitions One (Exports and Reexports), Two "
         "(Parts and Components Reexports), and Three (Foreign-Produced Direct Product Reexports) for all countries "
         "except: Cuba, Iran, and North Korea.")


def test_an_export_control_rule_that_names_its_destination_does_not_reach_every_partner():
    """Issue 4: the rule on Syria's country group quotes the regulations' 'for all countries except', and was shown to
    every exporter."""
    doc = _notice("2026-25027", "Revisions to Syria's Country Group Status Under the Export Administration Regulations",
                  "2026-12-10") | {"type": "Rule", "abstract": "In this final rule, BIS revises the Country Group "
                                   "status of Syria under the Export Administration Regulations (EAR)."}
    row = documents.fr_row("bis", doc, SYRIA, None)
    assert documents.extract(SYRIA, "", "")["all_partners"] is True                # what the words alone say
    assert row["instrument"] == "export_control" and row["countries"] == ["SY"] and row["all_partners"] is False
    assert documents.reach("bis", "export_control", ["SY"], True) is False
    # a rule that names no destination keeps what its text says, and so does any other kind of document
    assert documents.reach("bis", "export_control", [], True) is True
    assert documents.reach("bis", "s232", ["CN"], True) is True
    assert documents.reach(documents.sources.PRESIDENT, "ieepa", ["BR"], True) is True
    assert documents.reach("bis", "export_control", ["SY"], False) is False


def test_a_section_232_notice_of_the_same_agency_names_no_country_from_its_summary():
    summary = "The Secretary initiated an investigation of imports of robotics, including from China and Japan."
    assert documents._countries("bis", "Notice of Request for Public Comments on Section 232 Investigation of Imports "
                                "of Robotics", summary, {"target_countries": []}, instrument="s232") == []


def test_commerce_case_numbers_of_qatar_and_trinidad_and_tobago():
    assert countries.COMMERCE["518"] == "QA" and countries.COMMERCE["274"] == "TT"
    assert countries.countries_in("under the destination of T[uuml]rkiye") == ["TR"]


def _excess(tmp_path, order=("0735", "0730", "0729")) -> Archive:
    """One investigation of several economies, opened under one docket; each economy's determination under a docket
    of its own plus the hearing's, citing the investigation's docket."""
    a = Archive(tmp_path)
    a.fr_doc("ustr", _notice("2026-05214", f"Initiation of Section 301 Investigations: Acts, Policies, and Practices of "
                             f"Certain Economies {EXCESS}", "2026-03-17", abstract=INITIATION,
                             docket_ids=["Docket No. USTR-2026-0067 and USTR-2026-0068"]))
    names = {"0735": "Malaysia", "0730": "the European Union", "0729": "Cambodia"}
    for i, d in enumerate(order):
        a.fr_doc("ustr", _notice(f"2026-2454{i}", "Notice of Determination and Request for Comments Concerning Proposed "
                                 f"Action in the Section 301 Investigation of Acts, Policies, and Practices of {names[d]} "
                                 f"{EXCESS}", "2026-12-03", docket_ids=[f"Docket Nos. USTR-2026-0741, USTR-2026-{d}"]),
                 body="SUMMARY: The Trade Representative initiated the investigation on March 11, 2026 (docket number "
                      "USTR-2026-0067). Comments on the proposed action are due by January 5, 2027.")
    # another investigation that mentions the first one's docket in passing is not part of it
    a.fr_doc("ustr", _notice("2026-24600", "Initiation of Section 301 Investigation: Vietnam's Acts, Policies, and "
                             "Practices Related to Widget Subsidies", "2026-12-04",
                             docket_ids=["Docket No. USTR-2026-0800"]),
             body="SUMMARY: As in the investigations under docket number USTR-2026-0067, comments are invited.")
    a.save()
    return a


def test_determinations_filed_under_their_own_dockets_join_the_investigation_they_cite(tmp_path):
    _excess(tmp_path)
    ms = _built(tmp_path, datetime(2026, 12, 10, tzinfo=UTC))
    assert set(ms) == {"s301-ustr-2026-0067", "s301-ustr-2026-0800"}
    m = ms["s301-ustr-2026-0067"]
    assert m["countries"] == CODES and m["stage"] == "proposal" and m["n_documents"] == 4
    assert m["title"].startswith("Acts, Policies, and Practices of Certain Economies")       # the investigation's, not Malaysia's
    assert m["aliases"] == ["s301-ustr-2026-0729", "s301-ustr-2026-0730", "s301-ustr-2026-0735"]   # ids of earlier builds
    assert ms["s301-ustr-2026-0800"]["countries"] == ["VN"] and ms["s301-ustr-2026-0800"]["n_documents"] == 1


def test_the_investigation_keeps_its_id_whatever_order_the_notices_come_in(tmp_path):
    _excess(tmp_path / "a")
    _excess(tmp_path / "b", order=("0729", "0735", "0730"))
    when = datetime(2026, 12, 10, tzinfo=UTC)
    a, b = _built(tmp_path / "a", when), _built(tmp_path / "b", when)
    assert set(a) == set(b) and a["s301-ustr-2026-0067"]["aliases"] == b["s301-ustr-2026-0067"]["aliases"]
    before = _built(tmp_path / "a", datetime(2026, 4, 1, tzinfo=UTC))                # only the initiation is out
    assert set(before) == {"s301-ustr-2026-0067"} and before["s301-ustr-2026-0067"]["countries"] == CODES


def test_a_release_on_several_of_the_economies_joins_their_investigation_on_its_own_day(tmp_path):
    """USTR announced the 14 determinations a week before their notices: the release names no country in its title
    and lists the economies, all of them among the investigation's."""
    a = _excess(tmp_path)
    rid = a.ustr_press("ustr-makes-determinations-and-proposes-actions-14-section-301-investigations",
                       f"USTR Makes Determinations and Proposes Actions in 14 Section 301 Investigations {EXCESS}",
                       "2026-11-25", first_seen="2026-11-25T21:00:00+00:00")
    page = a.raw / "ustr_press" / "text" / f"{rid.removeprefix('ustr:')}.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text('<article><div class="field field--name-body"><p>The 14 economies covered by today’s '
                    "determinations are China, the European Union, Singapore, Switzerland, Indonesia, Malaysia, "
                    "Cambodia, Thailand, Korea, Vietnam, Taiwan, Bangladesh, Japan, and India.</p></div></article>")
    ms = _built(tmp_path, datetime(2026, 11, 27, tzinfo=UTC))                 # the notices are not out yet
    assert set(ms) == {"s301-ustr-2026-0067"}
    assert [e["doc_id"] for e in ms["s301-ustr-2026-0067"]["timeline"]] == ["fr:2026-05214", rid]
