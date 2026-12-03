"""The 2026 backfill's coverage and spend, as Markdown for its data folder's README (backfill2026.sh writes the data).

    python3 src/api-service/scripts/backfill2026_summary.py /home/haolin/projects/data/trade-risk/backfill2026 \
        20260302 20260831

Per week (Monday), newest first: the days each layer has a selected run for, GDELT batches missing, layer 1's
passes, what layer 2 kept, what the US-policy prefilter sent to layer 3, layer 3's labels, and the model that judged
each day. Then the totals, the guard's ledger (what it charged, the cap's measure, and what the answers' tokens cost
at its list prices) and the test calls made outside it (logs/probes.log). Standard library only; reads the runs'
manifests through CURRENT.json, as the processor does.
"""

import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

PRICE = {"in": 1.50, "out": 7.50}       # layer3_guard.LIST_PRICES, USD per 1M: the same for gemini-3.7 and 3.8-flash
SHORT = {"gemini-3.8-flash": "3.8", "gemini-3.7-flash": "3.7"}


def manifest(data: Path, layer: str, day: str) -> dict | None:
    cur = data / "processed" / layer / day / "CURRENT.json"
    if not cur.exists():
        return None
    run = json.loads(cur.read_text())["run_id"]
    return json.loads((data / "processed" / layer / day / "runs" / run / "manifest.json").read_text())


def week(data: Path, mon: dt.date) -> Counter:
    w, missing = Counter(), set()
    for i in range(7):
        day = (mon + dt.timedelta(days=i)).strftime("%Y%m%d")
        m1, m2, m3 = (manifest(data, layer, day) for layer in ("layer1", "layer2", "layer3"))
        if m1:
            w["l1_days"] += 1
            missing |= set(m1.get("missing") or [])      # each day lists the week's missing batches so far
        if m2:
            w["l2_days"] += 1
            w["l1_pass"] += m2["counts"]["articles"]
            w["l2_kept"] += m2["counts"]["kept"]
        if m3:
            c, model = m3["counts"], m3["prompt"]["model"]
            w["l3_days"] += 1
            w[f"days:{model}"] += 1
            w["l3_in"] += c["articles"]
            w["unjudged"] += c["unjudged"]
            for label in ("relevant", "borderline", "none"):
                w[label] += c["by_label"].get(label, 0)
                w[f"{label}:{model}"] += c["by_label"].get(label, 0)
            w["policy"] += c["by_category"].get("policy", 0)
            w["full_text"] += c["by_text_source"].get("full_text", 0)
            w["kept_l3_days"] += m2["counts"]["kept"] if m2 else 0
            w[f"articles:{model}"] += c["articles"]
    w["missing"] = len(missing)
    return w


def models(w: Counter) -> str:
    days = sorted(((k.split(":", 1)[1], n) for k, n in w.items() if k.startswith("days:")), reverse=True)
    return ", ".join(f"{SHORT.get(m, m)} ×{n}" for m, n in days) or "–"


def tokens_usd(rows: list[dict]) -> float:
    return sum((r["usage"]["prompt"] * PRICE["in"] + (r["usage"]["output"] + r["usage"]["thoughts"]) * PRICE["out"])
               / 1e6 for r in rows)


def probes(path: Path) -> tuple[int, int, float]:
    """Test calls in logs/probes.log: (calls, answered, USD at list price). Two line formats: the first plain calls
    ("TIME HTTP SECONDS IN OUT") and the layer-3-like ones ("TIME MODEL ok|ERROR SECONDS IN OUT")."""
    n = ok = 0
    usd = 0.0
    for line in path.read_text().splitlines() if path.exists() else []:
        f = line.split()
        if len(f) < 5:
            continue
        n += 1
        answered = f[1] == "200" or (len(f) > 2 and f[2] == "ok")
        if answered:
            ok += 1
            usd += (int(f[-2]) * PRICE["in"] + int(f[-1]) * PRICE["out"]) / 1e6
    return n, ok, usd


