"""Load the forecaster's app export and answer point-in-time questions about one case."""

from __future__ import annotations

import gzip
import json
import os
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = ROOT / "seed" / "measures.json.gz"
EU = frozenset({"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV",
                "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"})
_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("of and or the for with from in on to a an other than certain".split())
# Words that end many product names but name no product on their own ("steel products", "paper products").
_GENERIC = frozenset(
    "product part thereof material item good article type form".split())


def end_of_day(d: date) -> datetime:
    return datetime.combine(d, time.max, tzinfo=timezone.utc)


def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def monday_on_or_before(d: date) -> date:
    return d - timedelta(days=d.weekday())


def stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("es") and len(w) > 4 and w[-3] in "sxz":
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def words(text: str) -> list[str]:
    return [stem(w) for w in _WORD.findall(text.lower().replace("-", " ")) if w not in _STOP]


@dataclass
class Week:
    t: date
    stage: str
    weeks_in_stage: int
    fold: int
    main: list[float]
    second: list[float]
    base8: float

    def p_by(self, d: date, model: str = "main") -> float:
        """P(effective by ``d``), as ``HazardModel.p_effective_by``: whole weeks chained, a part week pro rata."""
        cif = self.main if model == "main" else self.second
        days = (d - self.t).days
        if days <= 0:
            return 0.0
        full, part = divmod(days, 7)
        if full >= len(cif) - 1:
            return cif[-1]
        return cif[full] + part / 7 * (cif[full + 1] - cif[full])

    def p8(self, model: str = "main") -> float:
        return (self.main if model == "main" else self.second)[8]


@dataclass
class Record:
    agency: str
    kind: str
    phase: str | None
    outcome: str | None
    date: date
    known_at: datetime
    title: str
    document_number: str
    url: str
    numbers: list[str]


@dataclass
class News:
    first_seen: datetime
    source: str
    title: str
    url: str | None
    linked_by: str


@dataclass
class Case:
    id: str
    numbers: list[str]
    instrument: str
    product: str
    countries: list[dict]
    hs: list[str]
    petition_date: date | None
    prelim_due: date | None
    effective: dict | None
    terminated: dict | None
    records: list[Record]
    news: list[News]
    weeks: list[Week] = field(repr=False)

    @cached_property
    def week_ts(self) -> list[date]:
        return [w.t for w in self.weeks]

    @cached_property
    def product_words(self) -> set[str]:
        return set(words(self.product))

    @property
    def country_codes(self) -> list[str]:
        return [c["code"] for c in self.countries]

    def country_names(self, codes: list[str] | None = None) -> str:
        names = [c["name"] for c in self.countries if codes is None or c["code"] in codes]
        return join_names(names)

    @property
    def title(self) -> str:
        return f"Duties on {self.product} from {self.country_names()}"

    @property
    def kind_label(self) -> str:
        return {"ad": "Anti-dumping duties", "cvd": "Countervailing duties"}.get(
            self.instrument, "Anti-dumping and countervailing duties")

    @property
    def finding_word(self) -> str:
        """What Commerce looks for: dumping (AD), subsidies (CVD), or both."""
        return {"ad": "dumping", "cvd": "subsidies"}.get(self.instrument, "dumping")

    def records_known(self, as_of: date) -> list[Record]:
        end = end_of_day(as_of)
        return [r for r in self.records if r.known_at <= end]

    def news_known(self, as_of: date) -> list[News]:
        end = end_of_day(as_of)
        return [n for n in self.news if n.first_seen <= end]

    def first_seen(self) -> datetime | None:
        times = [r.known_at for r in self.records] + [n.first_seen for n in self.news]
        return min(times) if times else None

    def outcome_known(self, as_of: date) -> tuple[str, date, datetime] | None:
        """('in_force' | 'ended', date, known_at) if the case had settled by the end of ``as_of``."""
        end = end_of_day(as_of)
        for key, label in (("effective", "in_force"), ("terminated", "ended")):
            o = getattr(self, key)
            if o and parse_ts(o["known_at"]) <= end:
                return label, date.fromisoformat(o["date"]), parse_ts(o["known_at"])
        return None

    def week_at(self, as_of: date) -> Week | None:
        """The forecast issued on the last Monday on or before ``as_of``, if the case was being forecast then."""
        i = bisect_right(self.week_ts, as_of)
        if i == 0:
            return None
        w = self.weeks[i - 1]
        # the panel stops at the outcome: a stale week means the case has since left the panel
        return w if (as_of - w.t).days < 7 else None

    def week_on(self, t: date) -> Week | None:
        i = bisect_right(self.week_ts, t)
        return self.weeks[i - 1] if i and self.weeks[i - 1].t == t else None

    def weeks_until(self, as_of: date) -> list[Week]:
        return self.weeks[: bisect_right(self.week_ts, as_of)]


