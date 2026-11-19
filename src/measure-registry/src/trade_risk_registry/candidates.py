"""Candidates: which documents form one action (by docket), and each candidate's stage history and status."""

from collections import defaultdict

import pandas as pd

from . import stages

PASSIVE_STAGES = {"exclusion", "extended", "procedural"}   # never decide whether an action took effect
ACTION_STAGES = {"initiated", "proposed", "determination", "final", "modified", "terminated", "withdrawn",
                 "petition"}


class UnionFind:
    """Disjoint sets of dockets; each set is named by its lowest docket."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = sorted([ra, rb])
            self.parent[hi] = lo


def docket_groups(rows: list[dict]) -> UnionFind:
    """Dockets that appear together in one document's API docket field are one group."""
    uf = UnionFind()
    for r in rows:
        ds = r["api_docket_ids"]
        for d in ds:
            uf.find(d)
        for d in ds[1:]:
            uf.union(ds[0], d)
    return uf


def resolve_docket(row: dict) -> tuple[str | None, str]:
    """(docket, rule): the API field's first docket, else the body's only docket, else none."""
    if row["api_docket_ids"]:
        return row["api_docket_ids"][0], "docket.api"
    if len(row["text_docket_ids"]) == 1:
        return row["text_docket_ids"][0], "docket.text_single"
    return None, "docket.none"


def candidate_for(row: dict, docket: str | None, uf: UnionFind) -> str:
    if docket:
        return uf.find(docket)
    if set(row["stages"]) <= PASSIVE_STAGES:
        return f"{row['investigation']}:undocketed-exclusions"
    return f"FR-{row['document_number']}"


def assign_candidates(rows: list[dict]) -> None:
    """Set docket_id, docket_rule and candidate_id on each in-scope row, in place.

    1. Dockets that appear together in one document's API docket field are one candidate (union-find); its id is the
       lowest docket. Rule docket.api.
    2. No API docket, exactly one docket in the body: that docket. Rule docket.text_single.
    3. Otherwise no docket. Exclusion, extension and procedural notices go to one candidate per investigation
       (`<investigation>:undocketed-exclusions`), since they do not change whether an action took effect.
       Anything else becomes its own candidate `FR-<document_number>` and is queued. Rule docket.none.
    """
    uf = docket_groups(rows)
    for r in rows:
        r["docket_id"], r["docket_rule"] = resolve_docket(r)
        r["candidate_id"] = candidate_for(r, r["docket_id"], uf)


def kind(stage_set: set[str]) -> str:
    if stage_set & ACTION_STAGES:
        return "action"
    if stage_set & {"exclusion", "extended"}:
        return "exclusion"
    if "review" in stage_set:
        return "review"
    return "other"


_PENDING_STATUS = [("determination", "determined_no_action_yet"), ("proposed", "proposed"),
                   ("initiated", "investigation_open"), ("petition", "petition"), ("review", "review_open")]


def _ended_status(events: pd.DataFrame) -> str | None:
    """terminated, withdrawn or suspended, when the latest ladder event says so."""
    ladder = events[events["stage"].isin(stages.LADDER)].sort_values("date")
    if ladder.empty:
        return None
    last = ladder.iloc[-1]
    if last["stage"] in ("terminated", "withdrawn"):
        return last["stage"]
    return "suspended" if last["rule"] == "modified.title_suspension" else None


def status(events: pd.DataFrame) -> str:
    """Status as of the last document in the window, from the latest ladder event and the scheduled dates."""
    ended = _ended_status(events)
    if ended:
        return ended
    st = set(events["stage"])
    if st & {"final", "modified"}:
        return "scheduled_effective" if "scheduled_effective" in st else "final_no_scheduled_date"
    for stage, label in _PENDING_STATUS:
        if stage in st:
            return label
    if st & {"exclusion", "extended"}:
        return "exclusion_process"
    return "unclassified"


def stage_history(events: pd.DataFrame) -> str:
    """'2018-06-20 final+proposed; ...': the stages per publication day, without scheduled dates."""
    hist = defaultdict(list)
    for _, e in events[events["stage"] != "scheduled_effective"].sort_values("date").iterrows():
        if e["stage"] not in hist[e["date"]]:
            hist[e["date"]].append(e["stage"])
    return "; ".join(f"{d} {'+'.join(s)}" for d, s in sorted(hist.items()))


def latest_ladder_stage(events: pd.DataFrame) -> str | None:
    return next((e for e in events[events["stage"].isin(stages.LADDER)].sort_values("date")["stage"][::-1]), None)


def _union_sorted(lists) -> list:
    return sorted({x for xs in lists for x in xs})


def candidate_dockets(rows: list[dict]) -> list[str]:
    """Every docket a candidate's documents name in the API field, plus the dockets they were filed under."""
    return _union_sorted(r["api_docket_ids"] + ([r["docket_id"]] if r["docket_id"] else []) for r in rows)


def candidate_row(cid: str, events: pd.DataFrame, rows: list[dict], queued: set[str]) -> dict:
    st = set(events["stage"])
    return {
        "candidate_id": cid,
        "kind": kind(st),
        "investigation": sorted({r["investigation"] for r in rows}),
        "dockets": candidate_dockets(rows),
        "n_documents": len(rows),
        "document_numbers": [r["document_number"] for r in rows],
        "first_seen": min(r["available_at"] for r in rows),
        "first_publication_date": min(r["publication_date"] for r in rows),
        "last_publication_date": max(r["publication_date"] for r in rows),
        "first_title": rows[0]["title"],
        "stage_history": stage_history(events),
        "stages": [s for s in stages.PRECEDENCE if s in st],
        "latest_ladder_stage": latest_ladder_stage(events),
        "scheduled_effective_dates": _union_sorted(r["scheduled_effective_dates"] for r in rows),
        "status": status(events),
        "needs_adjudication": cid in queued,
    }


def candidate_table(stage_events: pd.DataFrame, scoped: list[dict], queued: set[str]) -> pd.DataFrame:
    by_cid: dict[str, list[dict]] = defaultdict(list)
    for r in scoped:
        by_cid[r["candidate_id"]].append(r)
    return pd.DataFrame([candidate_row(cid, ev, by_cid[cid], queued)
                         for cid, ev in stage_events.groupby("candidate_id", sort=True)])
