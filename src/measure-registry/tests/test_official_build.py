"""official-build end to end on a small synthetic archive: documents, acts, measures, stages, schedules, point in
time, the output files, and the guard that keeps the official folder out of the sealed registry."""

import gzip
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from trade_risk_registry import config
from trade_risk_registry.official import build, classify, documents, sources

AUTH_338 = ("NOW, THEREFORE, I, DONALD J. TRUMP, by the authority vested in me by the Constitution and the laws of the "
            "United States, including section 338 of the Tariff Act of 1930 and section 301 of title 3, United States "
            "Code, do hereby proclaim as follows: ")
AUTH_232 = AUTH_338.replace("section 338 of the Tariff Act of 1930", "section 232 of the Trade Expansion Act of 1962")
MV_TITLE = ("Imposing Additional Duties To Offset Canadian Discrimination Against the Commerce of the United States With "
            "Respect to Motor Vehicles")


def _fr(dn, title, published, source="president", **kw):
    return {"document_number": dn, "title": title, "publication_date": published, "type": kw.pop("type", "Presidential Document"),
            "subtype": kw.pop("subtype", "Proclamation"), "html_url": f"https://www.federalregister.gov/d/{dn}",
            "raw_text_url": f"https://example/{dn}.txt", "citation": kw.pop("citation", None), **kw}


class Archive:
    def __init__(self, root: Path):
        self.raw = root / "raw"
        self.fr: dict[tuple[str, str], list] = {}

    def fr_doc(self, source: str, doc: dict, body: str = "") -> None:
        self.fr.setdefault((source, doc["publication_date"][:7]), []).append(doc)
        if body:
            p = self.raw / "fr" / "text" / f"{doc['document_number']}.txt"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"<html><body><pre>{body}</pre></body></html>")

    def white_house(self, slug: str, title: str, at: str, body: str, category="Proclamations") -> None:
        link = f"https://www.whitehouse.gov/presidential-actions/{at[:4]}/{at[5:7]}/{slug}/"
        from trade_risk_registry.official.pull import wh_id
        p = self.raw / "white_house" / f"{wh_id(link)}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"title": title, "link": link, "guid": link, "published_at": at,
                                 "categories": ["Presidential Actions", category],
                                 "html": f"<div>nav</div><p>BY THE PRESIDENT OF THE UNITED STATES OF AMERICA</p><p>{body}"
                                         f"</p><p>The post {title} appeared first on The White House.</p>",
                                 "first_seen_at": at}))

    def csms(self, number: str, title: str, at: str, body: str) -> None:
        p = self.raw / "csms" / f"{number}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"title": f"CSMS # {number} - {title}", "link": f"https://example/csms/{number}",
                                 "guid": number, "published_at": at, "categories": [], "html": f"<p>{body}</p>",
                                 "number": number, "first_seen_at": at}))

    def attachment(self, doc_id: str, name: str, text: str) -> None:
        """A file a post or a CBP message links, as the attachments source stores it (its text, its meta)."""
        folder = self.raw / "attachments"
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"{name[:-4]}-{len(list(folder.glob('*.meta.json'))):08x}"
        (folder / f"{stem}.txt").write_text(text)
        (folder / f"{stem}.meta.json").write_text(json.dumps({"url": f"https://example/{name}", "name": name,
                                                              "linked_from": [doc_id], "text_by": "pdftotext -layout"}))

    def ustr_press(self, slug: str, title: str, day: str, first_seen: str = "2026-12-05T22:04:33+00:00") -> str:
        """A release as the archive holds it: listed under its day, first seen when the source was added."""
        from trade_risk_registry.official.pull import ustr_id
        month = datetime.fromisoformat(day).strftime("%B").lower()
        link = f"https://ustr.gov/about/policy-offices/press-office/press-releases/{day[:4]}/{month}/{slug}"
        p = self.raw / "ustr_press" / f"{ustr_id(link, day)}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"date": day, "link": link, "title": title, "first_seen_at": first_seen}))
        return f"ustr:{p.stem}"

    def usitc(self, records: list[dict]) -> None:
        p = self.raw / "usitc" / "ids-20261130.json.gz"
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wt") as fh:
            json.dump({"fetched_at": "2026-11-30T23:30:00+00:00", "source_date": "2026-11-30", "records": records}, fh)

    def save(self) -> None:
        for (source, month), docs in self.fr.items():
            p = self.raw / "fr" / source / f"{month}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"fetched_at": "2026-12-01T00:00:00+00:00", "results": docs}))
        p = self.raw / "hts" / "ch99" / "2026HTSRev23.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"release": "2026HTSRev23", "release_start": "11/10/2026",
                                 "rows": [{"htsno": "9903.03.14"}]}))


