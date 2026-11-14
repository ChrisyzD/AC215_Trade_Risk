"""Export the AD/CVD track for the web app: every case, every Monday, as the model saw it then.

``forecaster export-app --out <file>`` writes one JSON document (gzipped if the name ends in ``.gz``) that the
api-service serves under ``/v2``. Nothing in it is computed with hindsight:

- **Forecasts are out of fold.** Each Monday ``t`` in year Y is forecast by models fitted only on weekly rows that
  closed before Y-01-01 (the rolling origin of ``experiments.py``). Years 2020-2024; 2025 is sealed and the panel
  stops before it (``tracks.PANEL_END``).
- **Two models.** ``main`` is the AD/CVD champion (stage + per-stage duration bins, C=2). ``second`` is the near
  miss that adds Commerce's deadline windows (LOG.md, 2026-11-12). Neither is refitted after looking at the app.
- **Every Monday keeps the whole curve**: cumulative P(effective) at 0..``HORIZON_WEEKS`` weeks ahead, so the API
  answers any order date the way ``HazardModel.p_effective_by`` does.
- **Official records carry their availability time**, so the API can replay any as-of date.
- **The basis per fold**: the main model's weekly hazard by weeks in each stage (piecewise constant in the duration
  bins), and how many settled training cases that reached each stage ended in force.

The HS headings come from the statistical reporting numbers in the ITC notices' text, which the registry stores.
News is linked by hand for one case only (the design brief's worked example); the news linker is checkpoint C3.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import tracks
from .baselines import Baselines
from .hazard import DURATION_BINS, WEEK, HazardModel

YEARS = (2020, 2021, 2022, 2023, 2024)
HORIZON_WEEKS = 52
MAIN = {"name": "main", "groups": ("stage", "dur_bins"), "c": 2.0,
        "label": "Learns from how long past cases spent at each step."}
SECOND = {"name": "second", "groups": ("stage", "dur_bins", "deadline"), "c": 2.0,
          "label": "Also reads Commerce's statutory deadlines, which the main model does not."}
FR_URL = "https://www.federalregister.gov/d/{}"

# Country names as the ITC titles write them -> ISO 3166-1 alpha-2
COUNTRIES = {
    "argentina": "AR", "armenia": "AM", "australia": "AU", "austria": "AT", "bahrain": "BH", "belarus": "BY",
    "belgium": "BE", "bosnia and herzegovina": "BA", "brazil": "BR", "bulgaria": "BG", "burma": "MM",
    "cambodia": "KH", "canada": "CA", "chile": "CL", "china": "CN", "colombia": "CO", "croatia": "HR",
    "czechia": "CZ", "czech republic": "CZ", "dominican republic": "DO", "ecuador": "EC", "egypt": "EG",
    "france": "FR", "germany": "DE", "greece": "GR", "iceland": "IS", "india": "IN", "indonesia": "ID",
    "israel": "IL", "italy": "IT", "japan": "JP", "kazakhstan": "KZ", "korea": "KR", "south korea": "KR",
    "kosovo": "XK", "malaysia": "MY", "mexico": "MX", "morocco": "MA", "netherlands": "NL", "norway": "NO",
    "oman": "OM", "pakistan": "PK", "philippines": "PH", "poland": "PL", "portugal": "PT", "qatar": "QA",
    "romania": "RO", "russia": "RU", "saudi arabia": "SA", "serbia": "RS", "singapore": "SG", "slovenia": "SI",
    "south africa": "ZA", "spain": "ES", "sri lanka": "LK", "switzerland": "CH", "taiwan": "TW",
    "thailand": "TH", "trinidad and tobago": "TT", "tunisia": "TN", "turkey": "TR", "ukraine": "UA",
    "united arab emirates": "AE", "united kingdom": "GB", "vietnam": "VN",
}
DISPLAY = {"korea": "Korea", "south korea": "South Korea", "united kingdom": "the United Kingdom",
           "netherlands": "the Netherlands", "united arab emirates": "the United Arab Emirates"}

# HS headings for products whose ITC notices give no statistical reporting number (checked against the HTS)
PRODUCT_HS = [
    (r"pressure washer", ["8424"]),
]

# Hand-linked news for the worked example (design brief, Appendix A: source, title, date first seen)
HAND_NEWS = {
    "adcvd-701-TA-684": [
        ("2023-01-02", "jdsupra.com (Husch Blackwell)",
         "Petition Summary: Gas Powered Pressure Washers from China and Vietnam"),
        ("2023-01-06", "strtrade.com", "AD/CV News: Nails, Pressure Washers, Rubber, Solar Cells, Sunset Reviews"),
        ("2023-01-12", "jdsupra.com (Clark Hill)",
         "New Trade Case on Imports of Gas-Powered Pressure Washers from China and Vietnam"),
        ("2023-01-31", "mondaq.com", "The United States To Send Survey Questionnaires To 14 Manufacturers And "
                                     "Exporters Of Powered Pressure Washers From Vietnam"),
        ("2023-02-02", "vietnamplus.vn",
         "US initiates anti-dumping investigation on Vietnam's gas-powered pressure washers"),
        ("2023-05-16", "prnewswire.com", "FNA Group Targets Unfair Competition in Gas-Powered Pressure Washer Market"),
    ],
}

_FROM = re.compile(r"\s+from\s+", re.I)
_SPLIT = re.compile(r",\s*(?:and\s+)?|\s+and\s+")
_HTS = re.compile(r"\b(\d{4})\.\d{2}(?:\.\d{2,4})?\b")
_MONTH_DATE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}"
_DATES = re.compile(r"DATES:\s*(" + _MONTH_DATE + ")")
_PRELIM_BY = re.compile(r"preliminary determinations?\b[^.]{0,200}?\bby (" + _MONTH_DATE + ")", re.I | re.S)


def _segment(title: str) -> str | None:
    """The 'Product From Country, Country' part of an ITC title."""
    for part in title.split(";"):
        if _FROM.search(part):
            return part.strip()
    return None


def _countries(text: str) -> list[dict]:
    t = re.sub(r"\s*\((?:final|preliminary)\).*$", "", text, flags=re.I).strip()
    t = re.sub(r"\b(Bosnia) and (Herzegovina)\b", r"\1_and_\2", t)
    t = re.sub(r"\b(Trinidad) and (Tobago)\b", r"\1_and_\2", t)
    out = []
    for raw in _SPLIT.split(t):
        name = re.sub(r"^the\s+", "", raw.replace("_", " ").strip(), flags=re.I).rstrip(":").strip()
        key = name.lower()
        code = COUNTRIES.get(key)
        if code and all(c["code"] != code for c in out):
            out.append({"code": code, "name": DISPLAY.get(key, name)})
    return out


def _product(segment: str) -> str:
    words = _FROM.split(segment)[0].split()
    if words and words[0].lower() == "certain":
        words = words[1:]
    # lowercase ordinary words, keep acronyms (PET, PVC, 4,4'-...) as written
    return " ".join(w if sum(ch.isupper() for ch in w) > 1 or any(ch.isdigit() for ch in w) else w.lower()
                    for w in words)


def _date(s: str) -> str:
    return datetime.strptime(s, "%B %d, %Y").date().isoformat()


def _iso(ts) -> str | None:
    """UTC timestamp as ISO 8601 with Z; naive timestamps are taken as UTC."""
    if ts is None or pd.isna(ts):
        return None
    t = pd.Timestamp(ts)
    return (t.tz_convert("UTC") if t.tzinfo else t).strftime("%Y-%m-%dT%H:%M:%SZ")


def case_facts(cid: str, numbers: list[str], notices: pd.DataFrame, text_dir: Path) -> dict:
    """Product, countries, HS headings, petition date and the prelim deadline, from the case's ITC notices."""
    mine = notices[notices["numbers"].map(lambda ns: bool(set(ns) & set(numbers)))].sort_values("publication_date")
    segs = [s for s in (_segment(t) for t in mine["title"]) if s]
    seg = segs[0] if segs else cid
    countries: list[dict] = []
    for s in segs:  # every notice's countries: later notices can split the case by country
        for c in _countries(_FROM.split(s)[-1]):
            if all(x["code"] != c["code"] for x in countries):
                countries.append(c)
    hs: Counter = Counter()
    petition = prelim_by = None
    for _, n in mine.iterrows():
        p = text_dir / f"{n['document_number']}.txt"
        if not p.exists():
            continue
        body = re.sub(r"\s+", " ", p.read_text(errors="ignore"))
        hs.update(m.group(1) for m in _HTS.finditer(body))
        if n["kind"] == "institution" and petition is None:
            m = _DATES.search(body)
            petition = _date(m.group(1)) if m else None
            m = _PRELIM_BY.search(body)
            prelim_by = _date(m.group(1)) if m else None
    product = _product(seg)
    codes = [c for c, _ in hs.most_common() if not c.startswith(("19", "20"))][:4]  # 19xx/20xx: years, not HS
    if not codes:
        for rx, extra in PRODUCT_HS:
            if re.search(rx, product, re.I):
                codes = extra
    return {"product": product, "countries": countries, "hs": codes, "petition_date": petition,
            "prelim_due": prelim_by, "title_segment": seg}


