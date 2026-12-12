"""Fetch the official sources into `<out>/raw/`. Network only here (through `net.get`); parsing happens in `build`.

| source | stored | kept |
|---|---|---|
| Federal Register: USTR, BIS, ITA, ITC, CBP and presidential documents | `fr/<source>/<YYYY-MM>.json`, bodies in `fr/text/` | a month is fetched again until it has settled |
| FR public inspection (today's list) | `public_inspection/<document number>.json`, bodies in `public_inspection/text/` | first sighting |
| White House presidential actions | `white_house/<id>.json` | first sighting; nominations skipped |
| CBP CSMS (last 100 messages) | `csms/<number>.json` | first sighting: the feed forgets after ~11 weeks |
| Attachments: the annexes a White House post links, the files a CSMS message attaches | `attachments/<name>.pdf`, its text `.txt` (`pdftotext -layout`), `.meta.json` (`linked_from`); a message's bulletin page in `csms/pages/` | each file once; its text again when the extractor changes |
| USITC HTS releases, chapter 99 | `hts/releases.json`, `hts/ch99/<release>.json` | one chapter 99 per release |
| USITC Investigations Data System | `usitc/ids-<YYYYMMDD>.json.gz` | import-injury records, reduced |
| USTR press releases | `ustr_press/<id>.json`, pages in `ustr_press/text/`, year listings in `ustr_press/listings/` | first sighting; a year's listing is fetched again until it has settled |

Every stored item carries when it was fetched. One line per pull goes to `pulls.jsonl`. A failing source is
reported and the others still run.
"""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import logging
import re
import shutil
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import classify, net, sources

log = logging.getLogger(__name__)
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


def now_utc() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds")


