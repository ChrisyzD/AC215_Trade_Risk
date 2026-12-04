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
                                                   "Determinations": [{"Determination": {"Name": "Affirmative"}}]}]}]},
                {"Investigation Type": {"Name": "Unfair Imports"}, "Start Date": "01-01-2026"},
                {"Investigation Type": {"Name": "Import Injury"}, "Start Date": "01-01-2019"}]}).encode()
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
    assert len((raw / "pulls.jsonl").read_text().splitlines()) == 1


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
