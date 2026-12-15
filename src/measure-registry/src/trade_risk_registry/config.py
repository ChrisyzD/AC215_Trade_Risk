"""Registry settings. Constants live here; anything that differs per environment comes from env vars."""

import os
import subprocess
from datetime import date
from pathlib import Path

DATA_DIR = Path(os.environ.get("REGISTRY_DATA_DIR", "data"))

# Sealed evaluation period (docs/archive/ambition/PLAN.md, sections 5 and 7). Nothing published on or after this date may
# be fetched, stored or processed. quarantine.py enforces it; tests/test_quarantine.py checks that it does.
QUARANTINE_START = date(2025, 1, 1)

# Scope of the first track
DEFAULT_START = date(2018, 1, 1)
DEFAULT_END = date(2024, 12, 31)

# Federal Register API: open, no key. At most 2,000 results per query, so fetches are split into yearly windows.
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
FR_AGENCY = "trade-representative-office-of-united-states"
FR_TERM = '"Section 301"'
FR_PER_PAGE = 1000
FR_MAX_RESULTS = 2000
FR_FIELDS = [
    "document_number", "citation", "type", "subtype", "action", "title", "abstract", "dates", "effective_on",
    "comments_close_on", "publication_date", "signing_date", "docket_ids", "regulation_id_numbers",
    "html_url", "pdf_url", "raw_text_url", "full_text_xml_url", "public_inspection_pdf_url",
    "correction_of", "corrections", "agencies",
]
REQUEST_SLEEP_S = 1.0          # between requests: sequential and polite
REQUEST_TIMEOUT_S = 60
USER_AGENT = "trade-risk-registry/0.1 (AC215 course project; research use)"


def code_version() -> str:
    """The git commit: GIT_SHA or CODE_VERSION from the environment (set in the image), else asked of git."""
    for var in ("GIT_SHA", "CODE_VERSION"):
        if os.environ.get(var) and os.environ[var] != "dev":
            return os.environ[var]
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5,
                             cwd=Path(__file__).parent)
        if out.returncode == 0:
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "dev"
