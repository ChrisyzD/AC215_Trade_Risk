"""The three questions (step 3 of docs/official-verification/PLAN.md): what is forecast for a storyline about a US
measure, with what probability, and how each forecast is frozen. Settlement is in settle.py.

- **Q1, news to official** (`q1`): the storyline is linked to no official measure (official.link). Does a first linked
  official document appear within 30, 60 or 90 days?
- **Q2, official to collected** (`q2`): it is linked to a measure that is not in force. Are its duties (for an
  export-control rule: the rule) in force by 8 or 12 weeks from now?
- **Q3, landing as announced**: its reports announce something not yet official (their stage is below in force, and
  the measure is not linked, or linked but with no official start, or no decided rate, yet). They state a date ahead
  (`q3_date`): does the measure take effect later than that date? They state a duty rate (`q3_rate`): is the rate
  that is decided lower than announced? Settled 30 days after the announced date (a rate without a date: 90 days
  after the forecast).

One forecast covers one measure (or, for Q1, the storyline's unlinked news) and one window. Each carries its full
event definition: the measure and what it stood at, or a frozen copy of the reports it rests on, so that settlement is
a pure function of the forecast and the official record. Probabilities come from base rates (seed/base_rates.json,
written by scripts/base_rates.py): for Q2 the official record's history, for Q1 and Q3 the backfilled news replayed
through this module and settle.py. The news model of step 6 was to replace them where it beat them on its sealed
test; none did (2026-12-09: Q1's model passed but is never a probability, Q2's failed, Q3 has none), so every
probability is a base rate, and each forecast says what priced it (`priced_by`). Each also carries the baselines it
has to beat. A page shows a question through `shown`: a Q2 says where the measure stands and how many past measures
stood there, and shows no rate where too few did; what is frozen is unchanged. A measure with no storyline gets Q2 on
the measures page (`measure_questions`).

    python -m trade_risk_api.v2.forecast freeze [--out DIR] [--as-of TIME] [--stories FILE]
    python -m trade_risk_api.v2.forecast settle [--out DIR] [--as-of TIME]
    python -m trade_risk_api.v2.forecast land   [--out DIR] [--as-of TIME]
    python -m trade_risk_api.v2.forecast watch  [--out DIR] [--every SECONDS]    # what the forecast-live service runs

`freeze` writes, once per UTC day, `<out>/issued/<YYYYMMDD>.jsonl` (one line per forecast) and
`<out>/issued/<YYYYMMDD>.storylines.jsonl` (the reports each storyline's forecasts rest on). Both are append-only and
never edited. `settle` appends every due forecast, settled, to `<out>/settled.jsonl`; a settled forecast is never
reopened.

**Announced against decided** (step 6 of PLAN_V2.md) is not a forecast; it uses the same folder. `freeze` also writes
`<out>/issued/<YYYYMMDD>.announced.jsonl`: the reports first seen that announce a duty rate or a start day
(official.announces), kept because the feed forgets them within a week. `land` appends to `<out>/landed.jsonl`, once
per measure and three days after its decision, what those reports had announced beside what was decided
(official.landings). The API reads it (v2/landed.py).
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import odds, official

log = logging.getLogger(__name__)

WINDOWS = {"q1": (30, 60, 90), "q2": (56, 84)}          # days
Q3_AFTER = timedelta(days=30)        # a Q3 forecast is settled this long after the announced date
Q3_NO_DATE = timedelta(days=90)      # ... or, for a rate stated without a date, this long after it is issued
Q2_GRACE = timedelta(days=7)         # documents that say duties started by D can be published a few days after D
ACTIVE = timedelta(days=7)           # a storyline is forecast while its newest US report is at most this old
# layer 3's kinds the record holds no document for (official.BASIS_OF carries none of them): no Q1 for them
NOT_IN_RECORD = ("sps_tbt", "subsidy", "localisation_requirement", "export_promotion", "fdi_restriction")
GROUPS = {"s338": "presidential", "s122": "presidential", "ieepa": "presidential", "other": "presidential"}
GROUP_LABELS = {"s232": "Section 232", "s301": "Section 301", "adcvd": "antidumping and countervailing",
                "export_control": "export-control", "s201": "Section 201", "presidential": "other presidential",
                "all": "all"}
INSTRUMENT_LABELS = {"import_barrier": "import measures", "export_barrier": "export limits",
                     "trade_defence": "trade-defence duties", "sanctions": "sanctions",
                     "trade_agreement": "trade deals", "unknown": "measures of an unstated kind", "all": "all kinds"}
ALPHA = 2.0                          # how many cases a parent cell's rate counts for when a cell is shrunk to it
FEW = 10                             # a probability resting on fewer past cases than this is said to be weak
P_MIN, P_MAX = 0.01, 0.99            # no forecast says never or certain
DEFAULT_RATES = config.SERVICE_DIR / "seed" / "base_rates.json"


def ts(s) -> datetime | None:
    return official.ts(s)


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat(timespec="seconds") if t else None


def group(instrument: str) -> str:
    return GROUPS.get(instrument, instrument)


SCALE = ((0.0, "Very unlikely"), (0.1, "Unlikely"), (0.33, "About even"), (0.66, "Likely"), (0.9, "Very likely"))


def word(p: float) -> str:
    """A fixed verbal scale (SCALE: each word from its lower bound), always shown with the number. The track record
    counts forecasts by the same ranges."""
    return next((w for lo, w in reversed(SCALE) if p >= lo), SCALE[0][1])


# --- base rates -----------------------------------------------------------------------------------------------------

@dataclass
class BaseRates:
    """Counts of past cases by cell (scripts/base_rates.py): `cells[key] = {"k": happened, "n": cases}`."""

    version: str
    cells: dict[str, dict]
    meta: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | str | None = None) -> BaseRates | None:
        p = Path(path or DEFAULT_RATES)
        if not p.exists():
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
        return cls(version=d["version"], cells=d["cells"], meta={k: v for k, v in d.items() if k != "cells"})

    def estimate(self, chain: list[str]) -> tuple[float, int, int, str] | None:
        """(probability, k, n, the cell k and n are from) for a chain of cells, the most specific first. Each cell's
        rate is shrunk toward its parent's by ALPHA cases, the last one toward 1/2 by one case each way; the result
        is kept within P_MIN and P_MAX."""
        p = None
        for key in reversed(chain):
            c = self.cells.get(key)
            if not c or not c.get("n"):
                continue
            p = (c["k"] + 1) / (c["n"] + 2) if p is None else (c["k"] + ALPHA * p) / (c["n"] + ALPHA)
        shown = next((key for key in chain if (self.cells.get(key) or {}).get("n")), None)
        if p is None or shown is None:
            return None
        return min(P_MAX, max(P_MIN, p)), self.cells[shown]["k"], self.cells[shown]["n"], shown


class Rates:
    """The base rates served (seed/base_rates.json, or API_BASE_RATES), read once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rates: BaseRates | None = None
        self._read = False

    def get(self) -> BaseRates | None:
        with self._lock:
            if not self._read:
                self._rates = BaseRates.load(config.BASE_RATES_PATH)
                self._read = True
            return self._rates

    def reset(self) -> None:
        with self._lock:
            self._rates, self._read = None, False