def join_names(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


@dataclass
class Store:
    cases: dict[str, Case]
    meta: dict
    folds: dict
    path: str
    cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: Path | str | None = None) -> Store:
        p = Path(path or os.environ.get("API_MEASURES_PATH") or DEFAULT_PATH)
        raw = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()
        doc = json.loads(raw)
        if doc.get("kind") != "trade-risk-app-export":
            raise ValueError(f"{p} is not a forecaster app export")
        cases = {}
        for c in doc["cases"]:
            cases[c["id"]] = Case(
                id=c["id"], numbers=c["numbers"], instrument=c["instrument"], product=c["product"],
                countries=c["countries"], hs=c["hs"],
                petition_date=date.fromisoformat(c["petition_date"]) if c.get("petition_date") else None,
                prelim_due=date.fromisoformat(c["prelim_due"]) if c.get("prelim_due") else None,
                effective=c.get("effective"), terminated=c.get("terminated"),
                records=[Record(agency=r["agency"], kind=r["kind"], phase=r.get("phase"), outcome=r.get("outcome"),
                                date=date.fromisoformat(r["date"]), known_at=parse_ts(r["known_at"]),
                                title=r["title"], document_number=r["document_number"], url=r["url"],
                                numbers=r.get("numbers") or []) for r in c["records"]],
                news=[News(first_seen=parse_ts(n["first_seen"]), source=n["source"], title=n["title"],
                           url=n.get("url"), linked_by=n.get("linked_by", "")) for n in c.get("news", [])],
                weeks=[Week(t=date.fromisoformat(w["t"]), stage=w["stage"], weeks_in_stage=w["weeks_in_stage"],
                            fold=w["fold"], main=w["main"], second=w["second"], base8=w["base8"])
                       for w in c["weeks"]],
            )
        meta = {k: v for k, v in doc.items() if k not in ("cases", "folds")}
        return cls(cases=cases, meta=meta, folds=doc["folds"], path=str(p))

    @cached_property
    def data_ends(self) -> date:
        return date.fromisoformat(self.meta["data_ends"])

    @cached_property
    def data_starts(self) -> date:
        return min(w.t for c in self.cases.values() for w in c.weeks)

    def fold(self, week: Week) -> dict:
        return self.folds[str(week.fold)]

    def visible(self, as_of: date) -> list[Case]:
        end = end_of_day(as_of)
        return [c for c in self.cases.values() if (fs := c.first_seen()) is not None and fs <= end]

    @cached_property
    def product_index(self) -> list[tuple[tuple[str, ...], str, list[str]]]:
        """(stemmed head phrase, phrase as written, HS) per case product, longest first, for the profile parser."""
        out: dict[tuple[str, ...], tuple[str, list[str]]] = {}
        for c in self.cases.values():
            ws = [w for w in _WORD.findall(c.product.lower().replace("-", " ")) if w not in _STOP]
            for n in (2, 1):
                if len(ws) >= n:
                    head = tuple(stem(w) for w in ws[-n:])
                    if n == 1 and (len(head[0]) < 5 or head[0] in _GENERIC):
                        continue
                    label = " ".join(ws[-n:])
                    prev = out.get(head)
                    out[head] = (label, sorted(set((prev[1] if prev else []) + c.hs)))
        return sorted(((k, v[0], v[1]) for k, v in out.items()), key=lambda x: -len(x[0]))


def in_origins(code: str, origins: list[str]) -> bool:
    return code in origins or ("EU" in origins and code in EU)
