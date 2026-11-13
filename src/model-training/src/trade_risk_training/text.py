"""The student's input text: the fields Jev was shown, minus the date, in one line.

`slug` is a copy of data-processor's jev_lab.inputs.slug (the URL words Jev saw); tests/test_text.py checks it against
pairs that function produced. The model-deploy service keeps its own copy of this module, checked the same way, so
the text it scores is the text the student was trained on.
"""

import re

TEXT_VERSION = 1           # bump when render() changes: a bundle records the version it was trained with
FIELDS = ("title", "source", "url_words", "locations", "organizations")
SLUG_JUNK = re.compile(r"\.(?:html?|php|aspx?|cms)$|[0-9]{5,}")
MAX_NAMES = 8              # jev_lab.inputs.names keeps at most 8 locations and 8 organizations


def slug(url) -> str:
    """https://site.com/news/2026/10/14/trump-waives-russia-sanctions-1234.html -> 'trump waives russia sanctions'"""
    if not isinstance(url, str):
        return ""
    parts = [p for p in url.split("?")[0].split("/")[3:] if p]
    words = SLUG_JUNK.sub(" ", " ".join(parts[-2:])).replace("-", " ").replace("_", " ")
    return " ".join(w for w in words.split() if not w.isdigit())[:200]


def _names(xs) -> list[str]:
    if xs is None or isinstance(xs, str):
        xs = [] if not xs else [xs]
    return list(dict.fromkeys(str(x).strip() for x in xs if str(x).strip()))[:MAX_NAMES]


def render(title, source=None, url_words=None, locations=None, organizations=None) -> str:
    """One article as the student reads it: 'title | source | url words | locations | organizations'."""
    parts = [str(title or "").strip(), str(source or "").strip(), str(url_words or "").strip(),
             ", ".join(_names(locations)), ", ".join(_names(organizations))]
    return " | ".join(parts)


def render_rows(df) -> list[str]:
    """render() over a frame with the FIELDS columns (the snapshot's articles.parquet)."""
    return [render(r.title, r.source, r.url_words, r.locations, r.organizations) for r in df.itertuples()]