@pytest.fixture
def archive(tmp_path) -> Path:
    a = Archive(tmp_path)
    # Section 338, Canada: a proclamation (White House post + FR publication), a suspension, a CBP message
    mv_body = (AUTH_338 + "articles of Canada shall be subject to an additional 50 percent ad valorem rate of duty, "
               "heading 9903.03.14, effective with respect to goods entered for consumption on or after 12:01 a.m. "
               "eastern daylight time on August 19, 2026.")
    a.white_house("imposing-additional-duties-motor-vehicles", MV_TITLE.upper(), "2026-07-20T22:00:00+00:00", mv_body)
    a.fr_doc("president", _fr("2026-14997", MV_TITLE, "2026-07-23", signing_date="2026-07-20", citation="91 FR 46663",
                              presidential_document_number="11048"), mv_body)
    susp = (AUTH_338 + "The additional duties imposed by Proclamation 11048 on articles of Canada shall apply to goods "
            "entered on or after 12:01 a.m. eastern daylight time on August 22, 2026.")
    a.white_house("temporary-suspension", "Temporary Suspension of Additional Duties To Offset Canadian Discrimination",
                  "2026-08-18T23:00:00+00:00", susp)
    a.csms("70314289", "Further Modifying Section 338 Additional Duties on Certain Goods of Canada",
           "2026-10-29T14:03:25+00:00", "Pursuant to Proclamations 11046, 11047, and 11048, the additional duties went "
           "into effect on 12:01 a.m. eastern time on August 22, 2026. See 91 FR 46663. HTSUS 9903.03.14.")
    # Section 232: steel and aluminum roots, then one modification of both; a polysilicon investigation and action
    for slug, product, at in (("steel", "Steel", "2025-02-10T23:00:00+00:00"),
                              ("aluminum", "Aluminum", "2025-02-10T23:05:00+00:00")):
        a.white_house(f"adjusting-imports-of-{slug}", f"Adjusting Imports of {product} Into the United States", at,
                      AUTH_232 + f"an additional 25 percent ad valorem duty on {product.lower()} articles, effective on "
                                 "or after 12:01 a.m. eastern daylight time on March 12, 2025.")
    a.white_house("further-adjusting", "Further Adjusting the Tariff Regimes for Imports of Aluminum, Steel, and Copper",
                  "2026-06-01T22:00:00+00:00", AUTH_232 + "a duty of 50 percent ad valorem, on or after 12:01 a.m. "
                                                          "eastern daylight time on June 4, 2026.")
    a.fr_doc("bis", _fr("2025-13100", "Notice of Request for Public Comments on Section 232 National Security "
                                      "Investigation of Imports of Polysilicon and Its Derivatives", "2025-07-16",
                        type="Notice", subtype=None, comments_close_on="2025-08-06"))
    a.white_house("adjusting-imports-of-polysilicon", "ADJUSTING IMPORTS OF POLYSILICON AND ITS DERIVATIVES INTO THE "
                                                      "UNITED STATES", "2026-08-06T21:00:00+00:00",
                  AUTH_232 + "imports of polysilicon are subject to an additional 50 percent ad valorem duty on or "
                             "after 12:01 a.m. eastern standard time on December 4, 2026.")
    # a BIS rule carrying out another part of the proclamation, in force at once: it must not bring the duties forward
    a.fr_doc("bis", _fr("2026-19100", "Measures To Restrict Stockpiling of Polysilicon and Polysilicon Derivatives Under "
                                      "Proclamation 11052", "2026-09-24", type="Rule", subtype=None),
             "This rule is effective September 24, 2026. Importers may not enter polysilicon products in volumes "
             "substantially greater than their historic averages.")
    # AD/CVD: temporary steel fencing from China, AD and CVD; Commerce notices, a USITC record, an ITC notice
    fence = "Temporary Steel Fencing From the People's Republic of China"
    a.fr_doc("ita", _fr("2025-08001", f"{fence}: Initiation of Less-Than-Fair-Value Investigation", "2025-05-01",
                        source="ita", type="Notice", subtype=None, docket_ids=["A-570-198"]))
    a.fr_doc("ita", _fr("2025-08002", f"{fence}: Initiation of Countervailing Duty Investigation", "2025-05-01",
                        type="Notice", subtype=None, docket_ids=["C-570-199"]))
    # the scope's make-up and a footnote's offset read like duty rates; no rule takes a case's rates
    a.fr_doc("ita", _fr("2026-05001", f"{fence}: Final Affirmative Determination of Sales at Less Than Fair Value",
                        "2026-03-20", type="Notice", subtype=None, docket_ids=["A-570-198"]),
             "Scope of the antidumping duty investigation: panels with a 38 percent ad valorem equivalent zinc "
             "coating. The cash deposit rate is offset by an export subsidy rate of duty of 10.54 percent.")
    a.fr_doc("ita", _fr("2026-09001", f"{fence}: Antidumping Duty Order and Countervailing Duty Order", "2026-05-13",
                        type="Notice", subtype=None, docket_ids=["A-570-198, C-570-199"]))
    a.fr_doc("itc", _fr("2026-07001", "Temporary Steel Fencing From China; Determinations", "2026-04-15", type="Notice",
                        subtype=None),
             "[Investigation Nos. 701-TA-754 and 731-TA-1732 (Final)] Determinations On the basis of the record, the "
             "Commission determines that an industry in the United States is materially injured by reason of imports "
             "of temporary steel fencing from China. Background")
    a.usitc([{"investigation_id": 8745, "case_id": 8264, "number": "701-TA-754", "type": "Import Injury",
              "phase": "Final", "status": "Completed", "categories": ["AD", "CVD"], "countries": ["China"],
              "topic": "Temporary Steel Fencing", "title": "Temporary Steel Fencing from China (Final)",
              "dates": {"Start Date": "2025-08-19", "Vote Date": "2026-04-09"},
              "subs": [{"number": "701-754", "phase": "Final", "country": "China", "category": "CVD",
                        "determinations": ["Affirmative"]},
                       {"number": "731-1732", "phase": "Final", "country": "China", "category": "AD",
                        "determinations": ["Affirmative"]}],
              "orders": [{"case": "A-570-198", "number": "731-1732", "order_date": "2026-05-13"},
                         {"case": "C-570-199", "number": "701-754", "order_date": "2026-05-13"}], "hts": []}])
    # out of scope: an ITA administrative review and a ceremonial proclamation
    a.fr_doc("ita", _fr("2026-09900", "Nails From China: Final Results of Antidumping Duty Administrative Review",
                        "2026-05-20", type="Notice", subtype=None, docket_ids=["A-570-909"]))
    a.white_house("world-trade-week", "World Trade Week, 2026", "2026-05-20T20:00:00+00:00", AUTH_232 + "duties")
    a.save()
    return tmp_path


def _measures(out: Path) -> dict[str, dict]:
    data = json.loads((out / "measures.json").read_text())
    return {m["measure_id"]: m for m in data["measures"]}


DEC1 = datetime(2026, 12, 1, tzinfo=UTC)


def _built(archive: Path, when: datetime = DEC1) -> dict[str, dict]:
    """Build as of `when` (fixed, so the tests do not depend on today) and read the point-in-time tables."""
    build.build(archive, as_of=when)
    return _measures(archive / f"as-of-{when:%Y%m%dT%H%M}")


def test_build_writes_tables_and_manifest(archive):
    m = build.build(archive, as_of=None)
    for name in ("documents.parquet", "measures.parquet", "measures.json", "manifest.json"):
        assert (archive / name).exists()
    assert [o["path"] for o in m["outputs"]] == ["documents.parquet", "measures.parquet", "measures.json"]
    docs = pd.read_parquet(archive / "documents.parquet")
    assert {"fr:2026-09900", "wh:" + docs[docs.title == "World Trade Week, 2026"].number.iloc[0]} <= set(docs.doc_id)
    assert pd.isna(docs.set_index("doc_id").loc["fr:2026-09900", "instrument"])
    meas = pd.read_parquet(archive / "measures.parquet")
    assert len(meas) == m["counts"]["measures"]
    assert json.loads(meas.timeline.iloc[0])[0]["date"]


def test_section_338_chain(archive):
    ms = [m for m in _built(archive).values() if m["instrument"] == "s338"]
    assert len(ms) == 1
    m = ms[0]
    assert m["measure_id"].startswith("s338-wh-2026-07-imposing-additional-duties-motor-vehicles")
    assert m["title"] == MV_TITLE and m["countries"] == ["CA"] and m["rates"] == [50.0]
    assert m["stage"] == "in_force" and m["in_force_evidence"] == "cbp"
    assert m["effective_at"] == "2026-08-22T04:01:00+00:00"          # the suspension's date, as CBP's message says
    assert m["passed_at"] == "2026-07-20T22:00:00+00:00"              # the White House post, not the FR (3 days later)
    sources_ = [e["source"] for e in m["timeline"]]
    assert sources_.count("white_house") == 2 and "federal_register" in sources_ and "csms" in sources_
    assert m["ch99"] == ["9903.03.14"] and m["hts_release"] == "2026HTSRev23"
    # the start as it was known over time: the proclamation set August 19, the suspension moved it to August 22
    assert [h["effective_at"][:10] for h in m["schedule"]] == ["2026-08-19", "2026-08-22"]
    assert m["schedule"][0]["known_at"] == m["passed_at"] and m["schedule"][1]["known_at"] < "2026-08-22"
    assert "schedule_history_disagrees" not in m["review_reasons"]
    signed = next(e for e in m["timeline"] if e["source"] == "white_house")
    assert signed["starts"] == ["2026-08-19T04:01:00+00:00"]


