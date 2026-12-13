"""Whom the record says a measure falls on, checked two ways (docs/official-verification/KNOWN_ISSUES.md, issue 3).

    uv run python scripts/countries_check.py --record DIR [--json FILE] [--show]

DIR is a `registry official-build` folder (measures.json). No model is called and nothing but --json is written.

1. **Measures no user can be shown.** The first page lists a measure for a user when it names the country on the
   other side of one of their lanes, or reaches every trading partner. A measure with no country that is not on every
   partner meets nobody's lane, whatever it does. Counted by legal basis.

2. **The rules' countries beside a model's.** `official-read` had a model read each measure's documents
   (`read.countries`, shown on the pages as the model's and read by no rule). On 80 labelled test documents its
   subject countries were right 96% of the time and none was missed (src/measure-registry/README.md), so it is a fair
   reference, not a perfect one. For every measure other than an AD/CVD case (a case's country is its case number's)
   that the model read and the rules do not hold as on every partner: the countries both name (right), those only
   the rules name (extra) and those only the model names (missed), summed; and how many measures have the same set.
   The model's countries are those it read in the documents the measure's own countries come from: `agrees`,
   `added` and `held` of the block (readings.block).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def model_countries(m: dict) -> set[str] | None:
    """The countries a model read in the documents the measure's countries come from; None when it read none of
    those documents."""
    block = (m.get("read") or {}).get("countries")
    if block is None:
        return None
    return {x["country"] if isinstance(x, dict) else x for k in ("agrees", "added", "held") for x in block.get(k) or []}


def run(measures: list[dict]) -> dict:
    nobody = [m for m in measures if not m.get("countries") and not m.get("all_partners")]
    kinds, total, differ = Counter(), Counter(), []
    for m in measures:
        model = model_countries(m)
        if m["instrument"] == "adcvd" or model is None or m.get("all_partners"):
            continue
        rules = set(m.get("countries") or [])
        if not rules and not model:
            kinds["neither names a country"] += 1
            continue
        total.update(right=len(rules & model), extra=len(rules - model), missed=len(model - rules))
        kinds["same countries" if rules == model else "the rules name none" if not rules else
              "the model names none" if not model else "they differ"] += 1
        if rules != model:
            differ.append({"measure_id": m["measure_id"], "title": m.get("title"), "rules_only": sorted(rules - model),
                           "model_only": sorted(model - rules)})
    given, there = total["right"] + total["extra"], total["right"] + total["missed"]
    return {"measures": len(measures),
            "no_lane_can_meet": {"measures": len(nobody), "by_instrument": dict(Counter(m["instrument"] for m in nobody)),
                                 "in_force": sum(m.get("stage") == "in_force" for m in nobody),
                                 "ids": sorted(m["measure_id"] for m in nobody)},
            "beside_the_model": {"measures_compared": sum(kinds.values()) - kinds["neither names a country"],
                                 **{k: kinds[k] for k in ("same countries", "the rules name none", "they differ",
                                                          "the model names none", "neither names a country")},
                                 "countries": {"right": total["right"], "extra": total["extra"],
                                               "missed": total["missed"],
                                               "precision": round(total["right"] / given, 3) if given else None,
                                               "recall": round(total["right"] / there, 3) if there else None},
                                 "differ": differ}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", required=True, help="a registry official-build folder (measures.json)")
    ap.add_argument("--json", help="write the result here")
    ap.add_argument("--show", action="store_true", help="list the measures whose countries differ from the model's")
    a = ap.parse_args()
    data = json.loads((Path(a.record) / "measures.json").read_text(encoding="utf-8"))
    out = run(data["measures"])
    n, b = out["no_lane_can_meet"], out["beside_the_model"]
    print(f"record as of {data.get('as_of')}: {out['measures']} measures")
    print(f"no country and not on every partner       {n['measures']} ({n['in_force']} in force) {n['by_instrument']}")
    print(f"measures compared with the model's reading {b['measures_compared']}: {b['same countries']} the same, "
          f"{b['the rules name none']} where the rules name none, {b['they differ']} differ, "
          f"{b['the model names none']} where the model names none")
    c = b["countries"]
    print(f"countries                                  right {c['right']}, only the rules {c['extra']}, only the model "
          f"{c['missed']}: precision {c['precision']}, recall {c['recall']}")
    if a.show:
        for d in b["differ"]:
            more = f" ... {len(d['model_only'])}" if len(d["model_only"]) > 12 else ""
            print(f"  {d['measure_id'][:56]:56} rules only {d['rules_only']} | model only {d['model_only'][:12]}{more}")
    if a.json:
        Path(a.json).write_text(json.dumps({"record_as_of": data.get("as_of"), **out}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
