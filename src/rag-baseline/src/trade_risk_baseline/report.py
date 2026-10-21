"""Three read-only reports over what a run produced.

* ``audit``     -- independent leakage check. The unit tests prove the code filters
                   correctly; this proves the run was *configured* correctly.
* ``stability`` -- agreement across repeats. With no ground truth this is one of the few
                   quality signals available: an alert that appears in one run of three is
                   noise, whatever its stated probability.
* ``spotcheck`` -- a manual review sheet. Not an evaluation; it only asks whether a
                   prediction has news behind it.
"""

import json
import random
import re
import statistics
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

from trade_risk_baseline import config, pit, trace

EXCERPT_CHARS = 400


# --- audit -----------------------------------------------------------------

def audit(as_of: str | date, directory: Path | None = None) -> list[dict]:
    """Every retrieved document on every trace line must predate the as-of instant."""
    records = trace.load(as_of, directory)
    cutoff = pit.parse_as_of(as_of if isinstance(as_of, str) else as_of.isoformat())
    violations = []
    for rec in records:
        for hit in rec.get("retrieved") or []:
            available = pd.Timestamp(hit["available_at"])
            if available.tzinfo is None:
                available = available.tz_localize("UTC")
            if available >= cutoff:
                violations.append({
                    "call_id": rec.get("call_id"),
                    "gkg_record_id": hit["gkg_record_id"],
                    "available_at": hit["available_at"],
                    "as_of": cutoff.isoformat(),
                })
    return violations


# --- alerts on disk --------------------------------------------------------

def alerts_dir(as_of: str | date) -> Path:
    as_of = as_of.isoformat() if isinstance(as_of, date) else as_of
    return config.ALERT_DIR / as_of