RATES = Rates()


def chain(question: str, **k) -> list[str]:
    """The cells a question's probability is read from, the most specific first."""
    if question == "q1":
        return [f"q1|{k['instrument']}|{k['window']}", f"q1|all|{k['window']}"]
    if question == "q2":
        g, st, sc, w = k["group"], k["stage"], k["sched"], k["window"]
        return [f"q2|{g}|{st}|{sc}|{w}", f"q2|all|{st}|{sc}|{w}", f"q2|all|{st}|all|{w}", f"q2|all|all|all|{w}"]
    return [f"{question}|{k['linked']}", f"{question}|all"]


def cell_label(key: str) -> str:
    """A cell in words, for "k of n similar ... came true"."""
    parts = key.split("|")
    q = parts[0]
    if q == "q1":
        return f"news-only storylines about {INSTRUMENT_LABELS.get(parts[1], parts[1])}"
    if q == "q2":
        g, st, sc = parts[1:4]
        what = f"{GROUP_LABELS.get(g, g)} measures" if g != "all" else "measures"
        stage = {"proposal": "proposed", "passed": "decided, not yet in force", "all": "not yet in force"}[st]
        sched = {"due": ", with a start set within the window", "later": ", with a start set after the window",
                 "none": ", with no start set", "all": ""}[sc]
        return f"{what} {stage}{sched} (weekly, from 2025 on)"
    what = "announced dates" if q == "q3_date" else "announced rates"
    linked = {"linked": " of measures already in the official record", "unlinked": " with no official measure yet",
              "all": ""}[parts[1]]
    return f"{what}{linked}"


