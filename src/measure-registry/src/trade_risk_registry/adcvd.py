"""Build AD/CVD candidates and stage events from the ITC notices in raw/adcvd/ (offline).

Unit: a **case**, the set of ITC investigation numbers (701-TA-* countervailing, 731-TA-* antidumping) that appear
together in any investigation-phase notice, joined transitively (one petition usually opens several numbers, one
per country and duty type). Five-year reviews are out of scope.

Stages, each dated by the notice's publication date, which is also when it became known:

| stage | from |
|---|---|
| ``itc_instituted`` | "Institution of ... Investigations and Scheduling of Preliminary Phase" |
| ``itc_prelim_aff`` | a preliminary determination with at least one affirmative finding |
| ``itc_final_phase`` | "Scheduling of the Final Phase" |
| ``scheduled_effective`` | the first final determination with at least one affirmative finding: an order follows |
| ``terminated`` | every number in the case closed by a negative determination or a termination, none affirmative |

Outcome of a case: **effective** at its first affirmative final determination, **terminated** when its last open
number closes without one. Mixed determinations (affirmative for some countries, negative for others) count as
affirmative for the case and are flagged ``mixed``. The publication-date quarantine applies to every notice.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from . import config, quarantine

HEADER = re.compile(r"\[Investigation Nos?\.\s*([^\]]+?)\s*\((Preliminary|Final)\)\]", re.I)
PREFIX = re.compile(r"(701|731)-TA-")
# A negative finding runs from "not materially injured" / "no reasonable indication" to "by reason of" (or the end of
# the sentence); the whole clause is removed before looking for affirmative wording, because negative clauses repeat
# it ("no reasonable indication that an industry ... is materially injured or threatened with material injury")
NEG = re.compile(r"(?:not\s+materially\s+(?:injured|retarded)|no\s+reasonable\s+indication).*?(?:by\s+reason\s+of|\.\s)",
                 re.I | re.S)
AFF = re.compile(r"materially\s+injured|materially\s+retarded|threatened\s+with\s+material\s+injury|reasonable\s+indication", re.I)
TAG = re.compile(r"<[^>]+>")


def expand_numbers(spec: str) -> list[str]:
    """'701-TA-593-596 and 731-TA-1401-1403, 1405' -> ['701-TA-593', ..., '731-TA-1405']."""
    out: list[str] = []
    parts = PREFIX.split(spec)  # ['', '701', '593-596 and ', '731', '1401-1403, 1405']
    for kind, body in zip(parts[1::2], parts[2::2], strict=True):
        for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", body):
            lo = int(a)
            if b:
                hi = int(a[: len(a) - len(b)] + b) if len(b) < len(a) else int(b)  # '1397-98' -> 1398
                if 0 <= hi - lo <= 30:
                    out += [f"{kind}-TA-{n}" for n in range(lo, hi + 1)]
                    continue
            out.append(f"{kind}-TA-{lo}")
    return list(dict.fromkeys(out))


def notice_kind(title: str, text: str) -> str:
    t = title.lower()
    if "institution" in t:
        return "institution"
    if "scheduling of the final phase" in t:
        return "final_phase"
    if re.search(r"\btermination\b", t):  # whole word: "determinations" contains "termination"
        return "termination"
    if "determination" in t or re.search(r"^\s*Determinations?\s*$", text, re.M):
        return "determination"
    return "procedural"


def determination_outcome(text: str) -> str:
    """'affirmative', 'negative', 'mixed' or 'unknown', from the determinations paragraph only."""
    body = text.split("Background", 1)[0]
    neg = bool(NEG.search(body))
    aff = bool(AFF.search(NEG.sub(" ", body)))
    if aff and neg:
        return "mixed"
    return "affirmative" if aff else "negative" if neg else "unknown"


def parse_notices(raw: Path) -> pd.DataFrame:
    meta = {}
    for f in sorted((raw / "itc").glob("*.json")):
        for r in json.loads(f.read_text())["response"].get("results", []):
            meta[r["document_number"]] = r
    rows = []
    for f in sorted((raw / "text").glob("*.txt")):
        doc = meta.get(f.stem)
        if doc is None:
            continue
        quarantine.check_date(doc["publication_date"], f"document {f.stem}")
        text = TAG.sub("", f.read_text(errors="replace"))
        m = HEADER.search(text)
        if not m:
            continue
        kind = notice_kind(doc["title"], text)
        rows.append({"document_number": f.stem, "publication_date": doc["publication_date"], "title": doc["title"],
                     "phase": m.group(2).lower(), "numbers": expand_numbers(m.group(1)), "kind": kind,
                     "outcome": determination_outcome(text) if kind == "determination" else None,
                     "evidence": m.group(0)})
    return pd.DataFrame(rows)


def cases(notices: pd.DataFrame) -> dict[str, str]:
    """Union-find over numbers that share a notice: number -> case id (its smallest number)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for nums in notices["numbers"]:
        for n in nums[1:]:
            a, b = find(nums[0]), find(n)
            if a != b:
                parent[max(a, b)] = min(a, b)
        if len(nums):
            find(nums[0])
    return {n: find(n) for n in list(parent)}


