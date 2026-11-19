"""Fetch from the Federal Register API into raw/fr/ under the data dir. Sequential requests with a pause between.

Three things are stored, each with the time it was fetched:

- `raw/fr/documents/<YYYY>_p<N>.json`: every USTR document published in the window, all FR_FIELDS. One file per
  response page, wrapping the response with `request_url`, `fetched_at` and the window.
- `raw/fr/term/<YYYY>_p<N>.json`: the same window queried with the FR full-text search for "Section 301"
  (document number and publication date only). This is the search engine's verdict, kept as one of the scope signals.
- `raw/fr/text/<document_number>.txt` and `.meta.json`: the plain-text body of each document in scope, for the
  docket numbers the API's `docket_ids` field leaves out.

The quarantine is checked on the window before any request and on every document before anything is written.
"""

import hashlib
import json
import logging
import time
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

from . import config, parse, quarantine

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT_S) as resp:  # noqa: S310 (fixed https host)
        body = resp.read()
    time.sleep(config.REQUEST_SLEEP_S)
    return body


def query_url(start: date, end: date, fields: list[str], term: str | None = None, page: int = 1) -> str:
    params: list[tuple[str, str]] = [
        ("per_page", str(config.FR_PER_PAGE)),
        ("page", str(page)),
        ("order", "oldest"),
        ("conditions[agencies][]", config.FR_AGENCY),
        ("conditions[publication_date][gte]", start.isoformat()),
        ("conditions[publication_date][lte]", end.isoformat()),
    ]
    if term:
        params.append(("conditions[term]", term))
    params += [("fields[]", f) for f in fields]
    return f"{config.FR_API}?{urllib.parse.urlencode(params)}"


def year_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Calendar-year slices of [start, end]: USTR publishes well under 2,000 documents a year."""
    out = []
    for y in range(start.year, end.year + 1):
        out.append((max(start, date(y, 1, 1)), min(end, date(y, 12, 31))))
    return out


def _fetch_window(start: date, end: date, fields: list[str], term: str | None, out_dir: Path) -> list[dict]:
    quarantine.check_window(start, end)
    results: list[dict] = []
    page = 1
    while True:
        url = query_url(start, end, fields, term, page)
        fetched_at = _now()
        payload = json.loads(_get(url))
        rows = payload.get("results", [])
        quarantine.check_documents(rows)   # before anything is written
        count = payload.get("count", 0)
        if count > config.FR_MAX_RESULTS:
            raise RuntimeError(f"{start}..{end}: {count} results, over the API's {config.FR_MAX_RESULTS} cap; "
                               "split the window")
        wrapper = {"request_url": url, "fetched_at": fetched_at, "window": [start.isoformat(), end.isoformat()],
                   "term": term, "page": page, "response": payload}
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{start.year}_p{page}.json").write_text(json.dumps(wrapper, indent=1))
        results += rows
        log.info("%s..%s page %d: %d rows (count %d)", start, end, page, len(rows), count)
        if not payload.get("next_page_url") or not rows:
            break
        page += 1
    return results


def fetch_fr(start: date, end: date, data_dir: Path, texts: bool = True, refresh_texts: bool = False) -> dict:
    """Fetch all USTR documents and the Section 301 search matches in [start, end], then the in-scope bodies."""
    quarantine.check_window(start, end)
    raw = data_dir / "raw/fr"
    docs: list[dict] = []
    term_hits: set[str] = set()
    for ws, we in year_windows(start, end):
        docs += _fetch_window(ws, we, config.FR_FIELDS, None, raw / "documents")
        hits = _fetch_window(ws, we, ["document_number", "publication_date"], config.FR_TERM, raw / "term")
        term_hits |= {r["document_number"] for r in hits}
    in_scope = [d for d in docs if parse.scope(d, d["document_number"] in term_hits)[0]]
    n_text = 0
    if texts:
        for d in in_scope:
            n_text += fetch_text(d, raw / "text", refresh_texts)
    return {"documents": len(docs), "term_hits": len(term_hits), "in_scope": len(in_scope), "texts_fetched": n_text}


def fetch_text(doc: dict, out_dir: Path, refresh: bool = False) -> int:
    """Store one document's plain-text body. Returns 1 if fetched, 0 if already there or no URL."""
    quarantine.check_date(doc.get("publication_date"), f"document {doc.get('document_number')}")
    url = doc.get("raw_text_url")
    path = out_dir / f"{doc['document_number']}.txt"
    if not url or (path.exists() and not refresh):
        return 0
    fetched_at = _now()
    body = _get(url)
    out_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    meta = {"document_number": doc["document_number"], "url": url, "fetched_at": fetched_at,
            "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=1))
    return 1