# --- the questions --------------------------------------------------------------------------------------------------

@dataclass
class Question:
    question: str                     # q1, q2, q3_date, q3_rate
    window_days: int | None
    issued_at: datetime
    due: datetime                     # from when it can be settled
    event: dict                       # the full event definition, frozen
    measure: dict | None              # the linked measure as it stood when issued (View.public), or None
    text: str
    chain: list[str]
    baselines: dict[str, float] = field(default_factory=dict)
    p: float | None = None
    k: int | None = None
    n: int | None = None
    m: int | None = None              # how many distinct measures (Q2) or storylines (Q1, Q3) the n cases come from
    cell: str | None = None
    # what priced it: "base_rate" (seed/base_rates.json), or None when nothing did. Step 6's news model would be
    # "model"; it prices nothing, as its test decided (PLAN.md, step 6)
    priced_by: str | None = None

    def price(self, rates: BaseRates | None) -> Question:
        got = rates.estimate(self.chain) if rates else None
        if got:
            self.p, self.k, self.n, self.cell = got
            self.m = rates.cells[self.cell].get("measures")
            self.priced_by = "base_rate"
            for name in list(self.baselines):
                if self.baselines[name] is None:          # the historical rate is the base rate itself
                    self.baselines[name] = round(self.p, 4)
        return self

    def public(self) -> dict:
        return {"question": self.question, "text": self.text, "window_days": self.window_days,
                "issued_at": iso(self.issued_at), "due": iso(self.due),
                "by": self.event.get("by") or self.event.get("announced"),
                "p": round(self.p, 3) if self.p is not None else None, "word": word(self.p) if self.p is not None else None,
                "k": self.k, "n": self.n, "m": self.m, "few": self.n is not None and self.n < FEW,
                "cell": self.cell, "similar": cell_label(self.cell) if self.cell else None, "priced_by": self.priced_by,
                "measure_id": (self.measure or {}).get("measure_id"), "measure_title": (self.measure or {}).get("title"),
                "baselines": self.baselines, "event": self.event}


def _floor(reports: list[dict]) -> int:
    return 2 if len(reports) >= 4 else 1


def announced_date(us: list[dict], as_of: datetime) -> date | None:
    """The date ahead the reports state for the change (layer 3's effective_date, to the day): the one most reports
    give, at least two when there are four reports or more (one report in many is as likely an error)."""
    c = Counter(str(r["effective_date"])[:10] for r in us if len(str(r.get("effective_date") or "")) >= 10)
    ahead = []
    for d, n in c.items():
        try:
            day = date.fromisoformat(d)
        except ValueError:
            continue
        if day > as_of.date() and n >= _floor(us):
            ahead.append((n, -day.toordinal(), day))
    return max(ahead)[2] if ahead else None


def announced_rate(us: list[dict]) -> float | None:
    """The duty rate the reports state (layer 3's announced_rate): the one most give, with the same floor."""
    c = Counter(float(r["announced_rate"]) for r in us if r.get("announced_rate") is not None)
    ok = [(n, rate) for rate, n in c.items() if n >= _floor(us) and rate > 0]
    return max(ok)[1] if ok else None