def test_section_338_siblings_share_documents_not_details(tmp_path):
    """Three proclamations with one suspension and one CBP message about all three: the suspension and the message sit
    on all three timelines, a modification of one proclamation only on its own, and the goods and rates of the
    shared documents are kept apart (hs_shared, ch99_shared, rates_shared)."""
    a = Archive(tmp_path)
    start = ("articles of Canada shall be subject to an additional 50 percent ad valorem rate of duty, effective with "
             "respect to goods entered for consumption on or after 12:01 a.m. eastern daylight time on August 19, 2026.")
    for dn, num, what in (("2026-14991", "11046", "Alcoholic Beverages"), ("2026-14992", "11047", "Dairy"),
                          ("2026-14997", "11048", "Motor Vehicles")):
        a.fr_doc("president", _fr(dn, MV_TITLE.replace("Motor Vehicles", what), "2026-07-23", signing_date="2026-07-20",
                                  presidential_document_number=num), AUTH_338 + start)
    a.fr_doc("president", _fr("2026-17294", "Temporary Suspension of Additional Duties To Offset Canadian "
                                            "Discrimination Against the Commerce of the United States With Respect to "
                                            "Alcoholic Beverages, Dairy, and Motor Vehicles", "2026-08-21",
                              signing_date="2026-08-18", presidential_document_number="11056"),
             AUTH_338 + "The additional duties imposed by Proclamations 11046, 11047, and 11048 on articles of Canada "
                        "shall apply to goods entered on or after 12:01 a.m. eastern daylight time on August 22, 2026.")
    a.fr_doc("president", _fr("2026-18839", "Modifying the Scope of Products of Canada Subject to the Additional Duties "
                                            "Imposed To Offset Canadian Discrimination Against the Commerce of the United "
                                            "States With Respect to Motor Vehicles", "2026-09-15",
                              signing_date="2026-09-10", presidential_document_number="11064"),
             AUTH_338 + "Proclamation 11048, as modified by Proclamation 11056, is amended: articles of Canada of "
                        "subheading 4412.33 are subject to the additional duty of heading 9903.03.15.")
    a.csms("70314289", "Further Modifying Section 338 Additional Duties on Certain Goods of Canada",
           "2026-10-29T14:03:25+00:00", "Pursuant to Proclamations 11046, 11047, and 11048, as modified by Proclamations "
           "11056 and 11064, an additional 25 percent ad valorem duty applies to HTSUS 0404.10.05 under heading "
           "9903.03.12.")
    a.save()
    ms = {m["title"].split("Respect to ")[-1]: m for m in _built(tmp_path).values() if m["instrument"] == "s338"}
    assert set(ms) == {"Alcoholic Beverages", "Dairy", "Motor Vehicles"}
    for what, m in ms.items():
        titles = " | ".join(e["title"] for e in m["timeline"])
        assert "Temporary Suspension" in titles and "Further Modifying Section 338" in titles
        assert ("Modifying the Scope" in titles) == (what == "Motor Vehicles")   # not through the shared suspension
        assert m["rates"] == [50.0] and m["rates_shared"] == [25.0]
        assert m["hs_shared"] == ["0404.10"] and m["ch99_shared"] == ["9903.03.12"]
    mv, dairy = ms["Motor Vehicles"], ms["Dairy"]
    assert (mv["hs"], mv["ch99"]) == (["4412.33"], ["9903.03.15"])
    assert (dairy["hs"], dairy["ch99"]) == ([], [])
    # each timeline entry says what its own document names, so the measure can be seen as it stood at any time
    entries = {e["title"]: e for e in mv["timeline"] if e["source"] != "derived"}
    scope = next(e for t, e in entries.items() if t.startswith("Modifying the Scope"))
    cbp = next(e for t, e in entries.items() if "Further Modifying" in t)
    assert (scope["hs4"], scope["shared"], scope["countries"]) == (["4412"], False, ["CA"])
    assert (cbp["hs4"], cbp["shared"], cbp["rates"]) == (["0404"], True, [25.0])
    signed = next(e for t, e in entries.items() if t.startswith("Imposing Additional Duties"))
    assert signed["rates"] == [50.0]
    assert "goods_only_in_shared_documents" in dairy["review_reasons"]
    assert "goods_only_in_shared_documents" not in mv["review_reasons"]
    meas = pd.read_parquet(tmp_path / f"as-of-{DEC1:%Y%m%dT%H%M}" / "measures.parquet")
    assert list(meas.set_index("title").loc[MV_TITLE, "hs_shared"]) == ["0404.10"]


def test_section_338_goods_are_the_running_list_of_its_annexes_and_cbps_list(tmp_path):
    """Each duty's goods are what its annex lists under its chapter 99 heading; CBP's one list for all three duties
    gives each the codes under its own heading (`hs4_own` on the shared entry); a later list takes codes off first
    ('Products No Longer Covered'), then adds; a code an exemption lists is not goods."""
    from trade_risk_registry.official.pull import wh_id
    a = Archive(tmp_path)
    start = ("articles of Canada shall be subject to an additional 50 percent ad valorem rate of duty, effective with "
             "respect to goods entered for consumption on or after 12:01 a.m. eastern daylight time on August 19, 2026.")
    annex = {"Alcoholic Beverages": ("9903.03.12", ["2204.21.50"]), "Dairy": ("9903.03.13", ["0406.10.04", "0402.10.10"]),
             "Motor Vehicles": ("9903.03.14", ["8433.11.00", "3920.10.00", "8708.29.50"])}
    for i, (what, (heading, codes)) in enumerate(annex.items()):
        slug = f"imposing-additional-duties-{what.lower().replace(' ', '-')}"
        a.white_house(slug, MV_TITLE.replace("Motor Vehicles", what), f"2026-07-20T22:0{i}:00+00:00", AUTH_338 + start)
        post = "wh:" + wh_id(f"https://www.whitehouse.gov/presidential-actions/2026/07/{slug}/")
        a.attachment(post, f"Annex-{i}.pdf", f"Annex {'I' * (i + 1)}\nA. Effective ... Heading {heading} applies to "
                                             "articles classifiable in the following provisions:\n" + "\n".join(codes))
        a.fr_doc("president", _fr(f"2026-1499{i}", MV_TITLE.replace("Motor Vehicles", what), "2026-07-23",
                                  signing_date="2026-07-20", presidential_document_number=f"1104{6 + i}"),
                 AUTH_338 + start)
    a.csms("70054007", "Section 338 Additional Duties on Certain Goods of Canada", "2026-08-25T15:00:00+00:00",
           "Pursuant to Proclamations 11046, 11047, and 11048, see the attached list. Section 338 HTS LIST.pdf")
    a.attachment("csms:70054007", "Section 338 HTS LIST.pdf",
                 "9903.03.12\n2208.30.60\n9903.03.13\n0406.10.04\n9903.03.14\n8708.29.50\n8708.99.81\n"
                 "The duties imposed by headings 9903.03.12 to 9903.03.14 shall not apply to articles of civil aircraft "
                 "classifiable in the following provisions:\n8708.29.50 4011.30.00\n")
    a.csms("70314289", "Further Modifying Section 338 Additional Duties on Motor Vehicles", "2026-10-29T14:03:25+00:00",
           "Pursuant to Proclamation 11048, see the attached list. Further Modified HTS LIST.pdf")
    a.attachment("csms:70314289", "Further Modified HTS LIST.pdf",
                 "Part A. - Products No Longer Covered\n9903.03.14\n8433.11.00\n3920.10.00\n"
                 "Part B. - New Products Covered\n9903.03.14\n8716.39.00\n")
    # one message for all three, its headings in one list: each duty's own lines are not lent to its siblings
    a.csms("70050970", "Certain Canadian Products Subject to Section 338 Duties", "2026-09-28T15:00:00+00:00",
           "Pursuant to Proclamations 11046, 11047, and 11048, products of Canada classified under HTSUS headings "
           "0402, 2204, 4011 and 8708 are subject to the additional duties.")
    a.save()
    ms = {m["title"].split("Respect to ")[-1]: m for m in _built(tmp_path).values() if m["instrument"] == "s338"}
    alcohol, dairy, mv = ms["Alcoholic Beverages"], ms["Dairy"], ms["Motor Vehicles"]
    assert alcohol["hs"] == ["2204.21", "2208.30"] and dairy["hs"] == ["0402.10", "0406.10"]
    assert mv["hs"] == ["8708.29", "8708.99", "8716.39"] and mv["hs_removed"] == ["3920.10", "8433.11"]
    assert "4011.30" not in alcohol["hs"] + alcohol["hs_shared"] + mv["hs"] + mv["hs_shared"]     # civil aircraft
    # 0402 is dairy's, 2204 alcohol's, 8708 the motor vehicles'; 4011 is no duty's own, so it stays shared for all
    assert alcohol["hs_shared"] == dairy["hs_shared"] == mv["hs_shared"] == ["4011"]
    assert "goods_only_in_shared_documents" not in alcohol["review_reasons"]
    lent = next(e for e in dairy["timeline"] if e["doc_id"] == "csms:70050970")
    assert (lent["shared"], lent["hs4"]) == (True, ["0402", "4011"])          # its own 0402 is listed, not a sibling's
    cbp = next(e for e in alcohol["timeline"] if e["doc_id"] == "csms:70054007")
    assert (cbp["shared"], cbp["hs4"], cbp["hs4_own"]) == (True, [], ["2208"])
    later = next(e for e in mv["timeline"] if e["doc_id"] == "csms:70314289")
    assert (later["hs4"], later["hs4_removed"]) == (["8716"], ["3920", "8433"])
    docs = pd.read_parquet(tmp_path / f"as-of-{DEC1:%Y%m%dT%H%M}" / "documents.parquet").set_index("doc_id")
    assert list(docs.loc["csms:70054007", "attachments"]) == ["Section 338 HTS LIST.pdf"]