def official_records(cid: str, numbers: list[str], notices: pd.DataFrame, stage_events: pd.DataFrame,
                     commerce: pd.DataFrame) -> list[dict]:
    """Every ITC and Commerce notice of the case, dated by when it became known."""
    known = dict(zip(stage_events["document_number"], stage_events["available_at"], strict=False))
    rows = []
    mine = notices[notices["numbers"].map(lambda ns: bool(set(ns) & set(numbers)))]
    for _, n in mine.iterrows():
        at = known.get(n["document_number"], pd.Timestamp(n["publication_date"], tz="UTC"))
        rows.append({"agency": "ITC", "kind": n["kind"], "phase": n["phase"],
                     "outcome": None if pd.isna(n["outcome"]) else n["outcome"],
                     "date": n["publication_date"], "known_at": _iso(at), "title": n["title"],
                     "document_number": n["document_number"], "url": FR_URL.format(n["document_number"]),
                     "numbers": list(n["numbers"])})
    for _, c in commerce[commerce["candidate_id"] == cid].iterrows():
        rows.append({"agency": "Commerce", "kind": c["stage"], "phase": None, "outcome": None,
                     "date": c["date"], "known_at": _iso(c["available_at"]), "title": c["title"],
                     "document_number": c["document_number"], "url": FR_URL.format(c["document_number"]),
                     "numbers": []})
    rows.sort(key=lambda r: (r["known_at"] or "", r["agency"], r["document_number"]))
    return rows