def main(data: Path, first: str, last: str) -> None:
    start, end = (dt.datetime.strptime(x, "%Y%m%d").date() for x in (first, last))
    weeks, mon = [], end
    while mon >= start:
        weeks.append((mon, week(data, mon)))
        mon -= dt.timedelta(days=7)

    print("| Week (Mon) | Days L1/L2/L3 | Missing batches | Layer 1 passes | Layer 2 kept | To layer 3 | Relevant "
          "(policy) | Borderline | None | Full text | Model (days) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for mon, w in weeks:
        ft = f"{w['full_text'] / w['l3_in']:.0%}" if w["l3_in"] else "–"
        print(f"| {mon} | {w['l1_days']}/{w['l2_days']}/{w['l3_days']} | {w['missing']} | {w['l1_pass']:,} | "
              f"{w['l2_kept']:,} | {w['l3_in']:,} | {w['relevant']:,} ({w['policy']:,}) | {w['borderline']:,} | "
              f"{w['none']:,} | {ft} | {models(w)} |")

    tot = sum((w for _, w in weeks), Counter())
    full = sorted(mon for mon, w in weeks if w["l3_days"] == 7)
    part = sorted(str(mon) for mon, w in weeks if 0 < w["l3_days"] < 7)
    print()
    print(f"- Layer 3 on all 7 days: {len(full)} weeks"
          + (f", {full[0]} to {full[-1] + dt.timedelta(days=6)}" if full else "")
          + (f"; partial weeks: {', '.join(part)}" if part else "") + f"; unjudged articles: {tot['unjudged']}.")
    if tot["kept_l3_days"]:
        print(f"- The prefilter sent {tot['l3_in']:,} of the {tot['kept_l3_days']:,} articles layer 2 kept on those "
              f"days ({tot['l3_in'] / tot['kept_l3_days']:.1%}); layer 3 judged {tot['relevant']:,} relevant "
              f"({tot['policy']:,} policy), {tot['borderline']:,} borderline, {tot['none']:,} none.")
    for m in sorted({k.split(":", 1)[1] for k in tot if k.startswith("days:")}, reverse=True):
        a = tot[f"articles:{m}"]
        print(f"- {m}: {tot[f'days:{m}']} days, {a:,} articles, {tot[f'relevant:{m}']:,} relevant "
              f"({tot[f'relevant:{m}'] / a:.1%}), {tot[f'borderline:{m}']:,} borderline, {tot[f'none:{m}']:,} none.")

    ledger = data / "guards/l3_backfill.jsonl"
    if ledger.exists():
        L = [json.loads(x) for x in ledger.read_text().splitlines() if x.strip()]
        by = Counter(r["guard"] for r in L)
        v2 = [r for r in L if r["guard"] == "v2"]
        print(f"- Ledger: {len(L):,} chunks ({', '.join(f'{v} {n}' for v, n in sorted(by.items()))}), "
              f"{sum(r['calls'] for r in L):,} calls, {sum(r['errors'] for r in L):,} failed, "
              f"{sum(r.get('refused_429', 0) for r in L):,} attempts refused with 429 (v3 chunks); charged "
              f"${L[-1]['spent_usd']:.2f} of the ${L[-1]['cap_usd']:.0f} cap. The answers' tokens at list price: "
              f"${tokens_usd(L):.2f}" + (f" (the v2 chunks charged ${sum(r['charged_usd'] for r in v2):.2f} for "
                                         f"${tokens_usd(v2):.2f} of tokens)." if v2 else "."))
        for m in sorted({r.get("model", "gemini-3.8-flash") for r in L}, reverse=True):
            rows = [r for r in L if r.get("model", "gemini-3.8-flash") == m]
            print(f"  - {m}: {sum(r['calls'] - r['errors'] for r in rows):,} answered calls, charged "
                  f"${sum(r['charged_usd'] for r in rows):.2f}, tokens ${tokens_usd(rows):.2f}.")
    n, ok, usd = probes(data / "logs/probes.log")
    if n:
        print(f"- Test calls outside the ledger (logs/probes.log): {n:,}, {ok:,} answered, about ${usd:.2f} at list "
              "price.")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
