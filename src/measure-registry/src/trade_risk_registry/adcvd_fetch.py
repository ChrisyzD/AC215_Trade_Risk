"""Fetch AD/CVD (antidumping and countervailing duty) investigation notices from the Federal Register.

Second track of the registry, after Section 301 (PLAN 9.4 lists AD/CVD as a cut; brought back because 301 alone has
too few settled events to tell models apart). Two agencies:

- ITC (international-trade-commission): institution, preliminary and final injury determinations, terminations.
  One ITC investigation number (701-TA-* countervailing, 731-TA-* antidumping) is one candidate.
- ITA (international-trade-administration, Commerce): initiation, preliminary and final dumping/subsidy
  determinations, postponements, orders. Titles only for now (features, not outcomes).

Stored under ``raw/adcvd/``: ``<agency>/<YYYY>H<1|2>_p<N>.json`` (one file per response page, with request URL and
fetch time) and ``text/<document_number>.txt`` for ITC notices about a product "From" a country. The quarantine is
checked on every window and every document before anything is written.
"""

import json
import logging
import re
import urllib.parse
from datetime import date
from pathlib import Path

from . import config, quarantine
from .fetch import _get, _now, fetch_text

log = logging.getLogger(__name__)

AGENCIES = {"itc": "international-trade-commission", "ita": "international-trade-administration"}
FIELDS = ["document_number", "title", "type", "action", "abstract", "publication_date", "raw_text_url", "html_url",
          "docket_ids"]


def half_year_windows(start: date, end: date) -> list[tuple[date, date, str]]:
    out = []
    for y in range(start.year, end.year + 1):
        for h, (a, b) in enumerate([(date(y, 1, 1), date(y, 6, 30)), (date(y, 7, 1), date(y, 12, 31))], start=1):
            s, e = max(start, a), min(end, b)
            if s <= e:
                out.append((s, e, f"{y}H{h}"))
    return out


def _url(agency: str, start: date, end: date, page: int) -> str:
    params = [("per_page", str(config.FR_PER_PAGE)), ("page", str(page)), ("order", "oldest"),
              ("conditions[agencies][]", agency),
              ("conditions[publication_date][gte]", start.isoformat()),
              ("conditions[publication_date][lte]", end.isoformat())]
    params += [("fields[]", f) for f in FIELDS]
    return f"{config.FR_API}?{urllib.parse.urlencode(params)}"


def fetch_agency(key: str, start: date, end: date, raw: Path) -> list[dict]:
    """All documents of one agency in [start, end]; windows already on disk are read, not fetched again."""
    out_dir = raw / key
    docs: list[dict] = []
    for ws, we, label in half_year_windows(start, end):
        quarantine.check_window(ws, we)
        page = 1
        while True:
            path = out_dir / f"{label}_p{page}.json"
            if path.exists():
                payload = json.loads(path.read_text())["response"]
            else:
                url = _url(AGENCIES[key], ws, we, page)
                fetched_at = _now()
                payload = json.loads(_get(url))
                quarantine.check_documents(payload.get("results", []))
                if payload.get("count", 0) > config.FR_MAX_RESULTS:
                    raise RuntimeError(f"{key} {label}: {payload['count']} results, over the API cap")
                out_dir.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"request_url": url, "fetched_at": fetched_at, "agency": AGENCIES[key],
                                            "window": [ws.isoformat(), we.isoformat()], "page": page,
                                            "response": payload}, indent=1))
                log.info("%s %s page %d: %d rows (count %d)", key, label, page, len(payload.get("results", [])),
                         payload.get("count", 0))
            rows = payload.get("results", [])
            docs += rows
            if not payload.get("next_page_url") or not rows:
                break
            page += 1
    return docs


REVIEW = re.compile(r"five-year|five year|sunset|review", re.I)


def is_itc_adcvd(doc: dict) -> bool:
    """An ITC notice in an AD/CVD investigation: a product "From" a country (337 cases are not), not a review."""
    t = doc.get("title") or ""
    return " from " in t.lower() and "section 337" not in t.lower() and not REVIEW.search(t)


def fetch_adcvd(start: date, end: date, data_dir: Path, texts: bool = True) -> dict:
    quarantine.check_window(start, end)
    raw = data_dir / "raw/adcvd"
    itc = fetch_agency("itc", start, end, raw)
    ita = fetch_agency("ita", start, end, raw)
    wanted = [d for d in itc if is_itc_adcvd(d)]
    n_text = sum(fetch_text(d, raw / "text") for d in wanted) if texts else 0
    return {"itc_documents": len(itc), "ita_documents": len(ita), "itc_adcvd": len(wanted), "texts_fetched": n_text}