def test_titles_that_share_their_start_are_two_keys():
    """The two modifications of 8 September 2026 share their first 120 characters: each is its own key, and a text
    that cites one cites that one only."""
    base = ("Further Modifying the Scope of Products of Canada Subject to the Additional Duties Imposed To Offset "
            "Canadian Discrimination Against the Commerce of the United States With Respect to ")
    rows = [{"title": base + w, "agency": sources.PRESIDENT, "rule": "in.president", "keys": [], "cites": []}
            for w in ("Alcoholic Beverages", "Motor Vehicles")]
    rows.append({"title": "CSMS # 1", "agency": "cbp", "rule": "out.csms", "keys": [], "cites": [],
                 "_search": documents.norm_title(f"Pursuant to the Proclamation of September 8, 2026 ({base}Motor Vehicles)")})
    documents.cite_titles(rows)
    assert rows[0]["keys"] != rows[1]["keys"] and rows[2]["cites"] == rows[1]["keys"]


def test_a_cbp_message_that_cites_an_action_by_title_joins_it(tmp_path):
    """A quota bulletin is not a duty message, but it cites the proclamation it carries out by its title: it joins
    that measure as CBP's implementation record."""
    a = Archive(tmp_path)
    title = "Ensuring Affordable Beef for the American Consumer"
    body = ("by the authority vested in me by section 404 of the URAA and section 604 of the Trade Act of 1974, do "
            "hereby proclaim: the in-quota quantity for beef in Chapter 2 of the HTSUS is increased by 80,000 metric "
            "tons, entered at the in-quota rate of duty of 4.4 percent ad valorem.")
    a.white_house("ensuring-affordable-beef", title, "2026-02-06T21:00:00+00:00", body)
    a.fr_doc("president", _fr("2026-03050", title, "2026-02-12", signing_date="2026-02-06",
                              presidential_document_number="11010"), body)
    a.csms("70003236", "Information: Quota Bulletin 26-231 Affordable Beef Tranche 2", "2026-09-23T14:00:00+00:00",
           f"Pursuant to the Proclamation of February 6, 2026 ({title}), tranche 2 of the quota opens.")
    a.save()
    built = _built(tmp_path)
    beef = [m for m in built.values() if "Affordable Beef" in m["title"]]
    assert len(beef) == 1, [m["title"] for m in built.values()]
    assert any(e["source"] == "csms" and "Tranche 2" in e["title"] for e in beef[0]["timeline"])


def test_point_in_time(archive):
    early = build.build(archive, as_of=datetime(2026, 8, 1, tzinfo=UTC))
    out = Path(early["inputs"]["raw"]).parent / "as-of-20260801T0000"
    assert (out / "measures.json").exists() and not (archive / "measures.json").exists()
    m = next(x for x in _measures(out).values() if x["instrument"] == "s338")
    assert (m["stage"], m["effective_at"]) == ("passed", "2026-08-19T04:01:00+00:00")  # the suspension is not out yet
    assert m["next_date_kind"] == "scheduled_effective"
    m = next(x for x in _built(archive, datetime(2026, 8, 20, tzinfo=UTC)).values() if x["instrument"] == "s338")
    assert (m["stage"], m["effective_at"]) == ("passed", "2026-08-22T04:01:00+00:00")
    assert not any(e["source"] == "csms" for e in m["timeline"])


def test_section_232_families(archive):
    s232 = {m["product"]: m for m in _built(archive).values() if m["instrument"] == "s232"}
    assert set(s232) == {"Steel", "Aluminum", "Polysilicon and Its Derivatives"}
    for p in ("Steel", "Aluminum"):
        titles = [e["title"] for e in s232[p]["timeline"]]
        assert "Further Adjusting the Tariff Regimes for Imports of Aluminum, Steel, and Copper" in titles
        assert s232[p]["stage"] == "in_force" and s232[p]["in_force_evidence"] == "text"
        assert s232[p]["all_partners"]
    poly = s232["Polysilicon and Its Derivatives"]
    assert poly["measure_id"] == "s232-fr-2025-13100"                     # the investigation started it
    assert "Measures To Restrict Stockpiling of Polysilicon and Polysilicon Derivatives Under Proclamation 11052" in \
        [e["title"] for e in poly["timeline"]]
    assert (poly["stage"], poly["proposed_at"][:10], poly["passed_at"][:10]) == ("passed", "2025-07-16", "2026-08-06")
    assert poly["effective_at"] == "2026-12-04T05:01:00+00:00" and poly["next_date_kind"] == "scheduled_effective"


def test_adcvd_cases(archive):
    ms = _built(archive)
    ad, cvd = ms["adcvd-a-570-198"], ms["adcvd-c-570-199"]
    assert (ad["kind"], ad["countries"], ad["stage"], ad["in_force_evidence"]) == ("AD", ["CN"], "in_force", "order")
    assert ad["title"] == "Temporary Steel Fencing from China (antidumping duty)"
    assert ad["effective_at"][:10] == "2026-05-13"
    assert "adcvd-731-ta-1732" in ad["aliases"] and "adcvd-701-ta-754" in cvd["aliases"]
    titles = [e["title"] for e in ad["timeline"]]
    assert "ITC final vote: affirmative" in titles and "Temporary Steel Fencing From China; Determinations" in titles
    assert "adcvd-a-570-909" not in ms                                       # reviews are not investigations
    # no rate by rule on a case, whatever its notices' words (KNOWN_ISSUES.md, issue 1): the margins are a model's
    for m in (ad, cvd):
        assert m["rates"] == [] and m["rates_shared"] == [] and not any(e.get("rates") for e in m["timeline"])
    docs = pd.read_parquet(archive / f"as-of-{DEC1:%Y%m%dT%H%M}" / "documents.parquet").set_index("doc_id")
    assert docs.loc["fr:2026-05001", "instrument"] == "adcvd" and docs.loc["fr:2026-05001", "rates"].tolist() == []
    assert documents.no_case_rates({"rates": [25.0], "rate_spans": ["a 25 percent tariff"]}, "s232")["rates"] == [25.0]