def _cif_matrix(model: HazardModel, rows: pd.DataFrame, weeks: int) -> np.ndarray:
    """Cumulative P(effective) at 0..weeks weeks ahead, one row per panel row (``p_effective_within`` unrolled)."""
    out = np.zeros((len(rows), weeks + 1))
    surv, cif = np.ones(len(rows)), np.zeros(len(rows))
    for k in range(weeks):
        h1, h2 = model.hazards(rows, k)
        cif = cif + surv * h1
        surv = surv * np.clip(1.0 - h1 - h2, 0.0, 1.0)
        out[:, k + 1] = cif
    return out


def stage_pattern(model: HazardModel, train: pd.DataFrame) -> dict:
    """Main model's weekly hazard per duration bin of each stage, merged where the rounded rate repeats."""
    out = {}
    tmpl = train.iloc[[0]]
    for s in model.stages:
        bins = []
        for lo, hi in DURATION_BINS:
            r = tmpl.assign(stage=s, weeks_in_stage=lo, weeks_since_first_doc=lo)
            h1, _ = model.hazards(r)
            bins.append({"from_week": lo, "to_week": None if hi >= 10_000 else hi, "weekly": round(float(h1[0]), 4)})
        merged = [dict(bins[0])]
        for b in bins[1:]:
            if _shown(b["weekly"]) == _shown(merged[-1]["weekly"]):
                merged[-1]["to_week"] = b["to_week"]
                merged[-1]["weekly"] = round((merged[-1]["weekly"] + b["weekly"]) / 2, 4)
            else:
                merged.append(dict(b))
        out[s] = merged
    return out


def _shown(p: float) -> int:
    """The percentage the app would print: whole points, so 0.4% and 0.2% both read 0%."""
    return int(round(p * 100))


def base_rates(train: pd.DataFrame, start: pd.Timestamp) -> dict:
    """Of the training cases that reached each stage and had ended by ``start``, how many ended in force."""
    out = {}
    ended = train.groupby("candidate_id").agg(eff=("effective_date", "first"), ter=("terminated_at", "first"))
    eff = ended["eff"].notna() & (ended["eff"] < start)
    ter = ended["ter"].notna() & (ended["ter"] < start) & ~eff
    for s, g in train.groupby("stage"):
        ids = g["candidate_id"].unique()
        out[s] = {"reached": int(len(ids)), "ended": int((eff | ter).loc[ids].sum()),
                  "in_force": int(eff.loc[ids].sum())}
    return out


def forecasts(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Out-of-fold weekly forecasts (main, second, stage-duration baseline) and each fold's basis."""
    rows, folds = [], {}
    h8 = pd.Timedelta(weeks=8)
    for y in YEARS:
        start, end = pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y + 1}-01-01")
        train = panel[panel["t"] + WEEK <= start]
        test = panel[(panel["t"] >= start) & (panel["t"] < end)]
        if test.empty:
            continue
        main = HazardModel(c=MAIN["c"], groups=MAIN["groups"]).fit(train)
        second = HazardModel(c=SECOND["c"], groups=SECOND["groups"]).fit(train)
        base = Baselines(panel[panel["t"] + h8 <= start]).predict(test)["stage_duration"].to_numpy()
        cm, cs = _cif_matrix(main, test, HORIZON_WEEKS), _cif_matrix(second, test, HORIZON_WEEKS)
        rows.append(test.assign(fold=y, cif_main=list(np.round(cm, 4)), cif_second=list(np.round(cs, 4)),
                                p_base8=np.round(base, 4)))
        folds[str(y)] = {"fit_rows_before": start.date().isoformat(), "train_rows": len(train),
                         "train_cases": int(train["candidate_id"].nunique()),
                         "pattern": stage_pattern(main, train), "base_rates": base_rates(train, start)}
    return pd.concat(rows, ignore_index=True), folds


