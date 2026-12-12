"""official-pull with the network replaced: what each source stores, append-only archives, paging that stops when
caught up, a failing source that does not stop the others, and the CLI. No quarantine: 2025 documents are fetched."""

import gzip
import json
from datetime import UTC, date, datetime

import pytest
from xml.sax.saxutils import escape

from trade_risk_registry import cli
from trade_risk_registry.official import net, pull, sources

NOW = datetime(2026, 12, 1, 18, tzinfo=UTC)


def rss(items: list[dict]) -> bytes:
    body = "".join(
        f"<item><title>{escape(i['title'])}</title><link>{i['link']}</link><guid>{i.get('guid', i['link'])}</guid>"
        f"<pubDate>{i['date']}</pubDate>" + "".join(f"<category>{escape(c)}</category>" for c in i.get("cats", [])) +
        f"<description><![CDATA[{i.get('html', '')}]]></description></item>" for i in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>{body}</channel></rss>'.encode()


WH = "https://www.whitehouse.gov/presidential-actions/2026/11/"
USTR = sources.USTR_PRESS
RELEASE = USTR + "/2026/november/ustr-announces-initiation-section-301-investigation-freedonias-acts-policies-and-practices"


class FakeNet:
    def __init__(self, fail: set[str] = frozenset()):
        self.calls: list[str] = []
        self.fail = fail

    def __call__(self, url: str, accept: str = sources.JSON, timeout: float = 0) -> bytes:
        self.calls.append(url)
        for key in self.fail:
            if key in url:
                raise ConnectionError(f"{key} is down")
        if url.startswith(sources.FR_DOCUMENTS):
            if "PRESDOCU" in url and "2026-11-01" in url:
                return json.dumps({"count": 2, "results": [
                    {"document_number": "2026-22385", "title": "Adjusting Imports of Robotics", "subtype": "Proclamation",
                     "publication_date": "2026-11-02", "raw_text_url": "https://fr/2026-22385.txt"},
                    {"document_number": "2026-22999", "title": "Thanksgiving Day, 2026", "subtype": "Proclamation",
                     "publication_date": "2026-11-30", "raw_text_url": "https://fr/2026-22999.txt"}]}).encode()
            return json.dumps({"count": 0, "results": []}).encode()
        if url.startswith("https://fr/"):
            return b"<html><pre>by the authority vested in me ... section 232 ... do hereby proclaim</pre></html>"
        if url == sources.FR_PUBLIC_INSPECTION:
            return json.dumps({"results": [
                {"document_number": "2026-24404", "type": "Notice", "title": "Meetings; Sunshine Act",
                 "agencies": [{"slug": "unified-carrier-registration-plan"}]},
                {"document_number": "2026-24500", "type": "Presidential Document", "title": "Adjusting Imports of Drones",
                 "subject_1": "Proclamation 11080", "agencies": [{"slug": "executive-office-of-the-president"}],
                 "filed_at": "2026-12-01T08:45:00.000-05:00", "publication_date": "2026-12-02",
                 "raw_text_url": "https://fr/pi-2026-24500.txt"}]}).encode()
        if url == sources.WHITE_HOUSE_FEED:
            return rss([{"title": "Nominations Sent to the Senate", "link": WH + "nominations/",
                         "date": "Mon, 30 Nov 2026 20:27:43 +0000", "cats": ["Nominations & Appointments"]},
                        {"title": "ADJUSTING IMPORTS OF ROBOTICS", "link": WH + "robotics/",
                         "date": "Wed, 25 Nov 2026 20:03:48 +0000", "cats": ["Proclamations"], "html": "<p>x</p>"}])
        if url.startswith(sources.WHITE_HOUSE_FEED + "?paged="):
            if url.endswith("=2"):
                return rss([{"title": "Older", "link": WH + "older/", "date": "Tue, 03 Feb 2025 20:00:00 +0000",
                             "cats": ["Executive Orders"]},
                            {"title": "Too old", "link": WH + "too-old/", "date": "Tue, 31 Dec 2024 20:00:00 +0000",
                             "cats": ["Executive Orders"]}])
            raise net.NotFound(url)
        if url == sources.CSMS_FEED:
            return rss([{"title": "CSMS # 70314289 - Further Modifying Section 338 Additional Duties", "guid": "70314289",
                         "link": "https://gd/430e931", "date": "Thu, 29 Oct 2026 10:03:25 -0400", "html": "<p>9903.03.14</p>"}])
        if url == sources.HTS_RELEASES:
            return json.dumps([{"name": "2026HTSRev23", "status": "current", "releaseStartDate": "11/10/2026"},
                               {"name": "2026HTSRev22", "status": "archive"}]).encode()
        if url == sources.HTS_CH99:
            return json.dumps([{"htsno": "9903.03.14", "description": "Canada", "general": "+50%"}, {"htsno": ""}]).encode()
        if url == sources.USITC_IDS:
            return json.dumps({"date": "2026-11-30T23:00:02Z", "data": [
                {"Investigation Type": {"Name": "Import Injury"}, "Investigation Phase": {"Name": "Final"},
                 "official_investigation_number": "701-TA-754", "Start Date": "08-19-2025",
                 "Vote Date": {"date": "2026-04-09T12:00:00.000Z", "isNa": False},
                 "Staff": [{"Staff Name": {"Email": "someone@usitc.gov"}}], "Investigation Categories": [{"Name": "CVD"}],
                 "Sub-investigation": [{"Investigation Number": "701-754", "Country": {"name": "China"},
                                        "Votes": [{"Vote Type": {"Name": "Investigation Vote"},
                                                   "Vote": {"Name": "Affirmative"},
                                                   "Determinations": [{"Determination": {"Name": "Affirmative"}}]}]}]},
                {"Investigation Type": {"Name": "Unfair Imports"}, "Start Date": "01-01-2026"},
                {"Investigation Type": {"Name": "Import Injury"}, "Start Date": "01-01-2019"}]}).encode()
        if url == USTR:                                   # the year pages are not named by a rule: 2025 is '2025-0'
            return (b'<ul><li><a href="/about-us/policy-offices/press-office/press-releases/2026">2026</a></li>'
                    b'<li><a href="/about-us/policy-offices/press-office/press-releases/2025-0"> 2025 </a></li></ul>')
        if url == USTR + "/2026":
            return (f'<ul><li>2026-11-20<br><a href="{RELEASE[len("https://ustr.gov"):]}">USTR Announces Initiation of '
                    "Section 301 Investigation of Freedonia&rsquo;s Acts, Policies, and Practices Related to Widgets</a>"
                    '</li><li>2026-11-18<br /><a href="/about-us/policy-offices/press-office/press-releases/2026/november/'
                    'ambassador-statement">Statement by the Ambassador on Section 301 Tariffs</a></li>'
                    '<li>2026-10-30<br><a href="/node/123">An October Release Filed Elsewhere</a></li></ul>').encode()
        if url == USTR + "/2025-0":
            return (b'<ul><li>2025-03-01<br><a href="/about-us/policy-offices/press-office/press-releases/2025/march/'
                    b'old">An Old Release</a></li></ul>')
        if url == RELEASE:
            return b'<html><article><div class="field field--name-body"><p>WASHINGTON - The release.</p></div></article></html>'
        raise AssertionError(f"unexpected URL {url}")


@pytest.fixture
def fake(monkeypatch):
    f = FakeNet()
    monkeypatch.setattr(net, "get", f)
    return f


def test_pull_stores_every_source(tmp_path, fake):
    report = pull.pull(tmp_path, since=date(2026, 11, 1), now=NOW)
    assert report["errors"] == []
    raw = tmp_path / "raw"
    assert (raw / "fr" / "president" / "2026-11.json").exists() and (raw / "fr" / "ustr" / "2026-12.json").exists()
    assert (raw / "fr" / "text" / "2026-22385.txt").exists()                 # a trade proclamation: body fetched
    assert not (raw / "fr" / "text" / "2026-22999.txt").exists()             # a ceremonial one: not
    assert [p.name for p in (raw / "public_inspection").glob("*.json")] == ["2026-24500.json"]
    assert (raw / "public_inspection" / "text" / "2026-24500.txt").exists()
    wh = sorted(p.name for p in (raw / "white_house").glob("*.json"))
    assert len(wh) == 1 and wh[0].startswith("2026-11-robotics-")            # nominations skipped, 2025 page not needed
    assert json.loads((raw / "csms" / "70314289.json").read_text())["published_at"] == "2026-10-29T14:03:25+00:00"
    assert json.loads((raw / "hts" / "ch99" / "2026HTSRev23.json").read_text())["rows"] == [
        {"htsno": "9903.03.14", "indent": None, "description": "Canada", "general": "+50%", "special": None, "other": None}]
    with gzip.open(next((raw / "usitc").glob("ids-*.json.gz")), "rt") as fh:
        ids = json.load(fh)
    assert [r["number"] for r in ids["records"]] == ["701-TA-754"]           # import injury, recent, reduced
    assert "usitc.gov" not in json.dumps(ids)                                # no staff e-mails kept
    assert ids["records"][0]["subs"][0]["determinations"] == ["Affirmative"]
    assert ids["records"][0]["subs"][0]["country"] == "China"                # IDS writes {"name": ...} for countries
    assert ids["records"][0]["subs"][0]["votes"] == ["Affirmative"]          # the Commission's vote as a whole
    assert ids["reducer"] == pull.IDS_REDUCER
    assert len((raw / "pulls.jsonl").read_text().splitlines()) == 1
    # USTR press: releases from `since` on, each stored at first sighting; only a Section 301 step has its page read
    assert report["sources"]["ustr_press"] == {"years_listed": [2025, 2026], "listings_fetched": 1, "listed": 3,
                                               "new": 2, "texts_fetched": 1}
    press = sorted(p.name for p in (raw / "ustr_press").glob("*.json"))
    assert len(press) == 2 and press[0].startswith("2026-11-ambassador-statement-")
    assert press[1].startswith("2026-11-ustr-announces-initiation-section-301-investigation-freedoni-")
    stored = json.loads((raw / "ustr_press" / press[1]).read_text())
    assert stored["date"] == "2026-11-20" and stored["link"] == RELEASE and stored["first_seen_at"]
    assert stored["title"].startswith("USTR Announces Initiation of Section 301 Investigation of Freedonia\u2019s Acts")
    assert [p.name for p in (raw / "ustr_press" / "text").glob("*.html")] == [press[1].replace(".json", ".html")]
    assert json.loads((raw / "ustr_press" / "listings" / "2026.json").read_text())["request_url"] == USTR + "/2026"


def test_second_pull_is_append_only_and_stops_paging(tmp_path, fake):
    pull.pull(tmp_path, since=date(2025, 1, 1), only=("white_house", "csms"), now=NOW)
    first = sorted(p.name for p in (tmp_path / "raw" / "white_house").glob("*.json"))
    assert len(first) == 2                                                   # page 2 read until an item before `since`
    fake.calls.clear()
    report = pull.pull(tmp_path, since=date(2025, 1, 1), only=("white_house", "csms"), now=NOW)
    assert report["sources"]["white_house"] == {"pages": 1, "new": 0}        # page 1 holds a stored item: stop
    assert report["sources"]["csms"]["new"] == 0


def test_a_failing_source_does_not_stop_the_others(tmp_path, monkeypatch):
    monkeypatch.setattr(net, "get", FakeNet(fail={"govdelivery"}))
    report = pull.pull(tmp_path, since=date(2026, 11, 1), only=("csms", "hts"), now=NOW)
    assert report["errors"] == ["csms"] and "ConnectionError" in report["sources"]["csms"]["error"]
    assert report["sources"]["hts"]["ch99_fetched"] == 1


def test_usitc_is_fetched_at_most_daily(tmp_path, fake):
    pull.pull(tmp_path, only=("usitc",), now=NOW)
    again = pull.pull(tmp_path, only=("usitc",), now=NOW)
    assert "skipped" in again["sources"]["usitc"]
    assert fake.calls.count(sources.USITC_IDS) == 1


def test_usitc_is_fetched_again_when_the_reduction_changes(tmp_path, fake, monkeypatch):
    pull.pull(tmp_path, only=("usitc",), now=NOW)
    monkeypatch.setattr(pull, "IDS_REDUCER", pull.IDS_REDUCER + 1)          # the code now keeps more of each record
    again = pull.pull(tmp_path, only=("usitc",), now=NOW)
    assert "skipped" not in again["sources"]["usitc"] and fake.calls.count(sources.USITC_IDS) == 2


def test_ustr_press_keeps_first_sightings_and_settled_years(tmp_path, fake):
    """A release keeps the moment it was first seen; a finished year's listing is read until it has settled, a
    release's page once; a release listed outside the dated folders still gets an id that sorts by its month."""
    first = pull.pull(tmp_path, since=date(2025, 1, 1), only=("ustr_press",), now=NOW)
    assert first["sources"]["ustr_press"]["listings_fetched"] == 2 and first["sources"]["ustr_press"]["new"] == 4
    folder = tmp_path / "raw" / "ustr_press"
    names = sorted(p.name for p in folder.glob("*.json"))
    assert names[0].startswith("2025-03-old-") and names[1].startswith("2026-10-123-")
    seen = {n: json.loads((folder / n).read_text())["first_seen_at"] for n in names}
    fake.calls.clear()
    again = pull.pull(tmp_path, since=date(2025, 1, 1), only=("ustr_press",), now=NOW)
    assert again["sources"]["ustr_press"] == {"years_listed": [2025, 2026], "listings_fetched": 1, "listed": 3,
                                              "new": 0, "texts_fetched": 0}
    assert fake.calls == [USTR, USTR + "/2026"]                              # 2025 has settled; the page is not re-read
    assert {n: json.loads((folder / n).read_text())["first_seen_at"] for n in names} == seen


def test_ustr_press_fails_loudly_when_the_index_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(net, "get", lambda url, accept=sources.JSON, timeout=0: b"<html>redesigned</html>")
    report = pull.pull(tmp_path, only=("ustr_press",), now=NOW)
    assert report["errors"] == ["ustr_press"] and "layout" in report["sources"]["ustr_press"]["error"]


def test_months_and_settling(tmp_path):
    assert [m[2] for m in pull.months(date(2025, 11, 15), date(2026, 1, 2))] == ["2025-11", "2025-12", "2026-01"]
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"fetched_at": "2026-01-03T00:00:00+00:00"}))
    assert not pull.settled(p, date(2025, 12, 31)) and pull.settled(p, date(2025, 12, 20))