def write_json(path: Path, obj, indent: int | None = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=indent, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


def write_text(path: Path, body: bytes, url: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    write_json(path.with_suffix(".meta.json"), {"url": url, "fetched_at": iso(now_utc()),
                                                "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)})


# ---------------------------------------------------------------- Federal Register

def months(since: date, until: date) -> list[tuple[date, date, str, date]]:
    """(first day, last day, 'YYYY-MM', the month's real last day) for each month from `since` to `until`."""
    out, d = [], date(since.year, since.month, 1)
    while d <= until:
        nxt = date(d.year + d.month // 12, d.month % 12 + 1, 1)
        end = nxt - timedelta(days=1)
        out.append((max(d, since), min(end, until), f"{d:%Y-%m}", end))
        d = nxt
    return out


def fr_query(source: str, first: date, last: date) -> str:
    params = [("per_page", str(sources.FR_PER_PAGE)), ("order", "oldest"),
              ("conditions[publication_date][gte]", first.isoformat()),
              ("conditions[publication_date][lte]", last.isoformat())]
    params.append(("conditions[type][]", "PRESDOCU") if source == sources.PRESIDENT
                  else ("conditions[agencies][]", sources.FR_AGENCIES[source]))
    params += [("fields[]", f) for f in sources.FR_FIELDS]
    return f"{sources.FR_DOCUMENTS}?{urllib.parse.urlencode(params)}"


def settled(path: Path, month_end: date) -> bool:
    """A month on disk that was fetched FR_SETTLE_DAYS after it ended is not fetched again."""
    if not path.exists():
        return False
    fetched = datetime.fromisoformat(json.loads(path.read_text())["fetched_at"]).date()
    return fetched >= month_end + timedelta(days=sources.FR_SETTLE_DAYS)


def pull_fr(raw: Path, since: date, now: datetime) -> dict:
    fetched, skipped, docs = 0, 0, 0
    for source in [*sources.FR_AGENCIES, sources.PRESIDENT]:
        for first, last, label, month_end in months(since, now.date()):
            path = raw / "fr" / source / f"{label}.json"
            if settled(path, month_end):
                skipped += 1
                continue
            url, results, count = fr_query(source, first, last), [], 0
            page_url: str | None = url
            while page_url:
                payload = json.loads(net.get(page_url))
                count = payload.get("count", 0)
                if count > sources.FR_MAX_RESULTS:
                    raise RuntimeError(f"{source} {label}: {count} results, over the API's cap; split the window")
                results += payload.get("results", [])
                page_url = payload.get("next_page_url") if payload.get("results") else None
            write_json(path, {"source": source, "window": [first.isoformat(), last.isoformat()], "request_url": url,
                              "fetched_at": iso(now_utc()), "count": count, "results": results})
            fetched += 1
            docs += len(results)
    return {"windows_fetched": fetched, "windows_settled": skipped, "documents_in_fetched_windows": docs}


def fr_documents(raw: Path) -> Iterable[tuple[str, dict]]:
    for source in [*sources.FR_AGENCIES, sources.PRESIDENT]:
        for path in sorted((raw / "fr" / source).glob("*.json")):
            for doc in json.loads(path.read_text())["results"]:
                yield source, doc


def pull_fr_texts(raw: Path, since: date, now: datetime, limit: int | None = None) -> dict:
    """Bodies of the documents worth reading (classify.wants_text), each fetched once."""
    fetched, missing = 0, 0
    for source, doc in fr_documents(raw):
        if not classify.wants_text(doc, source):
            continue
        path = raw / "fr" / "text" / f"{doc['document_number']}.txt"
        if path.exists():
            continue
        if not doc.get("raw_text_url"):
            missing += 1
            continue
        if limit is not None and fetched >= limit:
            break
        try:
            write_text(path, net.get(doc["raw_text_url"], accept="text/plain, */*"), doc["raw_text_url"])
            fetched += 1
        except net.NotFound:
            missing += 1
    return {"texts_fetched": fetched, "texts_missing": missing}


# ---------------------------------------------------------------- public inspection

def _pi_wanted(item: dict) -> bool:
    slugs = {a.get("slug") for a in item.get("agencies") or []}
    return (item.get("type") == "Presidential Document" or "executive-office-of-the-president" in slugs
            or bool(slugs & set(sources.FR_AGENCIES.values())))


def pi_source(item: dict) -> str:
    """Which FR source key a public-inspection document belongs to."""
    slugs = {a.get("slug") for a in item.get("agencies") or []}
    if item.get("type") == "Presidential Document" or "executive-office-of-the-president" in slugs:
        return sources.PRESIDENT
    return next((k for k, s in sources.FR_AGENCIES.items() if s in slugs), "other")


def pi_as_fr(item: dict) -> dict:
    """A public-inspection item in the shape of an FR document (as far as it goes)."""
    subtype = None
    title = item.get("title") or ""
    for s in (item.get("subject_1"), item.get("subject_2"), title):
        for word, sub in (("Proclamation", "Proclamation"), ("Executive Order", "Executive Order"),
                          ("Memorandum", "Memorandum")):
            if s and word in s:
                subtype = subtype or sub
    return {"document_number": item["document_number"], "title": re.sub(r"\s+", " ", title).strip(),
            "type": "Presidential Document" if item.get("type") == "Presidential Document" else item.get("type"),
            "subtype": subtype, "docket_ids": item.get("docket_numbers") or [], "raw_text_url": item.get("raw_text_url"),
            "html_url": item.get("html_url"), "publication_date": item.get("publication_date"),
            "agencies": item.get("agencies")}


def pull_public_inspection(raw: Path, since: date, now: datetime) -> dict:
    payload = json.loads(net.get(sources.FR_PUBLIC_INSPECTION))
    new, texts = 0, 0
    for item in payload.get("results", []):
        if not _pi_wanted(item):
            continue
        path = raw / "public_inspection" / f"{item['document_number']}.json"
        if not path.exists():
            write_json(path, {"first_seen_at": iso(now_utc()), "item": item})
            new += 1
        doc = pi_as_fr(item)
        tpath = raw / "public_inspection" / "text" / f"{item['document_number']}.txt"
        if doc["raw_text_url"] and not tpath.exists() and classify.wants_text(doc, pi_source(item)):
            try:
                write_text(tpath, net.get(doc["raw_text_url"], accept="text/plain, */*"), doc["raw_text_url"])
                texts += 1
            except net.NotFound:
                pass
    return {"listed": len(payload.get("results", [])), "new": new, "texts_fetched": texts}


# ---------------------------------------------------------------- RSS feeds

def rss_items(body: bytes) -> list[dict]:
    channel = ET.fromstring(body).find("channel")
    out = []
    for it in channel.findall("item") if channel is not None else []:
        pub = it.findtext("pubDate")
        out.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(),
                    "guid": (it.findtext("guid") or "").strip(),
                    "published_at": iso(parsedate_to_datetime(pub)) if pub else None,
                    "categories": [c.text for c in it.findall("category") if c.text],
                    "html": it.findtext(CONTENT) or it.findtext("description") or ""})
    return out


def wh_id(link: str) -> str:
    """'https://www.whitehouse.gov/presidential-actions/2026/10/adjusting-imports-of-robotics-.../' ->
    '2026-10-adjusting-imports-of-robotics-industrial-machinery-and-their-parts-a-<hash8>'."""
    m = re.search(r"/(\d{4})/(\d{2})/([^/]+)/?$", link)
    h = hashlib.sha1(link.encode()).hexdigest()[:8]
    if not m:
        return h
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)[:60].rstrip('-')}-{h}"


_SKIP_CATEGORIES = {"Nominations & Appointments"}


def pull_white_house(raw: Path, since: date, now: datetime, max_pages: int = 60) -> dict:
    """Page 1 every time; older pages only until one holds an item already stored or one older than `since`."""
    new, pages = 0, 0
    for page in range(1, max_pages + 1):
        url = sources.WHITE_HOUSE_FEED if page == 1 else f"{sources.WHITE_HOUSE_FEED}?paged={page}"
        try:
            items = rss_items(net.get(url, accept=sources.RSS))
        except net.NotFound:
            break
        pages += 1
        caught_up = not items
        for it in items:
            if it["published_at"] and it["published_at"][:10] < since.isoformat():
                caught_up = True
                continue
            if set(it["categories"]) & _SKIP_CATEGORIES:
                continue
            path = raw / "white_house" / f"{wh_id(it['link'])}.json"
            if path.exists():
                caught_up = True
                continue
            write_json(path, {**it, "first_seen_at": iso(now_utc())})
            new += 1
        if caught_up:
            break
    return {"pages": pages, "new": new}


_CSMS_NUMBER = re.compile(r"CSMS\s*#\s*(\d+)", re.I)


def pull_csms(raw: Path, since: date, now: datetime) -> dict:
    items = rss_items(net.get(sources.CSMS_FEED, accept=sources.RSS))
    new = 0
    for it in items:
        m = _CSMS_NUMBER.search(it["title"])
        number = m.group(1) if m else it["guid"]
        if not number:
            continue
        path = raw / "csms" / f"{number}.json"
        if not path.exists():
            write_json(path, {**it, "number": number, "first_seen_at": iso(now_utc())})
            new += 1
    oldest = min((it["published_at"] for it in items if it["published_at"]), default=None)
    return {"in_feed": len(items), "new": new, "feed_oldest": oldest}


# ---------------------------------------------------------------- attachments

# A proclamation's goods are often only in its annexes: PDFs its White House post links (the Federal Register prints
# them as images), and the files CBP attaches to its message (the HTS list). The post's own print ('eo-14257.pdf')
# holds the post's text and is not fetched.
_WH_FILE = re.compile(r'href="(https://www\.whitehouse\.gov/wp-content/uploads/[^"#?]+?\.pdf)"', re.I)
_CBP_FILE = re.compile(r'href="(https://content\.govdelivery\.com/attachments/[^"#?]+?\.pdf)"', re.I)
_OWN_PRINT = re.compile(r"^eo-\d+\.pdf$", re.I)


def attachment_links(page: str) -> list[str]:
    links = [html.unescape(u) for u in _WH_FILE.findall(page) + _CBP_FILE.findall(page)]
    return list(dict.fromkeys(u for u in links if not _OWN_PRINT.match(u.rsplit("/", 1)[-1])))


def attachment_stem(url: str) -> str:
    """'.../2026/09/28/file_attachments/3795898/ANNEX-I-DAIRY.pdf' -> 'ANNEX-I-DAIRY-<hash8 of the URL>'."""
    name = urllib.parse.unquote(url.rsplit("/", 1)[-1])[:-4]
    return f"{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')[:60]}-{hashlib.sha1(url.encode()).hexdigest()[:8]}"


# poppler's pdftotext, keeping the page's layout: an annex's labels ('a. deleting the following subheadings:') stay
# above the codes they head, which a reader of the PDF's text objects alone (pypdf) puts in another order
TEXT_BY = "pdftotext -layout"


def pdf_text(path: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True, check=True,
                          timeout=120).stdout.decode("utf-8", errors="replace")


def pdftotext_ready() -> bool:
    return shutil.which("pdftotext") is not None


def _need_reader() -> None:
    """Asked only when a file is to be read: a pull with nothing new runs without poppler, and one that has a file to
    read fails before fetching it rather than store a file whose text was never read."""
    if not pdftotext_ready():
        raise RuntimeError("pdftotext is not installed (Debian: poppler-utils): the files left were not fetched")


def _read_pdf(path: Path) -> tuple[str, str | None]:
    try:
        return pdf_text(path), None
    except (subprocess.SubprocessError, OSError) as e:      # a damaged file is kept and reported
        return "", f"{type(e).__name__}: {e}"


def pull_attachments(raw: Path, since: date, now: datetime) -> dict:
    """The files the stored White House posts and CSMS messages link, each fetched once with its text. A CSMS message
    names its attachments at its end ('ANNEX-I-DAIRY.pdf') and only its bulletin page links them: that page is
    fetched, once, for a message that names a PDF. A file's `.meta.json` lists the documents that link it. A stored
    file's text is read again from it when the extractor (TEXT_BY) has changed."""
    wanted: dict[str, set[str]] = {}
    for p in sorted((raw / "white_house").glob("*.json")):
        for u in attachment_links(json.loads(p.read_text(encoding="utf-8")).get("html") or ""):
            wanted.setdefault(u, set()).add(f"wh:{p.stem}")
    pages = 0
    for p in sorted((raw / "csms").glob("*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        page = raw / "csms" / "pages" / f"{p.stem}.html"
        if ".pdf" in (it.get("html") or "").lower() and it.get("link") and not page.exists():
            try:
                write_text(page, net.get(it["link"], accept=sources.HTML), it["link"])
                pages += 1
            except net.NotFound:
                pass
        linked = (it.get("html") or "") + (page.read_text(encoding="utf-8", errors="replace") if page.exists() else "")
        for u in attachment_links(linked):
            wanted.setdefault(u, set()).add(f"csms:{p.stem}")
    folder = raw / "attachments"
    fetched, missing, unreadable, reread = 0, 0, 0, 0
    for url, docs in wanted.items():
        stem = attachment_stem(url)
        pdf, meta_path = folder / f"{stem}.pdf", folder / f"{stem}.meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("text_by") != TEXT_BY:
                _need_reader()
                text, error = _read_pdf(pdf)
                (folder / f"{stem}.txt").write_text(text, encoding="utf-8")
                meta.update({"text_by": TEXT_BY, "text_chars": len(text), "text_error": error})
                reread += 1
            write_json(meta_path, {**meta, "linked_from": sorted(docs | set(meta["linked_from"]))})
            continue
        _need_reader()
        try:
            body = net.get(url, accept="application/pdf, */*")
        except net.NotFound:
            missing += 1
            continue
        folder.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(body)
        text, error = _read_pdf(pdf)
        unreadable += error is not None
        (folder / f"{stem}.txt").write_text(text, encoding="utf-8")
        write_json(meta_path, {"url": url, "name": urllib.parse.unquote(url.rsplit("/", 1)[-1]),
                               "fetched_at": iso(now_utc()), "sha256": hashlib.sha256(body).hexdigest(),
                               "bytes": len(body), "linked_from": sorted(docs), "text_by": TEXT_BY,
                               "text_chars": len(text), "text_error": error})
        fetched += 1
    return {"linked": len(wanted), "fetched": fetched, "missing": missing, "unreadable": unreadable,
            "texts_read_again": reread, "pages_fetched": pages}


# ---------------------------------------------------------------- USITC

def pull_hts(raw: Path, since: date, now: datetime) -> dict:
    releases = json.loads(net.get(sources.HTS_RELEASES))
    write_json(raw / "hts" / "releases.json", {"fetched_at": iso(now_utc()), "releases": releases})
    fetched = 0
    for rel in releases:
        if rel.get("status") != "current":
            continue
        path = raw / "hts" / "ch99" / f"{rel['name']}.json"
        if path.exists():
            continue
        rows = json.loads(net.get(sources.HTS_CH99, timeout=sources.BIG_TIMEOUT_S))
        keep = [{k: r.get(k) for k in ("htsno", "indent", "description", "general", "special", "other")}
                for r in rows if r.get("htsno")]
        write_json(path, {"release": rel["name"], "release_start": rel.get("releaseStartDate"),
                          "fetched_at": iso(now_utc()), "rows": keep}, indent=None)
        fetched += 1
    return {"releases": len(releases), "ch99_fetched": fetched}


IDS_DATES = ["Start Date", "Initiating Document Received Date", "Date of Publication of FR Notice (NOI)", "Vote Date",
             "Determination Date", "Views Date", "Investigation End Date", "Investigation Termination Date",
             "Commerce Initiation Date", "Commerce Preliminary AD Determination Date",
             "Commerce Preliminary CVD Determination Date", "Commerce Final AD Determination Date",
             "Commerce Final Determination Date", "Target Date", "Hearing/Conf Start Date"]


def ids_date(v) -> str | None:
    """IDS writes dates as 'MM-DD-YYYY' or {'date': ISO, 'isNa': bool}; -> 'YYYY-MM-DD' or None."""
    if isinstance(v, dict):
        if v.get("isNa") or not v.get("date"):
            return None
        return str(v["date"])[:10]
    if isinstance(v, str):
        m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", v.strip())
        if m:
            return f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", v.strip()):
            return v.strip()[:10]
    return None


def _name(x):
    """IDS objects name themselves 'Name' (phases, types) or 'name' (countries)."""
    return x.get("Name", x.get("name")) if isinstance(x, dict) else x


IDS_REDUCER = 3      # raise when reduce_ids keeps more: the next pull then fetches the dump again, whatever its age


def reduce_ids(record: dict) -> dict:
    """One IDS investigation record, without staff, participants and documents: numbers, phase, status, countries,
    product, dates, per-number determinations and votes, and Commerce orders. A safeguard (Section 201) record has
    no determinations: the Commission's vote as a whole ('Affirmative', 'Negative', 'Tie') is its outcome."""
    subs = []
    for s in record.get("Sub-investigation") or []:
        votes = [v for v in s.get("Votes") or [] if _name(v.get("Vote Type")) == "Investigation Vote"]
        dets = [_name(d.get("Determination")) for v in votes for d in v.get("Determinations") or []]
        subs.append({"number": s.get("Investigation Number"), "phase": _name(s.get("Investigation Phase")),
                     "country": _name(s.get("Country")), "category": _name(s.get("Investigation Categories")),
                     "determinations": [d for d in dets if d],
                     "votes": [n for v in votes if (n := _name(v.get("Vote")))]})
    orders = [{"case": o.get("Commerce Order/Case Number"),
               "number": (o.get("Sub-Investigation") or {}).get("Investigation Number"),
               "order_date": ids_date(o.get("Order Issuance/Suspension Agreement Date"))}
              for o in record.get("Commerce Orders") or []]
    hts = record.get("HTS Number")
    return {
        "investigation_id": record.get("Investigation ID"), "case_id": record.get("Case ID"),
        "number": record.get("official_investigation_number") or record.get("Investigation Number"),
        "type": _name(record.get("Investigation Type")), "phase": _name(record.get("Investigation Phase")),
        "status": _name(record.get("Investigation Status")),
        "categories": [_name(c) for c in record.get("Investigation Categories") or []],
        "countries": [_name(c) for c in record.get("Countries") or []], "topic": record.get("Topic"),
        "title": record.get("Full Title"), "fr_citation": record.get("F.R. Citation for Notice of Institution"),
        "dates": {k: ids_date(record.get(k)) for k in IDS_DATES if ids_date(record.get(k))},
        "subs": subs, "orders": orders,
        "hts": [h if isinstance(h, str) else _name(h) for h in (hts if isinstance(hts, list) else [hts] if hts else [])],
    }


def pull_usitc(raw: Path, since: date, now: datetime) -> dict:
    snaps = sorted((raw / "usitc").glob("ids-*.json.gz"))
    if snaps:
        with gzip.open(snaps[-1], "rt", encoding="utf-8") as fh:
            head = json.load(fh)
        last = datetime.fromisoformat(head["fetched_at"])
        if now - last < timedelta(hours=sources.USITC_IDS_EVERY_H) and head.get("reducer", 1) == IDS_REDUCER:
            return {"skipped": "fetched within the last day", "snapshot": snaps[-1].name}
    data = json.loads(net.get(sources.USITC_IDS, timeout=sources.BIG_TIMEOUT_S))
    keep_from = (since - timedelta(days=365)).isoformat()
    rows = []
    for r in data.get("data", []):
        if _name(r.get("Investigation Type")) != "Import Injury":
            continue
        red = reduce_ids(r)
        if max(red["dates"].values(), default="") >= keep_from:
            rows.append(red)
    path = raw / "usitc" / f"ids-{now:%Y%m%d}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump({"fetched_at": iso(now_utc()), "source_date": data.get("date"), "reducer": IDS_REDUCER,
                   "records": rows}, fh)
    tmp.replace(path)
    return {"records_in_dump": len(data.get("data", [])), "kept": len(rows), "snapshot": path.name}


# ---------------------------------------------------------------- USTR press releases

_USTR_YEAR = re.compile(r'<a\b[^>]*\bhref="([^"]*/press-releases/[^"/]+)"[^>]*>\s*(\d{4})\s*</a>', re.I)
_USTR_ITEM = re.compile(r'<li\b[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*<br\s*/?>\s*<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>',
                        re.I | re.S)
_USTR_LINK = re.compile(r"/press-releases/(\d{4})/([a-z]+)/([^/?#]+)/?$", re.I)
_MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november "
                                      "december".split(), 1)}


