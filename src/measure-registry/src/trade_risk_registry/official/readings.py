"""The model's readings in the official record: step 5 of docs/official-verification/PLAN_READING.md.

The reader is reading-v4 (official/reading.py, fingerprint FINGERPRINT), scored once on 80 sealed test documents
(tests/eval/reading/PILOT.md). Its rates and the countries a measure falls on met the plan's rule and are adopted.
Its dates did not (precision 0.897 of the 0.90 asked) and are taken by the user's decision of 2026-12-09, against
the rule. Everything else it reads stays with the rules.

Nothing here changes a rule's value, or anything that reads one: the matching of a measure to a user's lanes,
alerts, `next_date`, the linker, forecasts and their settlement all read the rules' fields as before. The model's
values are set beside them (`read`) for the page to show.

- **Cache.** `<out>/readings/cache/`: one file per part of a document, keyed by the part's text, the model and
  the prompt's fingerprint (reading.Cache, as the pilot keyed them). A document does not change once published,
  so it is read once.
- **Run** (`run`, `registry official-read`): reads the documents in scope that have no cached reading, newest
  first, at most WORKERS calls at a time. A public-inspection filing waits for its Federal Register printing, so
  that a document is read once. Every call goes to `<out>/readings/ledger.jsonl` with its price, and a run
  line to `runs.jsonl`. A run stops at its cap, and a UTC day's reading at the daily cap. This is the only part
  that needs the network and credentials.
- **Merge** (`load`, `block`): offline, inside official-build. A measure's documents are looked up in the cache.
  Their answers are checked again against the text (reading.check2 drops what the text does not bear out) and
  counted as the scorer counted them (`values`). They are then set beside the rules' values on the measure. An
  empty cache changes nothing: no `read` on any measure, no `readings` in the manifest.

What is shown ("If a field is adopted" in the plan) is decided per document and field:

- Where the rules read nothing, the model's values are added to the measure's (`added`, read by a model).
- Where the rules read values and the model's differ, the rules' values stand, the model's are kept (`held`), and
  the measure is marked for review (`review`).
- A value the rules hold too agrees (`agrees`).
- Rates are the exception (docs/official-verification/KNOWN_ISSUES.md, issue 1): a rate the model reads that the
  rules do not hold is added whatever the rules read in that document, and the difference is still marked for
  review. The rules' rates took scope text and background figures, which held back 326 rates the model had read
  right (its rates had precision 1.00 on the sealed test). Still display only: nothing reads `read`.

A measure's field draws on the documents its rules draw on:

- rates: its own documents of decided acts. For an antidumping or countervailing case, only acts that are its
  alone: a notice shared by several cases (AD and CVD orders in one notice, several countries' orders) lists each
  case's rates, and the reading does not say whose;
- countries: its root act's documents. For an antidumping or countervailing case, the case's country, which the
  rules know from the case number. When they do not, the model's country is used if it names exactly one. A measure
  the rules read as reaching every partner keeps that reach: the countries a model reads in it (the partners whose
  exemptions end, the ones with rates of their own, the ones it exempts) are held, not added.
- dates: all its documents. A document an antidumping or countervailing case shares with other cases (`Case`)
  gives it the dates that are not plainly another case's. The model's own words for a date (`what`) decide: the
  start or end of the other kind's provisional measures (one notice carries the AD and the CVD orders, with both
  cases' provisional periods), or a date that names only another case's country (one notice on several countries'
  cases: "Q&V questionnaire responses for Chinese producers" is not the Taiwan case's). Hearings, votes and
  deadlines that name neither stay on every case: the USITC's schedule is the same for all of them, and an aligned
  CVD final determination falls on its AD companion's day.

A value from another document, or one a shared document gives for another case, is kept as `elsewhere`. Examples:
a proposal's rates, a preliminary determination's margins, a later document's countries.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import reading as rd
from .countries import countries_in

log = logging.getLogger(__name__)

VERSION = rd.V4
FINGERPRINT = "a9c6e05c9afe2b46"      # reading-v4 with the settings it was scored with (a test pins it)
FOLDER = "readings"
WORKERS = 4                           # the most calls at a time: the project's quota is shared with layer 3 and verify
MIN_CHARS = 200                       # a document with less text than this is not read (its text is not in yet)
FAILED_TRIES = 2                      # a part whose calls failed this often is left until asked again (--retry-failed)
# The pilot's price of a reading-v4 call, measured on its 200 documents (2026-12-09): about USD 0.0087 a part plus
# 0.733 a million characters, on the `us` endpoint at today's prices. Prices double on 2027-01-01 (PRICE_FACTOR).
USD_PER_PART, USD_PER_CHAR = 0.0087, 0.733e-6
RESERVE = 1.5                         # a call holds this many times its estimate against the caps while it runs
QUOTE_CHARS = 240
FIELDS = ("rates", "countries", "dates")

# The rules' deadline kinds in the reading's terms, as the scorer compared them (scripts/reading_pilot.py).
DEADLINE_KIND = {"comments_close": "comments_close", "hearing": "hearing", "hearing_requests_close":
                 "hearing_requests_close", "commerce_preliminary": "determination_due",
                 "commerce_final": "determination_due"}
# A measure's dates (measures.measure_dates) in the reading's terms: a USITC conference is a hearing (guideline v1).
MEASURE_KIND = {**DEADLINE_KIND, "itc_conference": "hearing", "itc_hearing": "hearing",
                "itc_determination": "determination_due", "itc_vote": "other"}


def price_factor(day: datetime | None = None) -> float:
    """Vertex AI's prices for gemini-3.8-flash double on 2027-01-01."""
    return 2.0 if (day or datetime.now(UTC)).date().isoformat() >= "2027-01-01" else 1.0