def test_cli_pull_and_build(tmp_path, fake, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["official-pull", "--out", str(tmp_path), "--since", "2026-11-01", "--sources", "csms,hts", "--build"])
    assert e.value.code == 0
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["errors"] == [] and line["built"]["documents_by_source"] == {"csms": 1}
    assert (tmp_path / "manifest.json").exists()
    with pytest.raises(SystemExit) as e:
        cli.main(["official-build", "--out", str(tmp_path), "--as-of", "2026-11-01"])
    assert e.value.code == 0 and (tmp_path / "as-of-20261101T0000" / "measures.json").exists()
    with pytest.raises(SystemExit):
        cli.main(["official-pull", "--out", str(tmp_path), "--sources", "nope"])


WH_UPLOADS = "https://www.whitehouse.gov/wp-content/uploads/2026/07/"
CBP_FILES = "https://content.govdelivery.com/attachments/USDHSCBP/2026/10/29/file_attachments/3795898/"


def _stored_posts(raw):
    """A White House post linking its annex and its own print, a CSMS message that names a file its bulletin page
    links, and one that names none."""
    (raw / "white_house").mkdir(parents=True)
    (raw / "white_house" / "2026-07-dairy-1a2b3c4d.json").write_text(json.dumps({"html": (
        f'<p><a href="{WH_UPLOADS}Annex-II.pdf">Annex II</a> <a href="{WH_UPLOADS}eo-14999.pdf">Print</a></p>')}))
    (raw / "csms").mkdir()
    (raw / "csms" / "70314289.json").write_text(json.dumps(
        {"html": "<p>Attachment: Section 338 HTS LIST.pdf</p>", "link": "https://gd/430e931"}))
    (raw / "csms" / "70050117.json").write_text(json.dumps({"html": "<p>9903.03.14</p>", "link": "https://gd/111"}))