def ustr_years(body: bytes) -> dict[int, str]:
    """The press office's index -> {year: the page that lists that year's releases}. The pages are not named by a
    rule ('.../press-releases/2026', '.../press-releases/2025-0'), so the links are read, not built."""
    out: dict[int, str] = {}
    for href, year in _USTR_YEAR.findall(body.decode("utf-8", errors="replace")):
        out.setdefault(int(year), urllib.parse.urljoin(sources.USTR_PRESS, html.unescape(href)))
    return out


def ustr_listing(body: bytes) -> list[dict]:
    """A year's page -> its releases as listed: the day, the link and the title of each."""
    out = []
    for day, href, title in _USTR_ITEM.findall(body.decode("utf-8", errors="replace")):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", title))).strip()
        out.append({"date": day, "link": urllib.parse.urljoin(sources.USTR_PRESS, html.unescape(href)), "title": text})
    return out


def ustr_id(link: str, day: str = "") -> str:
    """'.../press-releases/2026/june/ustr-announces-initiation-section-301-investigation-germanys-...' ->
    '2026-06-ustr-announces-initiation-section-301-investigation-germanys-<hash8>'. A link filed elsewhere on the
    site takes the month of its listed day."""
    h = hashlib.sha1(link.encode()).hexdigest()[:8]
    m = _USTR_LINK.search(link)
    if m and m.group(2).lower() in _MONTHS:
        return f"{m.group(1)}-{_MONTHS[m.group(2).lower()]:02d}-{m.group(3)[:60].rstrip('-')}-{h}"
    slug = re.sub(r"[^a-z0-9-]+", "-", link.rstrip("/").rsplit("/", 1)[-1].lower())[:60].strip("-")
    return "-".join(x for x in (day[:7], slug, h) if x)