def test_out_dir_refuses_the_sealed_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "registry-data")
    with pytest.raises(ValueError, match="sealed"):
        sources.out_dir(tmp_path / "registry-data" / "official")
    assert sources.out_dir(tmp_path / "elsewhere") == (tmp_path / "elsewhere").resolve()
    monkeypatch.setenv("OFFICIAL_DIR", str(tmp_path / "env"))
    assert sources.out_dir(None) == (tmp_path / "env").resolve()
    with pytest.raises(ValueError, match="sealed"):                   # the CLI's --data-dir counts too
        sources.out_dir(tmp_path / "cli-data" / "official", sealed=tmp_path / "cli-data")


def test_twins_with_differently_worded_titles():
    from trade_risk_registry.official.documents import link_twins
    fr = [{"doc_id": f"fr:{n}", "source": "federal_register", "agency": "president", "subtype": "Proclamation",
           "signed_on": "2026-09-08", "title": "Excluding Certain Canadian Products From Importation Into the United "
           f"States in Response to Continued Discrimination With Respect to {what}"}
          for n, what in (("1", "Alcoholic Beverages"), ("2", "Dairy"), ("3", "Motor Vehicles"))]
    wh = {"doc_id": "wh:x", "source": "white_house", "agency": "president", "subtype": "Proclamation",
          "signed_on": "2026-09-08", "title": "Excluding Certain Canadian Alcoholic Beverages from Importation into the "
          "United States in Response to Continued Discrimination With Respect to Alcoholic Beverages"}
    link_twins(fr + [wh])
    assert wh["same_as"] == ["fr:1"] and fr[0]["same_as"] == ["wh:x"] and "same_as" not in fr[1]


def test_documents_twins_and_titles(archive):
    docs = {d["doc_id"]: d for d in documents.load(archive / "raw")}
    fr = docs["fr:2026-14997"]
    wh = next(d for d in docs.values() if d["source"] == "white_house" and "Motor Vehicles" in d["title"])
    assert wh["title"].startswith("Imposing Additional Duties to Offset")      # capitals made readable
    assert fr["same_as"] == [wh["doc_id"]] and wh["same_as"] == ["fr:2026-14997"]
    assert {"PROC:11048", "FR:91:46663"} <= set(fr["keys"])


# ---------------------------------------------------------------- earlier official steps (PLAN_V2 step 4)

WIDGETS = "Acts, Policies, and Practices Related to Widget Subsidies"


def _notice(dn, title, published, **kw):
    return _fr(dn, title, published, type="Notice", subtype=None, **kw)


@pytest.fixture
def releases(tmp_path) -> tuple[Path, dict[str, str]]:
    """A Section 301 case on Vietnam: USTR announces it on a Friday, the notice is filed the next Tuesday; months
    later the action, announced a day before its notice. The same day's release about Germany has no notice yet."""
    a, ids = Archive(tmp_path), {}
    ids["start"] = a.ustr_press("ustr-announces-section-301-investigation-vietnams-widget-subsidies",
                                f"USTR Announces Section 301 Investigation of Vietnam\u2019s {WIDGETS}", "2026-05-29")
    ids["germany"] = a.ustr_press("ustr-announces-initiation-section-301-investigation-germanys-widget-subsidies",
                                  f"USTR Announces Initiation of Section 301 Investigation of Germany\u2019s {WIDGETS}",
                                  "2026-05-29")
    a.fr_doc("ustr", _notice("2026-11043", "Initiation of Section 301 Investigation and Request for Public Comments: "
                                           f"Vietnam's {WIDGETS}", "2026-06-03", docket_ids=["Docket No. USTR-2026-0364"]))
    ids["action"] = a.ustr_press("ustr-announces-section-301-action-vietnams-widget-subsidies",
                                 "USTR Announces Section 301 Action on Vietnam\u2019s Widget Subsidies", "2026-10-08",
                                 first_seen="2026-10-08T19:30:00+00:00")
    a.fr_doc("ustr", _notice("2026-21000", f"Notice of Action: Vietnam's {WIDGETS}", "2026-10-13",
                             docket_ids=["Docket No. USTR-2026-0364"]))
    # not steps: a reaction, and comments on which exclusions to extend (no notice of that kind follows)
    a.ustr_press("farmers-applaud", "American Farmers Applaud Section 301 Action on Vietnam", "2026-10-09")
    ids["exclusions"] = a.ustr_press("ustr-extends-exclusions", "USTR Extends Exclusions From Section 301 Tariffs on "
                                                                "Vietnam\u2019s Widgets", "2026-11-20")
    a.save()
    return tmp_path, ids


def test_a_release_starts_the_measure_its_notice_continues(releases):
    root, ids = releases
    ms = _built(root)
    m = ms["s301-ustr-2026-0364"]                                    # the docket still names the measure ...
    assert ids["start"].replace("ustr:", "s301-ustr-") in m["aliases"]   # ... and the id it had before the notice resolves
    first = m["timeline"][0]
    assert (first["doc_id"], first["source"], first["source_label"]) == (ids["start"], "ustr_press", "USTR")
    assert first["at"] == m["proposed_at"] == "2026-05-30T04:00:00+00:00"     # the end of the release's day in Washington
    assert first["date"] == "2026-05-29" and first["note"] == "Press release"
    assert [e["doc_id"] for e in m["timeline"]] == [ids["start"], "fr:2026-11043", ids["action"], "fr:2026-21000"]
    assert m["title"] == f"Vietnam's {WIDGETS}" and m["countries"] == ["VN"]   # named from the notice, not the headline
    assert m["stage"] == "passed" and m["passed_at"] == "2026-10-08T19:30:00+00:00"   # seen that afternoon: earlier than midnight
    docs = pd.read_parquet(root / "as-of-20261201T0000" / "documents.parquet").set_index("doc_id")
    assert docs.loc[ids["start"], "announces"] == "fr:2026-11043" and docs.loc[ids["action"], "announces"] == "fr:2026-21000"
    assert docs.loc[ids["action"], "stage"] == "passed" and docs.loc[ids["start"], "rates"].tolist() == []
    # another country's release is not tied to Vietnam's notice: it starts its own measure, on its own id
    g = ms[ids["germany"].replace("ustr:", "s301-ustr-")]
    assert g["countries"] == ["DE"] and [e["doc_id"] for e in g["timeline"]] == [ids["germany"]] and g["stage"] == "proposal"
    assert not any(ids["exclusions"] == e["doc_id"] for x in ms.values() for e in x["timeline"])   # joins nothing
    assert docs.loc[ids["exclusions"], "instrument"] == "s301" and pd.isna(docs.loc[[i for i in docs.index if "farmers" in i][0], "instrument"])


def test_a_release_before_its_notice_point_in_time(releases):
    """Between the announcement and the filing only the release exists: the measure is there, under the release's id."""
    root, ids = releases
    ms = _built(root, datetime(2026, 6, 1, tzinfo=UTC))
    own = ids["start"].replace("ustr:", "s301-ustr-")
    assert set(ms) == {own, ids["germany"].replace("ustr:", "s301-ustr-")}
    assert ms[own]["stage"] == "proposal" and [e["doc_id"] for e in ms[own]["timeline"]] == [ids["start"]]
    assert _built(root, datetime(2026, 5, 29, 20, tzinfo=UTC)) == {}        # the day is known, the hour is not: not yet