def build(out: Path) -> dict:
    panel = tracks.load("adcvd")
    assert panel["t"].max() < tracks.PANEL_END, "the panel must stop before the sealed period"
    adir = tracks.registry_dirs()[1]
    text_dir = Path(str(adir.parent / "raw" / "adcvd" / "text"))
    cands = pd.read_parquet(adir / "candidates.parquet")
    notices = pd.read_parquet(adir / "notices.parquet")
    stage_events = pd.read_parquet(adir / "stage_events.parquet")
    commerce = pd.read_parquet(adir / "commerce_events.parquet")
    oof, folds = forecasts(panel)

    cases = []
    for _, c in cands.iterrows():
        cid, numbers = c["candidate_id"], list(c["numbers"])
        p = panel[panel["candidate_id"] == cid]
        f = case_facts(cid, numbers, notices, text_dir)
        ev = stage_events[stage_events["candidate_id"] == cid]
        eff = ev[ev["stage"] == "scheduled_effective"].sort_values("available_at")
        ter = ev[ev["stage"] == "terminated"].sort_values("available_at")
        weeks = oof[oof["candidate_id"] == cid].sort_values("t")
        cases.append({
            "id": cid, "numbers": numbers, "instrument": c["instrument"], "mixed": bool(c["mixed"]),
            **{k: f[k] for k in ("product", "countries", "hs", "petition_date", "prelim_due")},
            "itc_title": f["title_segment"],
            "effective": None if eff.empty else {"date": eff["date"].iloc[0], "known_at": _iso(eff["available_at"].iloc[0]),
                                                 "document_number": eff["document_number"].iloc[0]},
            "terminated": None if ter.empty or not eff.empty else {
                "date": ter["date"].iloc[0], "known_at": _iso(ter["available_at"].iloc[0]),
                "document_number": ter["document_number"].iloc[0]},
            "records": official_records(cid, numbers, notices, stage_events, commerce),
            "news": [{"first_seen": d + "T12:00:00Z", "source": s, "title": t, "url": None,
                      "linked_by": "hand (design brief, Appendix A)"} for d, s, t in HAND_NEWS.get(cid, [])],
            "panel_weeks": int(len(p)),
            "weeks": [{"t": r["t"].date().isoformat(), "stage": r["stage"], "weeks_in_stage": int(r["weeks_in_stage"]),
                       "fold": int(r["fold"]), "main": r["cif_main"].tolist(), "second": r["cif_second"].tolist(),
                       "base8": float(r["p_base8"])} for _, r in weeks.iterrows()],
        })
    manifest = json.loads((adir / "manifest.json").read_text()) if (adir / "manifest.json").exists() else {}
    doc = {
        "kind": "trade-risk-app-export", "version": 1, "track": "adcvd",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "code_version": _git_sha(), "registry_manifest_sha256": _sha(adir / "manifest.json"),
        "registry_created_at": manifest.get("created_at"),
        "horizon_weeks": HORIZON_WEEKS, "years": list(YEARS), "sealed_from": tracks.PANEL_END.date().isoformat(),
        "data_ends": panel["t"].max().date().isoformat(),
        "models": {"main": {k: (list(v) if isinstance(v, tuple) else v) for k, v in MAIN.items()},
                   "second": {k: (list(v) if isinstance(v, tuple) else v) for k, v in SECOND.items()},
                   "baseline": {"name": "stage_duration", "label": "Past rate by step and weeks at that step."}},
        "folds": folds, "cases": cases,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(doc, separators=(",", ":")).encode()
    if out.suffix == ".gz":
        with gzip.GzipFile(out, "wb", mtime=0) as fh:  # mtime 0: the same input gives the same bytes
            fh.write(raw)
    else:
        out.write_bytes(raw)
    return {"out": str(out), "cases": len(cases), "weeks": int(len(oof)), "bytes": out.stat().st_size,
            "with_hs": sum(bool(c["hs"]) for c in cases), "with_petition_date": sum(bool(c["petition_date"]) for c in cases),
            "data_ends": doc["data_ends"]}


def _sha(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def _git_sha() -> str:
    import os
    import subprocess
    for k in ("GIT_SHA", "CODE_VERSION"):
        if os.environ.get(k):
            return os.environ[k]
    try:
        return subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