def estimate(chars: int, parts: int = 1, day: datetime | None = None) -> float:
    """What reading a text of `chars` characters in `parts` calls costs, by the pilot's measured price (USD)."""
    return (USD_PER_PART * parts + USD_PER_CHAR * chars) * price_factor(day)


# ---------------------------------------------------------------- the folder

class Store:
    """`<out>/readings/`: the cache of answers, the ledger of calls, one line per run."""

    def __init__(self, out: Path) -> None:
        self.folder = Path(out) / FOLDER
        self.cache = rd.Cache(self.folder / "cache")
        self.ledger_path = self.folder / "ledger.jsonl"
        self.runs_path = self.folder / "runs.jsonl"

    def empty(self) -> bool:
        return not (self.cache.folder.is_dir() and any(self.cache.folder.glob("*.json")))

    def has(self, key: str) -> bool:
        return (self.cache.folder / f"{key}.json").exists()


def seed(store: Store, folder: Path) -> dict:
    """Copy the cached reading-v4 answers of another cache (the pilot's: tests/eval/reading/pilot/cache) into the
    store. Only answers under FINGERPRINT with a JSON answer are taken; one already there is left as it is."""
    n = Counter()
    for p in sorted(Path(folder).glob("*.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            n["unreadable"] += 1
            continue
        if rec.get("fingerprint") != FINGERPRINT or rec.get("version") != VERSION or rec.get("answer") is None:
            n["other_reader"] += 1
            continue
        if store.has(p.stem):
            n["there"] += 1
            continue
        store.cache.folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, store.cache.folder / p.name)
        n["copied"] += 1
    return dict(n)


# ---------------------------------------------------------------- the documents a reading covers

def in_scope(docs: list[dict]) -> list[dict]:
    """The documents official-build puts on measures (measures.build: in scope, and their other printings), but not
    the USITC's records, which are entries of a database, not documents with a text."""
    inside = {d["doc_id"] for d in docs if (d.get("rule") or "").startswith("in.")}
    inside |= {o for d in docs if d["doc_id"] in inside for o in d.get("same_as") or []}
    return [d for d in docs if d["doc_id"] in inside and d["source"] != "usitc"]


@dataclass
class Doc:
    row: dict
    sections: list[rd.Section]
    parts: list[rd.Part]
    keys: list[str]

    @property
    def chars(self) -> int:
        return sum(len(s.text) for s in self.sections)

    def text(self) -> str:
        """What the check reads: the sections, as the pilot joined them (reading_pilot.haystack_of)."""
        return "\n\n".join(s.text for s in self.sections)


def prepare(row: dict, raw: Path, attached: list[dict] | None = None) -> Doc | None:
    """The calls a document is read in, and their cache keys; None when the archive holds no text for it yet."""
    if len(rd.body_text(row, raw)) < MIN_CHARS:
        return None
    secs = rd.sections(row, raw, attached)
    parts = rd.parts(row["doc_id"], secs, limit=rd.PROMPTS[VERSION]["part_chars"])
    return Doc(row, secs, parts, [rd.cache_key(rd.sha(p.text), rd.MODEL, FINGERPRINT) for p in parts])


# ---------------------------------------------------------------- a reading's values, and the rules'

def _short(q: str | None) -> str:
    q = " ".join((q or "").split())
    return q if len(q) <= QUOTE_CHARS else q[:QUOTE_CHARS - 1] + "…"


def key(field: str, v: dict):
    """A value as the scorer compares it: a rate's number, a country's code, a date's kind and day."""
    return v["rate"] if field == "rates" else v["country"] if field == "countries" else f"{v['kind']} {v['date']}"


def values(kept: dict) -> dict[str, list[dict]]:
    """A checked reading's values, counted as the scorer counted them (scripts/reading_score.py of_reading): the
    rates whose status is not `mentions`, the countries of role subject, the dates with their kind. Each keeps the
    words it was read from; a value given twice (a rate for two companies) is kept once per thing it applies to."""
    out: dict[str, list[dict]] = {f: [] for f in FIELDS}
    seen: set = set()

    def put(field: str, v: dict, also: str = "") -> None:
        k = (field, key(field, v), also)
        if k not in seen:
            seen.add(k)
            out[field].append(v)

    for r in kept.get("rates") or []:
        if r.get("status") != "mentions":
            put("rates", {"rate": float(r["rate_percent"]), "status": r.get("status"),
                          "applies_to": r.get("applies_to") or "", "applies_to_kind": r.get("applies_to_kind"),
                          "quote": _short(r.get("quote"))}, " ".join((r.get("applies_to") or "").lower().split()))
    for c in kept.get("countries") or []:
        if c.get("role") == "subject":
            put("countries", {"country": str(c.get("country")).upper(), "quote": _short(c.get("quote"))})
    for d in kept.get("dates") or []:
        put("dates", {"kind": d.get("kind"), "date": d.get("date"), "time": d.get("time") or "",
                      "what": d.get("what") or "", "quote": _short(d.get("quote"))})
    return out


def counted(vals: dict[str, list[dict]]) -> dict[str, set]:
    """The values as sets in the scorer's terms (rates, subject, dates)."""
    return {f: {key(f, v) for v in vals[f]} for f in FIELDS}


def rules_of(row: dict) -> dict[str, set]:
    """What the rules read from one document, in the scorer's terms (scripts/reading_pilot.py rules_values): the
    rates it states, the countries it names, its dates with their kind; a deadline the rules counted in days is not
    one the document writes, and is left out."""
    dates = {f"effective {e['at'][:10]}" for e in row.get("effective_times") or []}
    if row.get("in_transit_until"):
        dates.add(f"in_transit_cutoff {row['in_transit_until'][:10]}")
    if row.get("expires_at"):
        dates.add(f"end {row['expires_at'][:10]}")
    dates |= {f"{DEADLINE_KIND.get(d['kind'], 'other')} {d['date']}" for d in row.get("deadlines") or []
              if d.get("basis") == "stated"}
    return {"rates": {float(x) for x in row.get("rates") or []},
            "countries": {c for c in row.get("countries") or [] if c != "US"}, "dates": dates}


def measure_rules(row: dict, rates: list[float]) -> dict[str, set]:
    """A measure's own values in the same terms: its rates (all of them, before the row keeps twelve), its countries,
    and every date it shows, the start, the in-transit cutoff and the stated end included."""
    dates = {f"{MEASURE_KIND.get(e['kind'], 'other')} {e['date']}" for e in row.get("dates") or []}
    for kind, name in (("effective", "effective_at"), ("in_transit_cutoff", "in_transit_until"), ("end", "expires_at")):
        if row.get(name):
            dates.add(f"{kind} {row[name][:10]}")
    return {"rates": set(rates), "countries": set(row.get("countries") or []), "dates": dates}


# ---------------------------------------------------------------- the cache's readings, for official-build

def reading_of(store: Store, doc: Doc) -> dict | None:
    """The cached reading of a document, merged and checked again against its text; None unless every part is in
    the cache with an answer."""
    hits = [store.cache.get(k) for k in doc.keys]
    if any(h is None or h.get("answer") is None for h in hits):
        return None
    checked = rd.check2(rd.merge2([h["answer"] for h in hits]), rd.Haystack(doc.text()))
    return {"values": values(checked["kept"]), "dropped": len(checked["dropped"]),
            "read_at": min(str(h.get("read_at") or "") for h in hits) or None,
            "model_version": min({str(h.get("model_version")) for h in hits})}


def load(docs: list[dict], raw: Path, store: Store) -> dict[str, dict | None] | None:
    """Document id -> its reading (None: not read yet) for every document a reading covers; None when the cache
    holds no reading at all, so that a build without readings is the build it was before."""
    if store.empty():
        return None
    # imported here: documents imports the pull, which a merge-only caller may not want
    from . import documents

    attached = documents.attachments(raw)
    out: dict[str, dict | None] = {}
    for row in in_scope(docs):
        doc = prepare(row, raw, attached.get(row["doc_id"], []))
        if doc is not None:
            out[row["doc_id"]] = reading_of(store, doc)
    return out


# ---------------------------------------------------------------- a measure's block

# A date's words that name one kind of case. "AD" only in capitals: "ad valorem" is not a case.
_AD_WORDS = re.compile(r"\bAD\b|(?i:\b(?:antidumping|anti-dumping|dumping|less[- ]than[- ]fair[- ]value|LTFV)\b)")
_CVD_WORDS = re.compile(r"\bCVD\b|(?i:\b(?:countervailing|subsid\w*)\b)")
_PERIOD_KINDS = frozenset({"effective", "end", "in_transit_cutoff"})   # where an AD and a CVD case differ


@dataclass(frozen=True)
class Case:
    """An antidumping or countervailing case, for the dates of the documents it shares with other cases (module
    docstring). `beside`: document id -> the kinds (AD, CVD) and countries of the other cases holding it."""
    kind: str | None
    country: str | None
    beside: dict[str, tuple[frozenset[str], frozenset[str]]]

    def not_mine(self, doc_id: str, v: dict) -> bool:
        """A date a shared document gives for another case on it, by the model's words for it: the start or end
        of the other kind's provisional measures, or a day that names only other cases' countries (for a case whose
        own country the rules know)."""
        if doc_id not in self.beside:
            return False
        kinds, places = self.beside[doc_id]
        what = v.get("what") or ""
        if v.get("kind") in _PERIOD_KINDS:
            ad, cvd = bool(_AD_WORDS.search(what)), bool(_CVD_WORDS.search(what))
            if ad != cvd and ("AD" if ad else "CVD") != self.kind and ("AD" if ad else "CVD") in kinds:
                return True
        named = set(countries_in(what))     # a case whose country the rules do not know cannot tell: it keeps them
        return self.country is not None and bool(named & places) and self.country not in named

def block(docs: list[dict], drawn: dict[str, set[str]], rules: dict[str, set], read: dict[str, dict | None],
          one_country: bool = False, every_partner: bool = False, case: Case | None = None) -> dict:
    """The model's values on one measure, beside the rules' (see the module docstring).

    `docs`: the measure's documents, oldest first. `drawn`: field -> the ids of the documents the measure's field
    draws on. `rules`: field -> the measure's own values (measure_rules). `read`: what `load` gave. `one_country`: an
    antidumping or countervailing case whose country the rules do not know; it takes the model's only if the model
    names exactly one. `every_partner`: a measure the rules read as reaching every partner; that reach stands, and
    the countries the model names are held. `case`: an antidumping or countervailing case; a date a document it
    shares gives for another case is kept apart (Case.not_mine)."""
    covered = [d for d in docs if d["doc_id"] in read]
    got = [(d, read[d["doc_id"]]) for d in covered if read[d["doc_id"]] is not None]
    out: dict = {"read_by": "model", "model": rd.MODEL, "prompt": VERSION, "fingerprint": FINGERPRINT,
                 "documents": len(covered), "documents_read": len(got)}
    review = []
    for f in FIELDS:
        added: dict = {}
        held, elsewhere, agrees = [], [], set()
        for d, r in got:
            mine, theirs = counted(r["values"])[f], rules_of(d)[f]
            on = d["doc_id"] in drawn[f]
            if on and theirs and mine and mine != theirs:
                review.append({"field": f, "doc_id": d["doc_id"], "rules": sorted(theirs), "model": sorted(mine)})
            for v in r["values"][f]:
                k = key(f, v)
                item = {**v, "doc_id": d["doc_id"], "date_of_document": (d.get("available_at") or "")[:10],
                        "read_by": "model"}
                if k in rules[f] or (on and k in theirs):
                    agrees.add(k)
                elif not on:
                    elsewhere.append(item)
                elif f == "dates" and case is not None and case.not_mine(d["doc_id"], v):
                    elsewhere.append(item)  # another case's date on a notice it shares with this one
                elif f == "countries" and every_partner:
                    held.append(item)       # the partners a document names, or exempts, are not the measure's reach
                elif not theirs or f == "rates":
                    added.setdefault(k, item)      # a rate: added whatever the rules read there (module docstring)
                else:
                    held.append(item)
        if f == "countries" and one_country and len(added) != 1:
            elsewhere += list(added.values())          # several countries for one case: none of them is its
            added = {}
        out[f] = {"added": list(added.values()), "agrees": sorted(agrees, key=str), "held": held,
                  "elsewhere": elsewhere}
    out["review"] = review
    return out


def summary(rows: list[dict], read: dict[str, dict | None]) -> dict:
    """The manifest's account of the readings: documents covered and read, and per field how many measures the
    model adds to, adds to where the rules had nothing, and is marked for review on."""
    with_block = [r for r in rows if r.get("read")]
    out = {"model": rd.MODEL, "prompt": VERSION, "fingerprint": FINGERPRINT, "documents": len(read),
           "documents_read": sum(v is not None for v in read.values()),
           "values_dropped_by_the_check": sum(v["dropped"] for v in read.values() if v),
           "measures": len(rows), "measures_with_a_reading": sum(r["read"]["documents_read"] > 0 for r in with_block)}
    none = {"rates": lambda r: not r.get("rates"), "countries": lambda r: not r.get("countries"),
            "dates": lambda r: not (r.get("dates") or r.get("effective_at") or r.get("expires_at"))}
    for f in FIELDS:
        out[f] = {"measures_added_to": sum(bool(r["read"][f]["added"]) for r in with_block),
                  "measures_that_had_none": sum(bool(r["read"][f]["added"]) and none[f](r) for r in with_block),
                  "values_added": sum(len(r["read"][f]["added"]) for r in with_block),
                  "measures_for_review": sum(any(x["field"] == f for x in r["read"]["review"]) for r in with_block)}
    return out


# ---------------------------------------------------------------- reading what the cache does not hold

class Budget:
    """The caps of a run: USD for the run (`cap`) and for the UTC day, counting the ledger's calls of that day
    (`daily_cap`). A call holds RESERVE times its estimate while it runs, so that the calls under way cannot take a
    run past its cap by more than their estimates' error."""

    def __init__(self, ledger: rd.Ledger, cap: float | None, daily_cap: float | None,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        if cap is None and daily_cap is None:
            raise ValueError("a run needs a cap: --cap USD, --daily-cap USD or both")
        self.cap, self.daily_cap = cap, daily_cap
        day = now().date().isoformat()
        self.today = sum(x.get("usd", 0.0) for x in ledger.lines() if str(x.get("at", "")).startswith(day))
        self.spent = self.held = 0.0
        self._lock = threading.Lock()

    def take(self, usd: float) -> None:
        with self._lock:
            if self.cap is not None and self.spent + self.held + usd > self.cap:
                raise rd.BudgetExceeded(f"the run's cap of USD {self.cap} would be passed "
                                        f"(spent {self.spent:.4f}, under way {self.held:.4f}, next {usd:.4f})")
            if self.daily_cap is not None and self.today + self.spent + self.held + usd > self.daily_cap:
                raise rd.BudgetExceeded(f"the daily cap of USD {self.daily_cap} would be passed "
                                        f"(today {self.today + self.spent:.4f}, next {usd:.4f})")
            self.held += usd

    def settle(self, held: float, usd: float) -> None:
        with self._lock:
            self.held -= held
            self.spent += usd


def failed_keys(ledger: rd.Ledger) -> Counter:
    """Cache key -> how many of its calls failed (no answer)."""
    return Counter(x.get("key") for x in ledger.lines() if x.get("error") and x.get("key"))


def plan(docs: list[dict], raw: Path, store: Store, select: Callable[[dict], bool] | None = None,
         retry_failed: bool = False, ledger: rd.Ledger | None = None) -> tuple[list[tuple[Doc, list[rd.Part]]], dict]:
    """The documents to read, newest first, each with the parts the cache does not hold; and what was left out."""
    from . import documents

    attached = documents.attachments(raw)
    failed = failed_keys(ledger) if ledger is not None and not retry_failed else Counter()
    todo, left = [], Counter()
    for row in sorted(in_scope(docs), key=lambda d: (d.get("available_at") or "", d["doc_id"]), reverse=True):
        if select is not None and not select(row):
            left["not_selected"] += 1
            continue
        if row["source"] == "public_inspection":
            # read once the Federal Register publishes it: its text and header change then, and with them its key
            left["public_inspection"] += 1
            continue
        doc = prepare(row, raw, attached.get(row["doc_id"], []))
        if doc is None:
            left["no_text_yet"] += 1
            continue
        missing = [p for p, k in zip(doc.parts, doc.keys) if not store.has(k)]
        if not missing:
            left["cached"] += 1
        elif any(failed[k] >= FAILED_TRIES for k in doc.keys):
            left["failed_before"] += 1
        else:
            todo.append((doc, missing))
    return todo, dict(left)


def run(out: Path, cap: float | None = None, daily_cap: float | None = None, select=None, workers: int = WORKERS,
        dry_run: bool = False, retry_failed: bool = False, docs: list[dict] | None = None, client_=None,
        sleep=time.sleep, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> dict:
    """Read the documents in scope that the cache has no reading of (all of them, or those `select` keeps), newest
    first, until done or a cap is reached. `dry_run`: count and price them, call nothing."""
    from . import documents

    raw = Path(out) / "raw"
    store = Store(out)
    ledger = rd.Ledger(store.ledger_path)
    docs = documents.load(raw) if docs is None else docs
    todo, left = plan(docs, raw, store, select, retry_failed, ledger)
    parts = [(doc, p) for doc, ps in todo for p in ps]
    report = {"documents": len(todo), "parts": len(parts), "chars": sum(len(p.text) for _, p in parts),
              "estimate_usd": round(sum(estimate(len(p.text), 1, now()) for _, p in parts), 2), "left_out": left,
              "fingerprint": FINGERPRINT, "cap": cap, "daily_cap": daily_cap}
    if dry_run or not parts:
        return {**report, "read": 0, "usd": 0.0}
    budget = Budget(ledger, cap, daily_cap, now)
    # credentials and the client library are checked before any document is tried, so that their absence is not
    # taken for a document that cannot be read
    client_ = client_ or rd.client(rd.LOCATION)
    reader = rd.Reader(store.cache, ledger, version=VERSION, client_=client_, sleep=sleep)
    if reader.model != rd.MODEL or rd.fingerprint(version=VERSION) != FINGERPRINT:
        raise RuntimeError("the reader is not reading-v4 as it was scored: its readings would not be the adopted ones")
    started = now()
    stop = threading.Event()

    def work(p: rd.Part) -> dict:
        if stop.is_set():
            raise rd.BudgetExceeded("a cap was reached")
        hold = estimate(len(p.text), 1, now()) * RESERVE
        budget.take(hold)
        usd = 0.0
        try:
            r = reader.read(p, variant="build")
            usd = r.get("usd") or 0.0
            return r
        finally:
            budget.settle(hold, usd)

    got, failed, refused = Counter(), 0, 0
    with ThreadPoolExecutor(max_workers=max(1, min(WORKERS, workers))) as pool:
        futs = {pool.submit(work, p): (doc, p) for doc, p in parts}
        for fut in as_completed(futs):
            doc, p = futs[fut]
            try:
                r = fut.result()
            except rd.BudgetExceeded as e:
                if not stop.is_set():
                    log.warning("reading: %s; the rest is left for a later run", e)
                stop.set()
                refused += 1
                continue
            except Exception as e:  # noqa: BLE001  one failed call does not stop the others
                log.warning("reading: %s part %s: %s %s", doc.row["doc_id"], p.index, type(e).__name__, str(e)[:300])
                failed += 1
                if rd._retryable(e):          # quota, a timeout, a server error: not the document's fault
                    continue
                ledger.add(doc_id=doc.row["doc_id"], part=p.index, of=p.of, variant="build", model=rd.MODEL,
                           location=rd.LOCATION, key=doc.keys[p.index - 1], usd=0.0,
                           error=f"{type(e).__name__}: {str(e)[:300]}")
                continue
            if r.get("answer") is None:
                failed += 1
            else:
                got[doc.row["doc_id"]] += 1
    whole = sum(1 for doc, ps in todo if got[doc.row["doc_id"]] == len(ps))
    line = {**report, "started_at": started.isoformat(timespec="seconds"),
            "finished_at": now().isoformat(timespec="seconds"), "parts_read": sum(got.values()),
            "documents_read": whole, "parts_failed": failed, "parts_refused": refused,
            "usd": round(budget.spent, 6), "ledger_usd": ledger.total()}
    store.runs_path.parent.mkdir(parents=True, exist_ok=True)
    with store.runs_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")
    return {**line, "read": whole}