def test_tie_needs_the_same_step_country_and_subject():
    def rel(title, day="2026-05-29"):
        c = classify.ustr_release(title)
        return {"source": "ustr_press", "agency": "ustr", "instrument": c["instrument"], "published_on": day,
                "title": title, "countries": documents.countries.countries_in(title), "kinds": c["kinds"], "cites": [],
                "stage": c["stage"], "doc_id": "ustr:x"}

    def notice(title, at, countries_):
        return {"source": "federal_register", "agency": "ustr", "instrument": "s301", "available_at": at, "title": title,
                "countries": countries_, "number": "2026-1", "doc_id": "fr:2026-1", "stage": "proposal"}

    start = f"Initiation of Section 301 Investigation and Request for Public Comments: Vietnam's {WIDGETS}"
    for title, at, where, tied in (
            (start, "2026-06-02T12:45:00+00:00", ["VN"], True),
            (start, "2026-06-20T12:45:00+00:00", ["VN"], False),                         # more than two weeks later
            (start, "2026-05-20T12:45:00+00:00", ["VN"], False),                         # before the release
            (start.replace("Vietnam", "Germany"), "2026-06-02T12:45:00+00:00", ["DE"], False),      # another country
            (f"Notice of Action: Vietnam's {WIDGETS}", "2026-06-02T12:45:00+00:00", ["VN"], False),   # another step
            ("Initiation of Section 301 Investigation: Vietnam's Acts, Policies, and Practices Related to Timber and "
             "Currency Valuation", "2026-06-02T12:45:00+00:00", ["VN"], False)):         # another subject
        r = rel(f"USTR Announces Section 301 Investigation of Vietnam\u2019s {WIDGETS}")
        documents.tie_releases([r, notice(title, at, where)])
        assert (r.get("announces") == "fr:2026-1") is tied, (title, at)
        assert (r["cites"] == ["FRDOC:2026-1"]) is tied


AUTH_201 = AUTH_338.replace("section 338 of the Tariff Act of 1930",
                            "sections 201, 203, 204, and 604 of the Trade Act (19 U.S.C. 2251, 2253, 2254, and 2483)")
GRANITE = "To Facilitate Positive Adjustment to Competition From Imports of Granite Slabs"


def _safeguard(a: Archive, injury_votes=("Affirmative",), remedy=True) -> None:
    sub = {"number": "201-99", "country": "Global", "category": "Global Safeguard", "determinations": []}
    recs = [{"investigation_id": 9001, "case_id": 9000, "number": "201-TA-99", "type": "Import Injury", "phase": "Injury",
             "status": "Completed", "categories": ["Global Safeguard"], "countries": ["Global"], "topic": "Granite Slabs",
             "title": "Granite Slabs; Inv. No. TA-201-99 (Injury)",
             "dates": {"Start Date": "2025-11-17", "Initiating Document Received Date": "2025-09-15",
                       "Vote Date": "2026-04-01", "Investigation End Date": "2026-04-01"},
             "subs": [{**sub, "phase": "Injury", "votes": list(injury_votes)}], "orders": [], "hts": []}]
    if remedy:
        recs.append({**recs[0], "investigation_id": 9002, "phase": "Remedy",
                     "title": "Granite Slabs; Inv. No. TA-201-099 (Remedy)",
                     "dates": {"Start Date": "2026-04-01", "Vote Date": "2026-05-05", "Investigation End Date": "2026-05-18"},
                     "subs": [{**sub, "phase": "Remedy", "votes": []}]})
    a.usitc(recs)
    a.fr_doc("itc", _notice("2025-21715", "Granite Slabs; Institution of Investigation, Scheduling of Public Hearings, "
                                          "and Determination That the Investigation Is Extraordinarily Complicated",
                            "2025-12-01", docket_ids=["Investigation No. TA-201-99"]))


def test_a_safeguard_starts_at_the_commission_not_at_the_proclamation(tmp_path):
    """Section 201: the ITC's investigation, its votes and report, USTR's hearing on the action and the proclamation
    are one measure, named by the investigation; the proclamation's id, published before, still resolves."""
    a = Archive(tmp_path)
    _safeguard(a)
    a.fr_doc("ustr", _notice("2026-09809", "Request for Comments and Public Hearing About the Administration's Action "
                                           "Following a Determination of Import Injury With Regard to Granite Slabs (GS)",
                             "2026-05-15"))
    a.white_house("to-facilitate-positive-adjustment-granite-slabs", GRANITE.upper(), "2026-07-31T21:00:00+00:00",
                  AUTH_201 + "a tariff-rate quota on imports of granite slabs, with an additional 25 percent ad valorem "
                             "duty, effective on or after 12:01 a.m. eastern daylight time on August 15, 2026.")
    a.save()
    ms = [m for m in _built(tmp_path).values() if m["instrument"] == "s201"]
    assert len(ms) == 1
    m = ms[0]
    assert m["measure_id"] == "s201-ta-201-99" and m["title"].lower() == GRANITE.lower()
    assert [x for x in m["aliases"] if x.startswith("s201-wh-2026-07-to-facilitate-positive-adjustment-granite-slabs")]
    assert m["proposed_at"][:10] == "2025-11-17" and m["passed_at"] == "2026-07-31T21:00:00+00:00"
    assert m["stage"] == "in_force" and m["effective_at"] == "2026-08-15T04:01:00+00:00"
    steps = [(e["date"][:10], e["title"]) for e in m["timeline"]]
    assert steps[0] == ("2025-11-17", "ITC safeguard investigation instituted")
    assert ("2026-04-01", "ITC injury vote: affirmative") in steps and ("2026-05-05", "ITC remedy vote") in steps
    assert ("2026-05-18", "ITC report sent to the President") in steps
    assert [d for d, t in steps if t.startswith("Request for Comments and Public Hearing")] == ["2026-05-15"]
    order = [t for _, t in steps]
    assert order.index("ITC report sent to the President") < order.index(m["title"])     # the decision comes last
    # before the proclamation the case is already on the record, as a proposal
    early = [x for x in _built(tmp_path, datetime(2026, 6, 1, tzinfo=UTC)).values() if x["instrument"] == "s201"]
    assert [(x["measure_id"], x["stage"]) for x in early] == [("s201-ta-201-99", "proposal")]


def test_a_negative_injury_vote_ends_the_safeguard_case(tmp_path):
    a = Archive(tmp_path)
    _safeguard(a, injury_votes=("Negative",), remedy=False)
    a.save()
    m = _built(tmp_path)["s201-ta-201-99"]
    assert (m["stage"], m["status"], m["ended_at"][:10]) == ("proposal", "ended", "2026-04-01")
    assert m["timeline"][-1]["title"] == "ITC injury vote: negative"