@pytest.fixture
def files(monkeypatch):
    calls: list[str] = []

    def get(url, accept=sources.JSON, timeout=0):
        calls.append(url)
        if url == "https://gd/430e931":
            return f'<a href="{CBP_FILES}Section%20338%20HTS%20LIST.pdf">list</a>'.encode()
        if url.endswith(".pdf"):
            return b"%PDF-1.4 " + url.encode()
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(net, "get", get)
    monkeypatch.setattr(pull, "pdftotext_ready", lambda: True)
    monkeypatch.setattr(pull, "pdf_text", lambda path: f"Heading 9903.03.13 applies to articles\n0406.10.04 {path.name}")
    return calls


def test_attachments_are_fetched_once_with_their_text(tmp_path, files, monkeypatch):
    """The files a post or a CBP message links, once each: a post's own print is not an annex; a message's bulletin
    page is read only when the message names a PDF, and once. A file's text is read again, without the network, when
    the extractor changes; a pull with nothing to read needs no pdftotext, one with a file to read does."""
    raw = tmp_path / "raw"
    _stored_posts(raw)
    report = pull.pull(tmp_path, only=("attachments",), now=NOW)
    assert report["sources"]["attachments"] == {"linked": 2, "fetched": 2, "missing": 0, "unreadable": 0,
                                                "texts_read_again": 0, "pages_fetched": 1}
    assert files == ["https://gd/430e931", WH_UPLOADS + "Annex-II.pdf", CBP_FILES + "Section%20338%20HTS%20LIST.pdf"]
    folder = raw / "attachments"
    metas = {m["name"]: m for m in (json.loads(p.read_text()) for p in folder.glob("*.meta.json"))}
    assert metas["Annex-II.pdf"]["linked_from"] == ["wh:2026-07-dairy-1a2b3c4d"]
    assert metas["Section 338 HTS LIST.pdf"]["linked_from"] == ["csms:70314289"]
    assert metas["Annex-II.pdf"]["text_by"] == pull.TEXT_BY and metas["Annex-II.pdf"]["text_error"] is None
    stem = pull.attachment_stem(WH_UPLOADS + "Annex-II.pdf")
    assert stem.startswith("Annex-II-") and (folder / f"{stem}.txt").read_text().startswith("Heading 9903.03.13")
    files.clear()
    again = pull.pull(tmp_path, only=("attachments",), now=NOW)
    assert again["sources"]["attachments"]["fetched"] == 0 and files == []          # nothing fetched twice
    monkeypatch.setattr(pull, "TEXT_BY", "another extractor")
    monkeypatch.setattr(pull, "pdf_text", lambda path: "read again")
    again = pull.pull(tmp_path, only=("attachments",), now=NOW)
    assert again["sources"]["attachments"]["texts_read_again"] == 2 and files == []
    assert (folder / f"{stem}.txt").read_text() == "read again"
    monkeypatch.setattr(pull, "pdftotext_ready", lambda: False)
    assert pull.pull(tmp_path, only=("attachments",), now=NOW)["errors"] == []     # nothing to read: no poppler needed
    (raw / "white_house" / "2026-08-more-5e6f7a8b.json").write_text(json.dumps(
        {"html": f'<a href="{WH_UPLOADS}Annex-III.pdf">Annex III</a>'}))
    late = pull.pull(tmp_path, only=("attachments",), now=NOW)
    assert late["errors"] == ["attachments"] and "pdftotext" in late["sources"]["attachments"]["error"]
    assert WH_UPLOADS + "Annex-III.pdf" not in files                              # not fetched to be left unread


class _Resp:
    def __init__(self, body: bytes):
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_net_get_retries_transient_errors_and_reports_not_found(monkeypatch):
    import urllib.error
    import urllib.request

    monkeypatch.setattr(sources, "SLEEP_S", 0.0)
    answers = [urllib.error.HTTPError("u", 503, "busy", {}, None), _Resp(b"ok")]
    seen = []

    def urlopen(req, timeout):
        seen.append(req.get_header("User-agent"))
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert net.get("https://example.gov/x") == b"ok"
    assert seen == [sources.USER_AGENT] * 2                                 # an honest user agent, twice
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda req, timeout: (_ for _ in ()).throw(urllib.error.HTTPError("u", 404, "no", {}, None)))
    with pytest.raises(net.NotFound):
        net.get("https://example.gov/missing")
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda req, timeout: (_ for _ in ()).throw(urllib.error.HTTPError("u", 403, "no", {}, None)))
    with pytest.raises(urllib.error.HTTPError):                             # refused: not retried
        net.get("https://example.gov/refused")