def _most(us: list[dict], key: str) -> str | None:
    c = Counter(r.get(key) for r in us if r.get(key) not in (None, "", "unknown", "other"))
    return c.most_common(1)[0][0] if c else None


def snapshot(reports: list[dict]) -> list[dict]:
    """The reports a forecast rests on, as the linker reads them (US policy reports only, the fields it reads)."""
    return [{k: r.get(k) for k in official._READ} for r in reports if official.about_us(r)]


def questions(reports: list[dict], data: dict | None, as_of: datetime, rates: BaseRates | None = None,
              anchor: str | None = None) -> list[Question]:
    """The questions that apply to a storyline (its reports) at as_of, priced by the base rates when given. Empty for a
    storyline that is not about a US measure, or when no official record is served."""
    us = [r for r in reports if official.about_us(r) and ts(r["crawl_time"]) <= as_of]
    if not us or not data:
        return []
    every = official.link(us, data, as_of)
    links = [k for k in every if not k.view.ended]          # a measure that has ended is forecast no more
    instrument = _most(us, "instrument") or "unknown"
    ref = {"anchor": anchor or min(reports, key=lambda r: str(r["crawl_time"]))["id"], "instrument": instrument}
    out: list[Question] = []
    if not every and instrument not in NOT_IN_RECORD:
        for w in WINDOWS["q1"]:
            due = as_of + timedelta(days=w)
            out.append(Question("q1", w, as_of, due, {**ref, "kind": "q1", "by": iso(due), "storyline": True}, None,
                                f"An official document within {w} days", chain("q1", instrument=instrument, window=w),
                                {"instrument_rate": None}))
    for k in links:
        out += q2(k.view, as_of, ref, liberalising=_most(us, "direction") == "liberalising")
    # Q3 only for an announcement: what the reports say is ahead of the record, of a kind the record holds
    ahead = (odds.confirmed(us) or 0) < odds.LADDER["in_force"] and instrument not in NOT_IN_RECORD
    day = announced_date(us, as_of) if ahead else None
    rate = announced_rate(us) if ahead and _most(us, "direction") != "liberalising" else None
    targets = [k.view for k in links] if every else [None]
    for v in targets:
        linked = "linked" if v is not None else "unlinked"
        base = {**ref, "measure_id": v.id if v else None, "storyline": v is None}
        open_date = v is None or v.stage == "proposal" or (v.stage == "passed" and v.effective_at() is None)
        open_rate = (v is None and instrument != "trade_defence") or (
            v is not None and v.instrument != "adcvd" and v.stage == "proposal" and not v.rates)   # no AD/CVD margins
        if day and open_date:
            announced = datetime(day.year, day.month, day.day, tzinfo=UTC)
            out.append(Question("q3_date", None, as_of, announced + Q3_AFTER,
                                {**base, "kind": "q3_date", "announced": day.isoformat()}, v.public() if v else None,
                                f"Takes effect later than the announced {day:%-d %b %Y}",
                                chain("q3_date", linked=linked), {"as_announced": 0.0}))
        if rate and open_rate:
            due = (datetime(day.year, day.month, day.day, tzinfo=UTC) + Q3_AFTER) if day else as_of + Q3_NO_DATE
            out.append(Question("q3_rate", None, as_of, due,
                                {**base, "kind": "q3_rate", "announced_rate": rate,
                                 "announced": day.isoformat() if day else None},
                                v.public() if v else None, f"A rate lower than the announced {rate:g}%",
                                chain("q3_rate", linked=linked), {"as_announced": 0.0}))
    return _priced(out, rates)


