"""Fetch the official sources into `<out>/raw/`. Network only here (through `net.get`); parsing happens in `build`.

| source | stored | kept |
|---|---|---|
| Federal Register: USTR, BIS, ITA, ITC, CBP and presidential documents | `fr/<source>/<YYYY-MM>.json`, bodies in `fr/text/` | a month is fetched again until it has settled |
| FR public inspection (today's list) | `public_inspection/<document number>.json`, bodies in `public_inspection/text/` | first sighting |
| White House presidential actions | `white_house/<id>.json` | first sighting; nominations skipped |
| CBP CSMS (last 100 messages) | `csms/<number>.json` | first sighting: the feed forgets after ~11 weeks |
| USITC HTS releases, chapter 99 | `hts/releases.json`, `hts/ch99/<release>.json` | one chapter 99 per release |
| USITC Investigations Data System | `usitc/ids-<YYYYMMDD>.json.gz` | import-injury records, reduced |

Every stored item carries when it was fetched. One line per pull goes to `pulls.jsonl`. A failing source is
reported and the others still run.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import re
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
             "Commerce Final Determination Date", "Target Date"]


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


def reduce_ids(record: dict) -> dict:
    """One IDS investigation record, without staff, participants and documents: numbers, phase, status, countries,
    product, dates, per-number determinations and Commerce orders."""
    subs = []
    for s in record.get("Sub-investigation") or []:
        dets = [_name(d.get("Determination")) for v in s.get("Votes") or [] for d in v.get("Determinations") or []
                if _name(v.get("Vote Type")) == "Investigation Vote"]
        subs.append({"number": s.get("Investigation Number"), "phase": _name(s.get("Investigation Phase")),
                     "country": _name(s.get("Country")), "category": _name(s.get("Investigation Categories")),
                     "determinations": [d for d in dets if d]})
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
            last = datetime.fromisoformat(json.load(fh)["fetched_at"])
        if now - last < timedelta(hours=sources.USITC_IDS_EVERY_H):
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
        json.dump({"fetched_at": iso(now_utc()), "source_date": data.get("date"), "records": rows}, fh)
    tmp.replace(path)
    return {"records_in_dump": len(data.get("data", [])), "kept": len(rows), "snapshot": path.name}


# ---------------------------------------------------------------- one pull

PULLERS: dict[str, Callable[[Path, date, datetime], dict]] = {
    "fr": pull_fr, "public_inspection": pull_public_inspection, "white_house": pull_white_house, "csms": pull_csms,
    "hts": pull_hts, "usitc": pull_usitc,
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
