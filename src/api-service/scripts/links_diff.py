"""Which report links change when the official record changes, with the linker as it is.

    uv run python scripts/links_diff.py --before DIR --after DIR --stories FILE [FILE ...] --out DIR

Both DIRs hold a `measures.json` of `registry official-build`, built from the same documents as of the same time; they
differ in what the rules read from them (written for the duty rates: docs/official-verification/KNOWN_ISSUES.md, issue
1). Every report of the story files (`processor stories`) is linked twice by the served linker
(`official.link_report`), each as of the end of its own day, as the audit of 2026-12-10 did. Nothing in the linker is
changed or switched off, no model is called, and only `--out` is written:

- `links_gone.jsonl`: a link the first record gives and the second does not, with the reasons it rested on;
- `links_come.jsonl`: the reverse;
- `summary.json`: reports, reports linked and links under each record, the changes per measure, and the measures
  only one record holds.

The two records must be as of the same time. A rule change can find a measure the other record lacks (two ended duty
cases, with the record fixes of 2026-12-13): a link to it comes or goes like any other, and the summary names it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import official

config.LINKS_DIR = None      # the rule linker on two records: never a store of answers (v2/link_store.py)


def end_of_day(r: dict) -> datetime:
    t = official.ts(r["crawl_time"])
    return datetime(t.year, t.month, t.day, 23, 59, 59, tzinfo=UTC)


def diff(before: dict, after: dict, reports: list[dict]) -> dict:
    """Link every report against both records; the links that go and come, and the counts."""
    titles = {m["measure_id"]: m["title"] for m in after["measures"] + before["measures"]}
    gone, come, n = [], [], Counter()
    day = None
    for r in sorted(reports, key=lambda r: str(r["crawl_time"])):
        as_of = end_of_day(r)
        if as_of.date() != day:               # one day's index at a time: the record keeps the last few it was asked
            day = as_of.date()
            before.pop("_links", None)
            after.pop("_links", None)
        a, b = official.link_report(r, before, as_of), official.link_report(r, after, as_of)
        ia, ib = {h.view.id for h in a}, {h.view.id for h in b}
        n["reports"] += 1
        n["reports about a US measure"] += official.about_us(r)
        n["reports linked, before"] += bool(ia)
        n["reports linked, after"] += bool(ib)
        n["links, before"] += len(ia)
        n["links, after"] += len(ib)
        base = {"report": r["id"], "crawl_time": str(r["crawl_time"]), "title": r.get("title"),
                "announced_rate": r.get("announced_rate")}
        gone += [{**base, "measure": h.view.id, "measure_title": titles.get(h.view.id, ""), "reasons": h.reasons,
                  "after": sorted(ib)} for h in a if h.view.id not in ib]
        come += [{**base, "measure": h.view.id, "measure_title": titles.get(h.view.id, ""), "reasons": h.reasons,
                  "before": sorted(ia)} for h in b if h.view.id not in ia]
    return {"gone": gone, "come": come, "summary": {
        **n, "links gone": len(gone), "links come": len(come),
        "reports with a changed link": len({x["report"] for x in gone + come}),
        "gone by measure": dict(Counter(x["measure"] for x in gone).most_common()),
        "come by measure": dict(Counter(x["measure"] for x in come).most_common())}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--after", type=Path, required=True)
    ap.add_argument("--stories", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    before, after = official._load(a.before), official._load(a.after)
    if before is None or after is None:
        sys.exit("no measures.json in --before or --after")
    if before.get("as_of") != after.get("as_of"):
        sys.exit("the two records are not as of the same time")
    ids = [{m["measure_id"] for m in rec["measures"]} for rec in (before, after)]
    seen, reports = set(), []
    for p in a.stories:
        for line in p.open(encoding="utf-8"):
            r = json.loads(line)
            if r["id"] not in seen:
                seen.add(r["id"])
                reports.append(r)
    res = diff(before, after, reports)
    a.out.mkdir(parents=True, exist_ok=True)
    for name in ("gone", "come"):
        (a.out / f"links_{name}.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False, default=str) + "\n" for x in res[name]), encoding="utf-8")
    res["summary"].update({"measures only before": sorted(ids[0] - ids[1]), "measures only after": sorted(ids[1] - ids[0]),
                           "before": str(a.before), "after": str(a.after), "stories": [str(p) for p in a.stories],
                           "record_as_of": [before.get("as_of"), after.get("as_of")]})
    (a.out / "summary.json").write_text(json.dumps(res["summary"], indent=1), encoding="utf-8")
    print(json.dumps(res["summary"], indent=1))


if __name__ == "__main__":
    main()