def q2(v: official.View, as_of: datetime, ref: dict | None = None, liberalising: bool | None = None) -> list[Question]:
    """Q2 for one measure as it stood at as_of, one question per window: is it in force by then? None for a measure in
    force, or one CBP already runs with no start the record reads (settlement could only say void). `ref`: the
    storyline the forecast is issued on, if any; `liberalising`: what its reports say (unknown without news)."""
    if v.stage == "in_force":
        return []
    start = v.effective_at()
    if start is None and any(d.get("source") == "csms" for d in v.docs):
        return []
    what = ("The rule in effect" if v.instrument == "export_control" else
            "Duties collected" if liberalising is False else "In force")
    out = []
    for w in WINDOWS["q2"]:
        by = as_of + timedelta(days=w)
        sched = "none" if start is None else "due" if start <= by else "later"
        out.append(Question(
            "q2", w, as_of, by + Q2_GRACE,
            {**(ref or {}), "kind": "q2", "measure_id": v.id, "instrument_official": v.instrument, "stage": v.stage,
             "start_at_issue": iso(start), "by": iso(by)},
            v.public(), f"{what} by {by:%-d %b %Y}",
            chain("q2", group=group(v.instrument), stage=v.stage, sched=sched, window=w),
            {"official_date": 1.0 if sched == "due" else 0.0, "instrument_stage_rate": None}))
    return out


def _priced(out: list[Question], rates: BaseRates | None) -> list[Question]:
    out = [q.price(rates) for q in out]
    # a longer window holds the shorter one: its probability is never lower (the cells of the longer windows are
    # counted on fewer, older cases, so they can come out lower)
    best: dict[tuple, float] = {}
    for q in sorted(out, key=lambda q: q.window_days or 0):
        if q.window_days is None or q.p is None:
            continue
        key = (q.question, q.event.get("measure_id"))
        if q.p < best.get(key, 0.0):
            q.p = best[key]
        best[key] = q.p
    return out


# --- the questions as a page shows them -----------------------------------------------------------------------------

Q2_ENOUGH = 10       # a Q2 is shown with a rate only when its own cell rests on at least this many past measures
Q2_KIND = {"adcvd": "Antidumping or countervailing case", "s232": "Section 232 measure", "s301": "Section 301 measure",
           "s201": "Section 201 safeguard", "export_control": "Export-control rule",
           "presidential": "Other presidential action", "all": "Measure"}


def q2_step(key: str) -> str:
    """A Q2 cell as the step a measure stands at, in words: the step the past measures in its count stood at. An
    antidumping or countervailing case is decided by Commerce's final determination."""
    g, st, sc, w = key.split("|")[1:5]
    weeks = int(w) // 7
    if g == "adcvd":
        step = {"proposal": "Antidumping or countervailing case before Commerce's final determination",
                "passed": "Commerce's final determination is made", "all": Q2_KIND[g]}[st]
    else:
        step = Q2_KIND.get(g, g) + {"proposal": " proposed", "passed": " decided, not yet in force",
                                    "all": " not yet in force"}[st]
    sched = {"due": f"its start set within the {weeks} weeks", "later": f"its start set after the {weeks} weeks",
             "none": "no start set", "all": ""}[sc]
    return f"{step}, {sched}" if sched else step


def _have_stood(m: int) -> str:
    return "No measure has" if m == 0 else "1 measure has" if m == 1 else f"{m:,} measures have"


def shown(q: Question, rates: BaseRates | None) -> dict:
    """A question as a page shows it, on a card or on the measures page (step 7 of docs/official-verification/
    PLAN_V2.md). Display only: what is issued, frozen and settled is the Question itself, priced as before, whatever
    is shown here. A Q2 also says where the measure stands and what its count is, as a fact about past measures:

    - `step`: where the measure stands, in the words of the cell its count is read from;
    - `said`: "m measures have stood at this step since 2025; in k of their n weeks there, the measure was in force
      within w weeks." The base rate is counted week by week: n counts each of those measures once for every week it
      stood at the step, and k the weeks from which it was in force within the window;
    - `enough`: whether that cell rests on at least Q2_ENOUGH past measures. Where it does not, no rate is shown (`p`,
      `word` and `priced_by` are None, `k`, `n`, `m` are the cell's own, however few) and `said` says so.

    Other questions as Question.public gives them."""
    pub = q.public()
    if q.question != "q2":
        return pub
    own = q.chain[0]
    c = (rates.cells.get(own) if rates else None) or {}
    m = c.get("measures", 0)
    enough = m >= Q2_ENOUGH
    if rates is None:
        said = None
    elif enough:          # the cell has cases, so the price's k and n are its own (BaseRates.estimate)
        said = (f"{_have_stood(m)} stood at this step since 2025; in {pub['k']:,} of their {pub['n']:,} weeks there, "
                f"the measure was in force within {q.window_days // 7} weeks.")
    else:
        said = (f"{_have_stood(m)} stood at this step since 2025: too few to give a rate (at least {Q2_ENOUGH} are "
                "needed).")
        pub.update(p=None, word=None, priced_by=None, k=c.get("k", 0), n=c.get("n", 0), m=m, few=True, cell=own,
                   similar=cell_label(own), baselines={**pub["baselines"], "instrument_stage_rate": None})
    return {**pub, "step": q2_step(own), "said": said, "enough": enough}