def test_a_232_decision_joins_the_investigation_it_names(tmp_path):
    """The investigation was of 'trucks'; the proclamation is titled by other words and says which investigation it
    acts on. One measure, from the investigation's notice; the proclamation's own id is kept as an alias."""
    a = Archive(tmp_path)
    a.fr_doc("bis", _notice("2025-07260", "Notice of Request for Public Comments on Section 232 National Security "
                                          "Investigation of Imports of Trucks", "2025-04-23", comments_close_on="2025-05-16"))
    a.fr_doc("bis", _notice("2025-07261", "Notice of Request for Public Comments on Section 232 National Security "
                                          "Investigation of Imports of Lumber", "2025-04-23"))
    title = "Adjusting Imports of Heavy Vehicles and Buses Into the United States"
    a.white_house("adjusting-imports-of-heavy-vehicles", title.upper(), "2025-10-17T21:00:00+00:00",
                  "The Secretary of Commerce transmitted to me a report on his investigation into the effects of imports "
                  "of heavy vehicles (such as trucks) and buses on the national security of the United States under "
                  "section 232 of the Trade Expansion Act of 1962. " + AUTH_232 +
                  "an additional 25 percent ad valorem duty on heavy vehicles, effective on or after 12:01 a.m. eastern "
                  "daylight time on November 1, 2025.")
    a.save()
    ms = {m["measure_id"]: m for m in _built(tmp_path).values() if m["instrument"] == "s232"}
    assert set(ms) == {"s232-fr-2025-07260", "s232-fr-2025-07261"}
    trucks = ms["s232-fr-2025-07260"]
    assert trucks["stage"] == "in_force" and trucks["proposed_at"][:10] == "2025-04-23" and trucks["rates"] == [25.0]
    assert [x for x in trucks["aliases"] if x.startswith("s232-wh-2025-10-adjusting-imports-of-heavy-vehicles")]
    assert ms["s232-fr-2025-07261"]["stage"] == "proposal" and len(ms["s232-fr-2025-07261"]["timeline"]) == 1


def test_an_alias_names_one_measure_only(tmp_path, releases):
    root, _ = releases
    ms = _built(root)
    ids = set(ms)
    aliases = [a for m in ms.values() for a in m["aliases"]]
    assert len(aliases) == len(set(aliases)) and not ids & set(aliases)


# ---------------------------------------------------------------- one investigation, several countries' cases

GADGETS = "Gadgets"


def _gadgets(tmp_path) -> Path:
    """One USITC investigation of four cases that end four ways (as silicon metal did in 2026): an order on Laos in
    April, on Australia in August, Thailand's imports negligible, Norway ended by Commerce's negative final. And a
    case of its own (Canada) between Commerce's final and the Commission's vote."""
    a = Archive(tmp_path)

    def ita(dn, country, action, day, case):
        a.fr_doc("ita", _notice(dn, f"{GADGETS} From {country}: {action}", day, docket_ids=[case]))

    fair = "Determination of Sales at Less Than Fair Value"
    for i, (country, case) in enumerate((("Laos", "A-553-900"), ("Australia", "A-602-900"), ("Norway", "A-403-900"))):
        ita(f"2025-0900{i}", country, "Initiation of Less-Than-Fair-Value Investigation", "2025-05-21", case)
    ita("2025-09003", "Thailand", "Initiation of Countervailing Duty Investigation", "2025-05-21", "C-549-900")
    ita("2026-02000", "Laos", f"Final Affirmative {fair}", "2026-02-10", "A-553-900")
    ita("2026-04000", "Laos", "Antidumping Duty Order", "2026-04-16", "A-553-900")
    ita("2026-06000", "Australia", f"Final Affirmative {fair} and Final Negative Determination of Critical Circumstances",
        "2026-06-22", "A-602-900")
    ita("2026-06001", "Thailand", "Final Affirmative Countervailing Duty Determination", "2026-06-22", "C-549-900")
    ita("2026-06002", "Norway", f"Final Negative {fair}", "2026-06-22", "A-403-900")
    ita("2026-08000", "Australia", "Antidumping Duty Order", "2026-08-21", "A-602-900")
    a.fr_doc("itc", _notice("2026-07000", f"{GADGETS} From Norway; Termination of Investigation", "2026-07-06"),
             "Investigation No. 731-TA-1903 (Final)] Gadgets From Norway; Termination of Investigation ... Accordingly, "
             "the antidumping duty investigation concerning gadgets from Norway (Investigation No. 731-TA-1903 (Final)) "
             "is terminated.")
    # the Commission's joint notice, printed after its determination: affirmative for one country, negligible for another
    a.fr_doc("itc", _notice("2026-08100", f"{GADGETS} From Australia and Thailand", "2026-08-19"),
             "[Investigation Nos. 701-TA-900 and 731-TA-1901 (Final)] Gadgets From Australia and Thailand Determinations "
             "On the basis of the record developed in the subject investigations, the Commission determines that an "
             "industry in the United States is materially injured by reason of imports of gadgets from Australia. The "
             "Commission further finds that imports of gadgets from Thailand are negligible. Background ...")
    subs = [("731-1900", "Laos", "AD", ["Affirmative"]), ("731-1901", "Australia", "AD", ["Affirmative"]),
            ("701-900", "Thailand", "CVD", ["Negligible"]), ("731-1903", "Norway", "AD", [])]

    def sub(phase, final=True):
        return [{"number": n, "country": c, "category": k, "phase": phase,
                 "determinations": d if final else ["Affirmative"], "votes": d if final else ["Affirmative"]}
                for n, c, k, d in subs]

    base = {"case_id": 9200, "number": "701-TA-900", "type": "Import Injury", "categories": ["AD", "CVD"],
            "countries": ["Australia", "Laos", "Norway", "Thailand"], "topic": GADGETS, "hts": []}
    doohickeys = {"case_id": 9300, "number": "731-TA-1950", "type": "Import Injury", "categories": ["AD"],
                  "countries": ["Canada"], "topic": "Doohickeys", "hts": [], "orders": [], "investigation_id": 9301,
                  "phase": "Final", "status": "Active", "title": "Doohickeys from Canada (Final)",
                  "subs": [{"number": "731-1950", "country": "Canada", "category": "AD", "phase": "Final",
                            "determinations": [], "votes": []}],
                  "dates": {"Start Date": "2026-05-18", "Commerce Preliminary AD Determination Date": "2026-05-18",
                            "Commerce Final AD Determination Date": "2026-11-16", "Vote Date": "2026-12-18"}}
    a.usitc([{**base, "investigation_id": 9201, "phase": "Preliminary", "status": "Completed", "orders": [],
              "title": "Gadgets (Preliminary)", "subs": sub("Preliminary", final=False),
              "dates": {"Start Date": "2025-04-24", "Vote Date": "2025-06-06"}},
             # no vote date in the file, as in most finished final-phase records of 2026; USITC's dashes in a case number
             {**base, "investigation_id": 9202, "phase": "Final", "status": "Completed", "title": "Gadgets (Final)",
              "subs": sub("Final"), "dates": {"Start Date": "2025-09-25", "Investigation End Date": "2026-08-14"},
              "orders": [{"case": "A-553-900", "number": "731-1900", "order_date": "2026-04-16"},
                         {"case": "A–602– 900", "number": "731-1901", "order_date": "2026-08-21"}]},
             doohickeys])
    a.fr_doc("ita", _notice("2026-11500", "Doohickeys From Canada: Initiation of Less-Than-Fair-Value Investigation",
                            "2026-01-05", docket_ids=["A-122-900"]))
    a.fr_doc("ita", _notice("2026-22500", f"Doohickeys From Canada: Final Affirmative {fair}", "2026-11-20",
                            docket_ids=["A-122-900"]))
    a.save()
    return tmp_path