def save_alerts(alerts: list, as_of: str | date, run_index: int) -> Path:
    d = alerts_dir(as_of)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"run{run_index}.json"
    p.write_text(
        json.dumps([a.model_dump(mode="json") for a in alerts], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return p


def load_runs(as_of: str | date) -> dict[int, list[dict]]:
    d = alerts_dir(as_of)
    out = {}
    for p in sorted(d.glob("run*.json")):
        out[int(p.stem.removeprefix("run"))] = json.loads(p.read_text(encoding="utf-8"))
    return out


# --- stability -------------------------------------------------------------

def stability(as_of: str | date) -> str:
    runs = load_runs(as_of)
    if not runs:
        return f"# Stability {as_of}\n\nNo alert files found.\n"

    n_runs = len(runs)
    by_id: dict[str, list[dict]] = defaultdict(list)
    for alerts in runs.values():
        for a in alerts:
            by_id[a["alert_id"]].append(a)

    lines = [
        f"# Stability — as-of {as_of}",
        "",
        f"{n_runs} repeats at temperature {config.TEMPERATURE}. "
        f"Alerts matched across runs by `alert_id` "
        f"(implementer + instrument_group + direction + HS codes + product_scope; "
        f"`measure_summary` is excluded because its wording changes every run).",
        "",
        "| alert_id | runs | implementer | instrument | stage(s) | prob mean | prob sd | summary |",
        "|---|---|---|---|---|---|---|---|",
    ]

    rows = sorted(by_id.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for aid, group in rows:
        probs = [a["prob_in_force_within_8w"] for a in group]
        stages = sorted({a["stage"] for a in group})
        sd = f"{statistics.stdev(probs):.3f}" if len(probs) > 1 else "—"
        lines.append(
            f"| `{aid}` | {len(group)}/{n_runs} | {group[0]['implementer']} | "
            f"{group[0]['instrument_group']} | {'/'.join(stages)} | "
            f"{statistics.mean(probs):.2f} | {sd} | {group[0]['measure_summary'][:70]} |"
        )

    per_run = ", ".join(f"run{k}={len(v)}" for k, v in sorted(runs.items()))
    unanimous = sum(1 for _, g in rows if len(g) == n_runs)
    singleton = sum(1 for _, g in rows if len(g) == 1)
    lines += [
        "",
        "## Summary",
        "",
        f"- Alerts per run: {per_run}",
        f"- Distinct alert ids: {len(rows)}",
        f"- In every run: {unanimous} ({unanimous / len(rows):.0%})" if rows else "",
        f"- In only one run: {singleton} ({singleton / len(rows):.0%})" if rows else "",
        "",
        "> Reading guide: if more than half the ids appear in only one of the runs, "
        "retrieval or the prompt is too unstable to build on. At temperature 0 this "
        "measures reproducibility rather than robustness — perfect agreement here does "
        "not mean the judgments are robust, only that they repeat.",
        "",
    ]
    return "\n".join(l for l in lines if l != "")


# --- spotcheck -------------------------------------------------------------

# A document block starts at the beginning of a line with its GKG record id in brackets.
# Splitting on blank lines does not work: article bodies contain their own blank lines, and
# the first document is glued to the "DOCUMENTS" header by a single newline.
_BLOCK_RE = re.compile(r"^\[(\d{14}-[0-9A-Za-z]+)\]", re.M)


def _prompt_blocks(prompt: str) -> dict[str, str]:
    """Recover the per-document text exactly as it appeared in the prompt."""
    marks = list(_BLOCK_RE.finditer(prompt))
    blocks = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(prompt)
        blocks[m.group(1)] = prompt[m.start():end].strip()
    return blocks


def spotcheck(as_of: str | date, n: int = 10, seed: int = 0) -> str:
    runs = load_runs(as_of)
    if not runs:
        return f"# Spot-check {as_of}\n\nNo alert files found.\n"
    alerts = runs[min(runs)]
    if not alerts:
        return f"# Spot-check {as_of}\n\nRun produced no alerts.\n"

    blocks: dict[str, str] = {}
    for rec in trace.load(as_of):
        if rec.get("prompt"):
            blocks |= _prompt_blocks(rec["prompt"])

    rng = random.Random(seed)
    sample = rng.sample(alerts, min(n, len(alerts)))

    lines = [
        f"# Spot-check — as-of {as_of}",
        "",
        f"{len(sample)} alerts sampled from run{min(runs)} of {len(alerts)}. "
        "This is **not an evaluation** — there is no ground truth yet. It asks one thing: "
        "does each prediction have news behind it?",
        "",
        "Tick each box per alert.",
        "",
    ]

    for i, a in enumerate(sample, 1):
        lines += [
            f"## {i}. {a['measure_summary']}",
            "",
            f"- **id** `{a['alert_id']}` · query `{a['query_id']}`",
            f"- **{a['implementer']}** · {a['instrument_group']} · {a['direction']} · "
            f"stage **{a['stage']}** · severity {a['severity']}",
            f"- products: {a['product_text']} "
            f"(HS {', '.join(a['hs_codes']) if a['hs_codes'] else '—'}, {a['product_scope']})",
            f"- effective date: {a['expected_effective_date'] or '—'} · "
            f"already in force: {a['already_in_force_at_issue']}",
            f"- **P(in force within 8 weeks) = {a['prob_in_force_within_8w']:.2f}** "
            f"(by {a['horizon_end']})",
            f"- rationale: {a['probability_rationale']}",
            "",
            "### Cited articles",
            "",
        ]
        for c in a["citations"]:
            excerpt = blocks.get(c["gkg_record_id"], "")
            excerpt = excerpt[:EXCERPT_CHARS].replace("\n", "\n  > ")
            lines += [
                f"- **[{c['gkg_record_id']}]** {c['source']} · visible {c['available_at']} "
                f"· text: {c['text_source']}",
                f"  <{c['url']}>",
                "",
                f"  > {excerpt}",
                "",
            ]
        lines += [
            "- [ ] 引用真实存在，且 `available_at` 早于 as-of",
            "- [ ] 引用确实在讲这条措施（不是蹭主题词）",
            "- [ ] 8 周概率与引文内容一致，没有明显离谱",
            "",
            "---",
            "",
        ]

    lines += [
        "## Tally",
        "",
        f"| check | passed / {len(sample)} |",
        "|---|---|",
        "| citation exists and predates as-of | |",
        "| citation is about this measure | |",
        "| probability consistent with the evidence | |",
        "",
    ]
    return "\n".join(lines)


def write(text: str, name: str) -> Path:
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    p = config.REPORT_DIR / name
    p.write_text(text, encoding="utf-8")
    return p