def measure_questions(v: official.View, as_of: datetime, rates: BaseRates | None) -> list[dict]:
    """Q2 for a measure in process, with no storyline (step 7 of docs/official-verification/PLAN_V2.md): priced as a
    card's Q2 is and shown as a card's is (shown). Empty for a measure in force, or one CBP already runs with no start
    the record reads."""
    return [shown(q, rates) for q in _priced(q2(v, as_of), rates)]


HISTORY_WINDOW = 90                  # days: the window the card's sentence of history is counted on


def history(qs: list[Question], rates: BaseRates | None) -> dict | None:
    """For a storyline that is only reported (it has Q1: no official measure is linked): how many past storylines with
    no official document got a first one within 90 days. Counts from the base rates, said as counts and never as a
    probability (step 1 of docs/official-verification/PLAN_V2.md). Always the count over every kind of measure, never
    a kind's own: one sentence, the same on every such card, resting on the most cases."""
    if rates is None or not any(q.question == "q1" for q in qs):
        return None
    key = chain("q1", instrument="all", window=HISTORY_WINDOW)[-1]
    c = rates.cells.get(key) or {}
    if not c.get("n"):
        return None
    return {"k": c["k"], "n": c["n"], "window_days": HISTORY_WINDOW, "cell": key,
            "similar": "past groups of reports about US measures of any kind that had no official document"}


# --- freezing ---------------------------------------------------------------------------------------------------------

def _jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def model_name(rates: BaseRates | None) -> str:
    return f"base_rates:{rates.version}" if rates else "none"


