"""The text of an official document, read from the raw files the registry keeps beside the record
(<API_OFFICIAL_DIR>/raw, written by `registry official-pull`).

measures.json holds what rules read from a document (its stage, countries, headings, rates, start). The verify agent
(v2/verify.py) sometimes needs the words themselves: to check a detail the fields do not carry, and to quote. A
document id from a measure's timeline maps to a file:

    fr:<number>      raw/fr/text/<number>.txt, else raw/public_inspection/text/<number>.txt   (HTML-wrapped text)
    wh:<slug>        raw/white_house/<slug>.json, field `html`
    csms:<number>    raw/csms/<number>.json, field `html`
    ustr:<slug>      raw/ustr_press/<slug>.json: the release's title only, so no text
    usitc:...        the USITC's case data, no text

A document's attachments (annexes as PDF, already turned to text by the registry) follow its own text, each under a
line that names it. Nothing is fetched here: a document with no file has no text.
"""

from __future__ import annotations

import html
import json
import re
import threading
from functools import lru_cache
from pathlib import Path

from trade_risk_api.v2 import official

_ID = re.compile(r"^(fr|wh|csms|ustr|usitc):([A-Za-z0-9][A-Za-z0-9._:-]{0,200})$")
_SCRIPT = re.compile(r"(?is)<(script|style|nav|header|footer)[^>]*>.*?</\1>")
_BLOCK = re.compile(r"(?i)<br\s*/?>|</(?:p|li|tr|div|h\d|pre|table)>")
_TAG = re.compile(r"<[^>]+>")
_PAGE = re.compile(r"\[\[Page \d+\]\]")
ATTACHED = "=== ATTACHMENT: {name} ==="
MAX_CHARS = 400_000         # of one document with its attachments: a tariff schedule is longer than anything read here

_LOCK = threading.Lock()
_ATTACHMENTS: dict[str, tuple[tuple, dict[str, list[Path]]]] = {}


def clean(raw: str | None) -> str:
    """HTML (or the Federal Register's HTML-wrapped plain text) as text: tags, scripts and entities removed, one
    blank line between blocks at most."""
    if not raw:
        return ""
    t = _BLOCK.sub("\n", _SCRIPT.sub(" ", raw))
    t = html.unescape(_TAG.sub(" ", t)).replace("\xa0", " ")
    t = _PAGE.sub(" ", t)
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r" ?\n ?", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _raw() -> Path | None:
    r = official.root()
    return r / "raw" if r else None


def _attachments(raw: Path) -> dict[str, list[Path]]:
    """Document id -> the text files of its attachments. Read again when the folder changes."""
    folder = raw / "attachments"
    if not folder.is_dir():
        return {}
    sig = (str(folder), folder.stat().st_mtime_ns)
    with _LOCK:
        cached = _ATTACHMENTS.get(str(folder))
        if cached and cached[0] == sig:
            return cached[1]
    out: dict[str, list[Path]] = {}
    for meta in sorted(folder.glob("*.meta.json")):
        try:
            j = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        txt = meta.with_name(meta.name[: -len(".meta.json")] + ".txt")
        if txt.is_file():
            for doc in j.get("linked_from") or []:
                out.setdefault(str(doc), []).append(txt)
    with _LOCK:
        _ATTACHMENTS[str(folder)] = (sig, out)
    return out


def _main(raw: Path, kind: str, name: str) -> str | None:
    if kind == "fr":
        for p in (raw / "fr" / "text" / f"{name}.txt", raw / "public_inspection" / "text" / f"{name}.txt"):
            if p.is_file():
                return clean(p.read_text(encoding="utf-8", errors="replace"))
        return None
    folder = {"wh": "white_house", "csms": "csms", "ustr": "ustr_press"}.get(kind)
    if folder is None:
        return None
    p = raw / folder / f"{name}.json"
    if not p.is_file():
        return None
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    body = clean(j.get("html") or j.get("text") or "")
    return "\n\n".join(x for x in (str(j.get("title") or "").strip(), body) if x) if body else None


@lru_cache(maxsize=256)
def _text(root: str, doc_id: str) -> str | None:
    m = _ID.match(doc_id)
    if not m or ".." in doc_id or "/" in doc_id:
        return None
    raw = Path(root)
    kind, name = m.group(1), m.group(2)
    parts = [t] if (t := _main(raw, kind, name)) else []
    for p in _attachments(raw).get(doc_id, []):
        try:
            body = p.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if body:
            parts.append(ATTACHED.format(name=p.stem) + "\n" + re.sub(r"\n{3,}", "\n\n", body))
    return "\n\n".join(parts)[:MAX_CHARS] if parts else None


def text(doc_id: str | None) -> str | None:
    """The document's text with its attachments', or None when the record holds only its title and link."""
    raw = _raw()
    if not doc_id or raw is None or not raw.is_dir():
        return None
    return _text(str(raw), str(doc_id))


def passages(body: str, find: str, around: int = 420, most: int = 6, limit: int = 7000) -> list[dict]:
    """The places where the words asked for occur: `find` is one or more phrases separated by commas or semicolons,
    matched without regard to case or spacing. Overlapping places are joined; at most `most`, `limit` characters."""
    spans: list[tuple[int, int]] = []
    for phrase in (p.strip() for p in re.split(r"[;,|]", find)):
        if len(phrase) < 2:
            continue
        rx = re.compile(r"\s+".join(re.escape(w) for w in phrase.split()), re.I)
        for i, mt in enumerate(rx.finditer(body)):
            if i >= most:
                break
            spans.append((max(0, mt.start() - around), min(len(body), mt.end() + around)))
    spans.sort()
    joined: list[list[int]] = []
    for a, b in spans:
        if joined and a <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    out, used = [], 0
    for a, b in joined[:most]:
        if used >= limit:
            break
        piece = body[a:b][: limit - used]
        used += len(piece)
        out.append({"at": a, "text": piece})
    return out