def stage_events(notices: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    case_of = cases(notices)
    ev, closed, numbers_of = [], defaultdict(dict), defaultdict(set)
    for n, c in case_of.items():
        numbers_of[c].add(n)
    for r in notices.sort_values(["publication_date", "document_number"]).itertuples():
        if not r.numbers:
            continue
        cid = "adcvd-" + case_of[r.numbers[0]]
        base = {"candidate_id": cid, "document_number": r.document_number, "date": r.publication_date,
                "available_at": pd.Timestamp(r.publication_date, tz="UTC"), "evidence": r.evidence}
        if r.kind == "institution":
            ev.append({**base, "stage": "itc_instituted", "rule": "itc institution notice"})
        elif r.kind == "final_phase":
            ev.append({**base, "stage": "itc_final_phase", "rule": "itc final phase scheduled"})
        elif r.kind == "termination":
            for n in r.numbers:
                closed[cid].setdefault(n, r.publication_date)
        elif r.kind == "determination":
            if r.outcome in ("affirmative", "mixed"):
                stage = "itc_prelim_aff" if r.phase == "preliminary" else "scheduled_effective"
                ev.append({**base, "stage": stage, "rule": f"itc {r.phase} determination, {r.outcome}"})
            elif r.outcome == "negative":
                for n in r.numbers:
                    closed[cid].setdefault(n, r.publication_date)
    for cid, done in closed.items():
        nums = numbers_of[cid.removeprefix("adcvd-")]
        if nums <= set(done):
            last = max(done.values())
            ev.append({"candidate_id": cid, "document_number": None, "date": last,
                       "available_at": pd.Timestamp(last, tz="UTC"), "stage": "terminated",
                       "rule": "every number closed by a negative determination or termination", "evidence": ""})
    events = pd.DataFrame(ev)
    first_eff = events[events["stage"] == "scheduled_effective"].groupby("candidate_id")["date"].min()
    term = events[events["stage"] == "terminated"].set_index("candidate_id")["date"]
    # a case with an affirmative final is effective; a later "every number closed" (e.g. a revocation) is not an end
    drop = term.index.intersection(first_eff.index)
    events = events[~((events["stage"] == "terminated") & events["candidate_id"].isin(drop))]
    mixed = set(notices.loc[notices["outcome"] == "mixed", "numbers"].explode().map(lambda n: "adcvd-" + case_of[n]))
    cand = (events.groupby("candidate_id")
            .agg(first_seen=("date", "min"), n_documents=("document_number", "nunique"))
            .reset_index())
    cand["numbers"] = cand["candidate_id"].map(lambda c: sorted(numbers_of[c.removeprefix("adcvd-")]))
    cand["instrument"] = cand["numbers"].map(
        lambda ns: "+".join(sorted({"cvd" if n.startswith("701") else "ad" for n in ns})))
    cand["kind"] = "action"
    cand["status"] = cand["candidate_id"].map(
        lambda c: "effective" if c in first_eff.index else "terminated" if c in term.index else "open")
    cand["mixed"] = cand["candidate_id"].isin(mixed)
    return cand, events


def build_adcvd(data_dir: Path, out: Path | None = None) -> dict:
    raw = data_dir / "raw/adcvd"
    out = out or data_dir / "registry_adcvd"
    notices = parse_notices(raw)
    cand, events = stage_events(notices)
    out.mkdir(parents=True, exist_ok=True)
    notices.to_parquet(out / "notices.parquet", index=False)
    cand.to_parquet(out / "candidates.parquet", index=False)
    events.to_parquet(out / "stage_events.parquet", index=False)
    commerce = link_commerce(raw, notices, cand)
    commerce.to_parquet(out / "commerce_events.parquet", index=False)
    counts = {"commerce_linked": len(commerce),
              "commerce_by_stage": commerce["stage"].value_counts().to_dict() if len(commerce) else {},
              "notices": len(notices), "by_kind": notices["kind"].value_counts().to_dict(),
              "outcomes": notices["outcome"].value_counts(dropna=True).to_dict(), "cases": len(cand),
              "status": cand["status"].value_counts().to_dict(), "mixed_cases": int(cand["mixed"].sum())}
    manifest = {"built_at": datetime.now(UTC).isoformat(timespec="seconds"), "code_version": config.code_version(),
                "quarantine_start": config.QUARANTINE_START.isoformat(), "counts": counts,
                "outputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in sorted(out.glob("*.parquet"))}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    return manifest


# --- Commerce (ITA) notices, linked to ITC cases: features only, never outcomes ----------------------------------

COUNTRY_NOISE = re.compile(r"\b(the|people'?s|republic|of|socialist|kingdom|federation|federal|democratic|islamic|"
                           r"sultanate|united mexican states|state|grand duchy)\b", re.I)
COUNTRY_ALIAS = {"russian": "russia", "türkiye": "turkey", "turkiye": "turkey", "korea": "korea",
                 "mexican": "mexico", "viet": "vietnam", "nam": "vietnam"}
PRODUCT_STOP = {"certain", "and", "or", "of", "the", "from", "with", "for", "in", "thereof", "parts", "products"}


def split_title(title: str) -> tuple[set[str], set[str]]:
    """'Certain Steel Racks From the People's Republic of China: ...' -> ({'steel', 'racks'}, {'china'})."""
    head = re.split(r"[:;]", title, maxsplit=1)[0]
    parts = re.split(r"\s+from\s+", head, maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return set(), set()
    prod = {w for w in re.findall(r"[a-z0-9]+", parts[0].lower()) if w not in PRODUCT_STOP and len(w) > 1}
    countries = set()
    for c in re.split(r",|\band\b", parts[1]):
        words = COUNTRY_NOISE.sub(" ", c).lower().split()
        if words:
            w = " ".join(words)
            countries.add(COUNTRY_ALIAS.get(words[-1], COUNTRY_ALIAS.get(w, w)))
    return prod, countries


def commerce_stage(title: str) -> str | None:
    """Stage of a Commerce investigation notice from its title, or None (reviews, orders, other)."""
    t = title.lower()
    if re.search(r"administrative review|sunset|changed circumstances|new shipper|scope|circumvention|court decision|"
                 r"five-year|continuation|revocation|duty order|suspension agreement|correction", t):
        return None
    action = t.split(":", 1)[1] if ":" in t else t
    action = action.strip()
    if action.startswith("initiation"):
        return "doc_initiated"
    if action.startswith("postponement of preliminary") or action.startswith("postponement of the preliminary"):
        return "doc_prelim_postponed"
    if action.startswith("postponement of final") or action.startswith("postponement of the final"):
        return "doc_final_postponed"
    if re.match(r"(amended )?preliminary negative", action):
        return "doc_prelim_neg"
    if re.match(r"(amended )?preliminary", action):
        return "doc_prelim_aff"
    if re.match(r"(amended )?final negative", action):
        return "doc_final_neg"
    if re.match(r"(amended )?final", action):
        return "doc_final_aff"
    return None


def link_commerce(raw: Path, notices: pd.DataFrame, cand: pd.DataFrame, min_jaccard: float = 0.5) -> pd.DataFrame:
    """Commerce investigation notices matched to ITC cases by product words, country and date."""
    case_of = cases(notices)
    rows = []
    for r in notices.itertuples():
        if r.numbers:
            p, c = split_title(r.title)
            rows.append(("adcvd-" + case_of[r.numbers[0]], p, c, pd.Timestamp(r.publication_date)))
    profile: dict[str, dict] = {}
    for cid, p, c, d in rows:
        pr = profile.setdefault(cid, {"prod": set(), "countries": set(), "lo": d, "hi": d})
        pr["prod"] |= p
        pr["countries"] |= c
        pr["lo"], pr["hi"] = min(pr["lo"], d), max(pr["hi"], d)
    out = []
    for f in sorted((raw / "ita").glob("*.json")):
        for doc in json.loads(f.read_text())["response"].get("results", []):
            stage = commerce_stage(doc["title"])
            if stage is None:
                continue
            quarantine.check_date(doc["publication_date"], f"document {doc['document_number']}")
            p, c = split_title(doc["title"])
            d = pd.Timestamp(doc["publication_date"])
            best, score = None, 0.0
            for cid, pr in profile.items():
                if not (c & pr["countries"]) or not (pr["lo"] - pd.Timedelta(days=120) <= d
                                                     <= pr["hi"] + pd.Timedelta(days=120)):
                    continue
                j = len(p & pr["prod"]) / max(len(p | pr["prod"]), 1)
                if j > score:
                    best, score = cid, j
            if best is not None and score >= min_jaccard:
                out.append({"candidate_id": best, "stage": stage, "date": doc["publication_date"],
                            "available_at": pd.Timestamp(doc["publication_date"], tz="UTC"),
                            "document_number": doc["document_number"], "title": doc["title"],
                            "match_jaccard": round(score, 3)})
    return pd.DataFrame(out)