def freeze(rows: list[dict], data: dict, rates: BaseRates | None, as_of: datetime, out: Path) -> dict:
    """Issue today's forecasts for every active storyline about a US measure, once a day. Refuses a day already
    written: what is issued is never rewritten.

    The storylines are the ones the replay groups (replay.grouped: the archived rule grouping), not the event
    grouping the news page serves: the base rates of Q1 and Q3 count one case a rule storyline (scripts/base_rates.py
    through v2/replay.py), and a forecast must be issued on the unit its rate was counted on. The event grouping has
    no past weeks to count rates on. This is the forecast job (`forecast freeze`, `watch`), never a request."""
    from trade_risk_api.v2 import replay

    day = f"{as_of:%Y%m%d}"
    folder = out / "issued"
    target, snaps = folder / f"{day}.jsonl", folder / f"{day}.storylines.jsonl"
    if target.exists():
        return {"day": day, "written": False, "reason": "already issued"}
    rows = [r for r in rows if ts(r["crawl_time"]) <= as_of]
    lines = replay.grouped(rows)
    forecasts, kept = [], []
    for li, evs in enumerate(lines.lines):
        reps = sorted((m for i in evs for m in lines.events[i].members), key=lambda m: str(m["crawl_time"]))
        us = [r for r in reps if official.about_us(r)]
        if not us or as_of - max(ts(r["crawl_time"]) for r in us) > ACTIVE:
            continue
        anchor = reps[0]["id"]
        qs = questions(reps, data, as_of, rates, anchor=anchor)
        if not qs:
            continue
        sid = lines.summary(li)["id"]
        if any(q.event.get("storyline") for q in qs):
            kept.append({"day": day, "anchor": anchor, "storyline_id": sid, "reports": snapshot(reps)})
        for q in qs:
            fid = ":".join([day, anchor, q.question, str(q.window_days or "-"), q.event.get("measure_id") or "-"])
            forecasts.append({"forecast_id": fid, "issued_at": iso(as_of), "question": q.question,
                              "window_days": q.window_days, "due": iso(q.due), "p": q.p, "word": word(q.p) if q.p is not None else None,
                              "model": model_name(rates), "priced_by": q.priced_by,
                              "cell": q.cell, "k": q.k, "n": q.n, "baselines": q.baselines,
                              "anchor": anchor, "storyline_id": sid,
                              "snapshot": f"{day}/{anchor}" if q.event.get("storyline") else None,
                              "event": q.event, "measure": q.measure, "text": q.text,
                              "record_built_at": data.get("built_at")})
    folder.mkdir(parents=True, exist_ok=True)
    # the reports that announce a rate or a start day, each kept on the first day it is seen: the feed forgets them
    # within the week, and a decision can come months later (land)
    old = {r["id"] for p in sorted(folder.glob("[0-9]*.announced.jsonl"))[-config.LIVE_DAYS - 1:] for r in _jsonl(p)}
    said = [{k: r.get(k) for k in (*official._READ, "source", "url")} for r in rows
            if official.announces(r) and r["id"] not in old]
    for path, items in ((snaps, kept), (folder / f"{day}.announced.jsonl", said), (target, forecasts)):
        # the forecasts last: a day is written when they are
        tmp = path.with_name(path.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            for x in items:
                fh.write(json.dumps(x, ensure_ascii=False, default=str) + "\n")
        tmp.replace(path)
    by = Counter(f["question"] for f in forecasts)
    return {"day": day, "written": True, "forecasts": len(forecasts), "by_question": dict(by),
            "storylines": len({f["anchor"] for f in forecasts}), "snapshots": len(kept), "announcing": len(said)}


def issued(out: Path) -> list[dict]:
    return [f for p in sorted((out / "issued").glob("[0-9]*[0-9].jsonl")) for f in _jsonl(p)]


def snapshots(out: Path, day: str) -> dict[str, list[dict]]:
    return {s["anchor"]: s["reports"] for s in _jsonl(out / "issued" / f"{day}.storylines.jsonl")}


def settle_all(data: dict, as_of: datetime, out: Path) -> dict:
    """Settle every forecast that is due and not yet settled; append them to settled.jsonl."""
    from trade_risk_api.v2 import settle

    target = out / "settled.jsonl"
    done = {s["forecast_id"] for s in _jsonl(target)}
    cache: dict[str, dict[str, list[dict]]] = {}
    new = []
    for f in issued(out):
        if f["forecast_id"] in done or ts(f["due"]) > as_of:
            continue
        reports = None
        if f.get("snapshot"):
            day, anchor = f["snapshot"].split("/", 1)
            reports = cache.setdefault(day, snapshots(out, day)).get(anchor)
        got = settle.settle(f, data, as_of, reports)
        if got["outcome"] == "not_due":
            continue
        new.append({"forecast_id": f["forecast_id"], "question": f["question"], "issued_at": f["issued_at"],
                    "due": f["due"], "p": f["p"], "baselines": f.get("baselines"), **got})
    if new:
        out.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            for x in new:
                fh.write(json.dumps(x, ensure_ascii=False, default=str) + "\n")
    return {"settled": len(new), "by_outcome": dict(Counter(x["outcome"] for x in new)), "already": len(done)}


# --- announced against decided (step 6 of docs/official-verification/PLAN_V2.md) --------------------------------------

LAND_AFTER = timedelta(days=3)       # a decision is compared this long after it: its notice is in the record by then
LAND_WITHIN = timedelta(days=30)     # ... and a run looks no further back than this


def land(data: dict, as_of: datetime, out: Path) -> dict:
    """Append to landed.jsonl how each measure decided LAND_AFTER to LAND_WITHIN ago landed against what the news had
    announced (official.landings over the reports freeze kept), once per measure: a line is never rewritten, and a
    measure with nothing announced gets a line too, so it is not looked at again."""
    target = out / "landed.jsonl"
    done = {x["measure_id"] for x in _jsonl(target)}
    due = [v.id for v in official._index(data, as_of).views
           if v.id not in done and (at := official.decided_at(v)) and as_of - LAND_WITHIN <= at <= as_of - LAND_AFTER]
    if not due:
        return {"landed": 0, "already": len(done)}
    reports: dict[str, dict] = {}
    for p in sorted((out / "issued").glob("[0-9]*.announced.jsonl")):
        for r in _jsonl(p):
            reports.setdefault(r["id"], r)
    new = [x for x in official.landings(list(reports.values()), data, as_of, since=as_of - LAND_WITHIN)
           if x["measure_id"] in due]
    if new:
        out.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            for x in new:
                fh.write(json.dumps(x, ensure_ascii=False, default=str) + "\n")
    return {"landed": len(new), "with_an_announcement": sum(bool(x["announced"]) for x in new), "already": len(done),
            "reports_kept": len(reports)}


# --- command line ---------------------------------------------------------------------------------------------------

def _rows(stories_file: str | None) -> list[dict]:
    if stories_file:
        if not Path(stories_file).exists():
            raise SystemExit(f"no such file: {stories_file}")
        return [r for r in _jsonl(Path(stories_file)) if "meta" not in r]
    from trade_risk_api.v2 import live, stories

    st = live.load(stories.Stories.load())
    if st is None:
        raise SystemExit("no live feed (API_LIVE_DIR): forecasts are issued on the live news only; "
                         "pass --stories FILE to replay a file")
    return st.rows


def _out(given: str | None) -> Path:
    p = given or config.FORECAST_DIR
    if not p:
        raise SystemExit("no forecast folder: pass --out or set API_FORECAST_DIR")
    return Path(p)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(prog="python -m trade_risk_api.v2.forecast", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("freeze", "settle", "land", "watch"))
    ap.add_argument("--out", help="the forecast folder (default API_FORECAST_DIR)")
    ap.add_argument("--as-of", help="issue or settle as of this time (ISO), not now: for replays and checks")
    ap.add_argument("--stories", help="a JSONL of story rows to issue on, instead of the live feed")
    ap.add_argument("--rates", help="a base-rates file (default API_BASE_RATES, else seed/base_rates.json)")
    ap.add_argument("--every", type=float, default=3600.0, help="watch: seconds between runs")
    a = ap.parse_args(argv)
    out = _out(a.out)
    rates = BaseRates.load(a.rates) if a.rates else RATES.get()

    def once() -> None:
        data = official.RECORD.get()
        if not data:
            log.warning("no official record (API_OFFICIAL_DIR): nothing issued or settled")
            return
        now = ts(a.as_of) if a.as_of else datetime.now(UTC)
        rows = _rows(a.stories) if a.cmd in ("freeze", "watch") else []
        if a.cmd == "watch" and config.LINKS_JOB:
            # the linking job (v2/links.py) first: the freeze and the settlement below read the answers it stores.
            # A failure leaves the store as it was, and the rules link what has no stored answer
            try:
                from trade_risk_api.v2 import links

                log.info("links %s", json.dumps(links.live(rows, data, now)))
            except Exception:                # noqa: BLE001
                log.exception("linking failed")
        if a.cmd in ("freeze", "watch"):
            log.info("freeze %s", json.dumps(freeze(rows, data, rates, now, out)))
        if a.cmd in ("settle", "watch"):
            log.info("settle %s", json.dumps(settle_all(data, now, out)))
        if a.cmd in ("land", "watch"):
            log.info("land %s", json.dumps(land(data, now, out)))

    if a.cmd != "watch":
        once()
        return
    while True:
        try:
            once()
        except SystemExit as e:              # no live feed yet: say so and try again later
            log.warning("%s", e)
        except Exception:                    # noqa: BLE001 - keep watching; the next run may succeed
            log.exception("forecast run failed")
        time.sleep(a.every)


if __name__ == "__main__":
    main(sys.argv[1:])