def test_each_case_of_an_investigation_reads_its_own_order_and_outcome(tmp_path):
    ms = _built(_gadgets(tmp_path))
    laos, australia = ms["adcvd-a-553-900"], ms["adcvd-a-602-900"]
    thailand, norway = ms["adcvd-c-549-900"], ms["adcvd-a-403-900"]
    # an order is one case's: Australia's duties start in August, not with the order on Laos four months earlier
    assert (laos["stage"], laos["effective_at"][:10]) == ("in_force", "2026-04-16")
    assert (australia["stage"], australia["effective_at"][:10]) == ("in_force", "2026-08-21")
    assert [x["effective_at"][:10] for x in australia["schedule"] if x["effective_at"]] == ["2026-08-21"]
    orders = [e["title"] for e in australia["timeline"] if e["source"] == "usitc" and e["stage"] == "in_force"]
    assert orders == ["Commerce order A-602-900"]                    # read through USITC's dashes ('A–602– 900')
    # 'Final Negative Determination of Critical Circumstances' did not end it on the way
    assert (australia["status"], australia["passed_at"][:10]) == ("active", "2026-06-22")
    # negligible imports end one country's case, on the day the investigation ended: the Commission's joint notice,
    # printed after it and affirmative for Australia, does not bring it back
    assert (thailand["stage"], thailand["status"], thailand["effective_at"]) == ("passed", "ended", None)
    assert thailand["ended_at"][:10] == "2026-08-14"
    assert "ITC final determination: negligible" in [e["title"] for e in thailand["timeline"]]
    assert "ITC final determination: negligible" not in [e["title"] for e in australia["timeline"]]
    assert "fr:2026-08100" in thailand["doc_ids"]
    # a case ends at its first ending: Commerce's negative final, not the Commission's termination two weeks later
    assert (norway["stage"], norway["status"], norway["ended_at"][:10]) == ("proposal", "ended", "2026-06-22")
    assert "fr:2026-07000" in norway["doc_ids"]                      # found by a header printed without its bracket


def test_each_case_point_in_time(tmp_path):
    arch = _gadgets(tmp_path)
    may = _built(arch, datetime(2026, 5, 15, tzinfo=UTC))
    assert may["adcvd-a-553-900"]["stage"] == "in_force"
    assert (may["adcvd-a-602-900"]["stage"], may["adcvd-a-602-900"]["effective_at"]) == ("proposal", None)
    july = _built(arch, datetime(2026, 7, 1, tzinfo=UTC))
    assert (july["adcvd-a-602-900"]["stage"], july["adcvd-a-602-900"]["effective_at"]) == ("passed", None)
    assert (july["adcvd-c-549-900"]["stage"], july["adcvd-c-549-900"]["status"]) == ("passed", "active")
    assert july["adcvd-a-403-900"]["status"] == "ended"


def test_a_usitc_record_is_dated_by_its_steps_not_by_its_first_one(tmp_path):
    """Fresh mushrooms from Canada, December 2026: the final-phase record opens with Commerce's preliminary
    determination in May, and the case was shown as decided since May."""
    canada = _built(_gadgets(tmp_path))["adcvd-a-122-900"]
    assert (canada["stage"], canada["passed_at"][:10]) == ("passed", "2026-11-16")
    assert (canada["next_date"][:10], canada["next_date_kind"]) == ("2026-12-18", "itc_vote")


def test_usitc_steps_say_whose_they_are():
    rec = {"phase": "Final", "status": "Completed", "dates": {"Vote Date": "2026-03-23"},
           "subs": [{"number": "701-748", "determinations": ["Affirmative"], "votes": ["Affirmative"]},
                    {"number": "731-1727", "determinations": ["Negligible"], "votes": ["Negligible"]},
                    {"number": "731-1728", "determinations": [], "votes": []}],
           "orders": [{"case": "[C-570-189", "number": "701-748", "order_date": "2026-04-06"}]}
    assert documents.ids_events(rec) == [
        {"date": "2026-03-23", "stage": "passed", "what": "ITC final vote: affirmative", "inv": "701-TA-748"},
        {"date": "2026-03-23", "stage": "ended", "what": "ITC final vote: negligible", "inv": "731-TA-1727"},
        {"date": "2026-04-06", "stage": "in_force", "what": "Commerce order C-570-189", "case": "C-570-189",
         "inv": "701-TA-748"}]
    # one outcome for all: the whole record's step, as before; a split vote with an affirmative finding is not an ending
    same = {**rec, "orders": [], "subs": [{"number": "701-764", "determinations": ["Affirmative", "Negligible"],
                                           "votes": ["Split"]}] * 2}
    assert documents.ids_events(same) == [
        {"date": "2026-03-23", "stage": "passed", "what": "ITC final vote: affirmative, negligible"}]
    # no vote date in a finished record: a negative outcome is dated by the determination, else by the record's end
    done = {"phase": "Final", "status": "Completed", "orders": [], "dates": {"Investigation End Date": "2025-02-18"},
            "subs": [{"number": "701-703", "determinations": ["Negative"], "votes": ["Negative"]},
                     {"number": "731-1662", "determinations": [], "votes": ["Negative"]}]}
    assert documents.ids_events(done) == [
        {"date": "2025-02-18", "stage": "ended", "what": "ITC final determination: negative"}]
    assert documents.ids_events({**done, "status": "Active"}) == []
    assert documents.order_case("A–475– 845") == "A-475-845" and documents.order_case(None) is None


def test_a_start_counted_from_the_signing_through_the_build(tmp_path):
    """The duties on Brazil (signed July 30, 2025, in force August 6): '7 days after the date of this order'. The
    White House post is counted from the day its text closes with, else from the day in Washington it went up; the
    Federal Register copy from its signing date."""
    a = Archive(tmp_path)
    order = ("By the authority vested in me by the Constitution and the laws of the United States of America, including "
             "the International Emergency Economic Powers Act (50 U.S.C. 1701 et seq.), it is hereby ordered: articles "
             "of Brazil shall be subject to an additional 40 percent ad valorem rate of duty. This rate of duty shall be "
             "effective with respect to goods entered for consumption on or after 12:01 a.m. eastern daylight time 7 "
             "days after the date of this order.")
    title = "Addressing Threats to the United States by the Government of Brazil"
    a.white_house("addressing-threats-brazil", title, "2025-07-31T01:10:00+00:00", order, category="Executive Orders")
    a.fr_doc("president", _fr("2025-14896", title, "2025-08-05", subtype="Executive Order", signing_date="2025-07-30",
                              executive_order_number="14323"), order)
    a.save()
    posted = documents.wh_rows(a.raw)[0]
    assert [(e["at"], e["counted_from"]) for e in posted["effective_times"]] == [("2025-08-06T04:01:00+00:00", "2025-07-30")]
    printed = next(r for r in documents.fr_rows(a.raw) if r["number"] == "2025-14896")
    assert [(e["at"], e["counted_from"]) for e in printed["effective_times"]] == [("2025-08-06T04:01:00+00:00", "2025-07-30")]
    m, = _built(tmp_path).values()
    assert (m["instrument"], m["stage"], m["effective_at"]) == ("ieepa", "in_force", "2025-08-06T04:01:00+00:00")
    assert documents.posted_day("2025-12-02T03:30:00+00:00").isoformat() == "2025-12-01"      # 10:30 p.m. EST
    # an agency's notice is not counted from anything: only a signed presidential document says 'this order'
    notice = documents.fr_row("ustr", _notice("2025-20000", "Notice of Action", "2025-08-05"), order, None)
    assert notice["effective_times"] == []