def pull_ustr_press(raw: Path, since: date, now: datetime) -> dict:
    """The index and each year's listing not yet settled (the current year, every time): a release is stored at its
    first sighting, with when that was. Then the page of each release worth reading (classify.ustr_release_wanted),
    fetched once."""
    years = ustr_years(net.get(sources.USTR_PRESS, accept=sources.HTML))
    if not years:
        raise RuntimeError("the USTR press index links no year pages: its layout has changed")
    folder = raw / "ustr_press"
    listed, new, fetched = 0, 0, 0
    for year in range(since.year, now.year + 1):
        state = folder / "listings" / f"{year}.json"
        if year not in years or settled(state, date(year, 12, 31)):
            continue
        items = ustr_listing(net.get(years[year], accept=sources.HTML))
        write_json(state, {"year": year, "request_url": years[year], "fetched_at": iso(now_utc()), "items": items})
        fetched += 1
        listed += len(items)
        for it in items:
            path = folder / f"{ustr_id(it['link'], it['date'])}.json"
            if it["date"] >= since.isoformat() and not path.exists():
                write_json(path, {**it, "first_seen_at": iso(now_utc())})
                new += 1
    texts = 0
    for path in sorted(folder.glob("*.json")):
        it = json.loads(path.read_text(encoding="utf-8"))
        tpath = folder / "text" / f"{path.stem}.html"
        if tpath.exists() or not classify.ustr_release_wanted(it["title"]):
            continue
        try:
            write_text(tpath, net.get(it["link"], accept=sources.HTML), it["link"])
            texts += 1
        except net.NotFound:
            pass
    return {"years_listed": sorted(years), "listings_fetched": fetched, "listed": listed, "new": new,
            "texts_fetched": texts}


