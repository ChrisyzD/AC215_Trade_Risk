"""Where the official records come from, how politely they are fetched, and where they are written."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from .. import config

SINCE = date(2025, 1, 1)

USER_AGENT = "trade-risk-registry/0.2 (AC215 course project; research use)"
SLEEP_S = float(os.environ.get("OFFICIAL_SLEEP_S", "1.0"))   # after every request: one at a time
TIMEOUT_S = 60
BIG_TIMEOUT_S = 300          # the USITC dump is ~40 MB
RETRIES = 3
RSS = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
JSON = "application/json"
HTML = "text/html, */*;q=0.5"

# Federal Register: open API, no key. At most 2,000 results per query; a month of the busiest agency (ITA) is ~100.
FR_DOCUMENTS = "https://www.federalregister.gov/api/v1/documents.json"
FR_PUBLIC_INSPECTION = "https://www.federalregister.gov/api/v1/public-inspection-documents/current.json"
FR_PER_PAGE = 1000
FR_MAX_RESULTS = 2000
FR_AGENCIES = {
    "ustr": "trade-representative-office-of-united-states",
    "bis": "industry-and-security-bureau",
    "ita": "international-trade-administration",
    "itc": "international-trade-commission",
    "cbp": "u-s-customs-and-border-protection",
}
PRESIDENT = "president"      # queried by document type (PRESDOCU), not by agency
FR_FIELDS = [
    "document_number", "citation", "type", "subtype", "action", "title", "abstract", "dates", "effective_on",
    "comments_close_on", "publication_date", "signing_date", "docket_ids", "regulation_id_numbers", "html_url",
    "pdf_url", "raw_text_url", "public_inspection_pdf_url", "correction_of", "corrections", "agencies",
    "presidential_document_number", "proclamation_number", "executive_order_number",
]
# A month's window is fetched again on every pull until it has been fetched this many days after the month ended
FR_SETTLE_DAYS = 7

# White House presidential actions: WordPress RSS, 30 items a page, older pages at ?paged=N (back to 2025-01-20)
WHITE_HOUSE_FEED = "https://www.whitehouse.gov/presidential-actions/feed/"
# CBP Cargo Systems Messaging Service: the GovDelivery widget feed of the last 100 CSMS messages (~11 weeks), full
# text in each item. Older messages are only in CBP's monthly PDF archives, which are not read.
CSMS_FEED = "https://content.govdelivery.com/accounts/USDHSCBP/widgets/USDHSCBP_WIDGET_2.rss"
# USITC: the HTS release list, chapter 99 of the current release, and the Investigations Data System dump
HTS_RELEASES = "https://hts.usitc.gov/reststop/releaseList"
HTS_CH99 = "https://hts.usitc.gov/reststop/exportList?from=9903.01.01&to=9903.99.99&format=JSON&styles=false"
USITC_IDS = "https://ids.usitc.gov/investigations.json"
USITC_IDS_EVERY_H = 20       # the dump is regenerated about daily; fetched at most this often
USITC_CASE_URL = "https://ids.usitc.gov/case/{case}/investigation/{inv}"

# USTR press releases. The press office's index links one page per year, and a year's page lists every release of
# that year with its day; a release's own page holds its text. No feed carries them (the site feed keeps ten items
# of every kind). USTR announces a Section 301 step days before its Federal Register notice.
USTR_PRESS = "https://ustr.gov/about-us/policy-offices/press-office/press-releases"

# attachments reads what white_house and csms stored, so it runs after them
ALL_SOURCES = ("fr", "public_inspection", "white_house", "csms", "attachments", "hts", "usitc", "ustr_press")


def _repo_data() -> Path | None:
    """<repo>/data/official when this code runs from a checkout (the compose file sits at the repo root)."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "docker-compose.yml").exists():
            return parent / "data" / "official"
    return None


def out_dir(given: Path | None = None, sealed: Path | None = None) -> Path:
    """The official folder: `given`, else $OFFICIAL_DIR, else <repo>/data/official, else ./official.

    It must lie outside the registry's data folder (REGISTRY_DATA_DIR, and `sealed`, the CLI's --data-dir): that
    folder holds the sealed 2018-2024 registry, and the forecaster's containers mount it. A 2025 document there would
    break the seal.
    """
    env = os.environ.get("OFFICIAL_DIR")
    p = (given or (Path(env) if env else None) or _repo_data() or Path("official")).resolve()
    for folder in {config.DATA_DIR.resolve(), *([sealed.resolve()] if sealed else [])}:
        if p == folder or folder in p.parents:
            raise ValueError(f"{p} is inside the registry's data folder {folder}, which holds the sealed 2018-2024 "
                             "registry. Use a folder outside it (--out or OFFICIAL_DIR), e.g. <repo>/data/official.")
    return p