# ---------------------------------------------------------------- one pull

PULLERS: dict[str, Callable[[Path, date, datetime], dict]] = {
    "fr": pull_fr, "public_inspection": pull_public_inspection, "white_house": pull_white_house, "csms": pull_csms,
    "attachments": pull_attachments, "hts": pull_hts, "usitc": pull_usitc, "ustr_press": pull_ustr_press,
}


def pull(out: Path, since: date = sources.SINCE, only: Iterable[str] = sources.ALL_SOURCES, texts: bool = True,
         now: datetime | None = None) -> dict:
    """Run each source once; a failure is recorded and the next source still runs."""
    now = now or now_utc()
    raw = out / "raw"
    report: dict = {"started_at": iso(now), "since": since.isoformat(), "sources": {}}
    for name in only:
        try:
            report["sources"][name] = PULLERS[name](raw, since, now)
        except Exception as e:  # noqa: BLE001 (one source down must not stop the others)
            log.exception("source %s failed", name)
            report["sources"][name] = {"error": f"{type(e).__name__}: {e}"}
    if texts and "fr" in only:
        try:
            report["sources"]["fr_texts"] = pull_fr_texts(raw, since, now)
        except Exception as e:  # noqa: BLE001
            log.exception("FR bodies failed")
            report["sources"]["fr_texts"] = {"error": f"{type(e).__name__}: {e}"}
    report["finished_at"] = iso(now_utc())
    report["errors"] = sorted(k for k, v in report["sources"].items() if "error" in v)
    raw.mkdir(parents=True, exist_ok=True)
    with (raw / "pulls.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(report, default=str) + "\n")
    return report
