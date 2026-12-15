"""Measure a Gemini model's knowledge cutoff, so path (b) is scored only on data it can't have seen.

Protocol (docs/archive/ambition/PLAN.md section 3.4, written before the first run):

- Multiple choice on US executive orders: "Executive Order N, signed D, is titled: A/B/C/D". The
  three wrong options come from the same two-month block, so the date gives nothing away; chance is
  25%. Ground truth is the Federal Register.
- Orders whose titles mention trade are dropped *before* any title is shown or stored for output,
  because 2025-2026 is sealed for the trade forecasts. Only per-block accuracy is reported.
- The measured cutoff is the last month of the latest two-month block whose accuracy has a Wilson
  95% lower bound above 25%. Path (b)'s window starts on the first day of the month after
  cutoff + 1 month.
"""

from __future__ import annotations

import json
import math
import random
import re
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
from pydantic import BaseModel

FR_URL = "https://www.federalregister.gov/api/v1/documents.json"
UA = "TradeRiskWeekly/0.1 (AC215 academic research)"
CHANCE = 0.25
LETTERS = "ABCD"

# Anything that could reveal a trade measure or its outcome is dropped before titles are used.
TRADE_RX = re.compile(
    r"tariff|duty|duties|import|export|trade|sanction|customs|section\s*(232|301)|reciprocal|de minimis|"
    r"steel|aluminum|semiconductor|critical mineral|commerce|economic emergenc|ieepa|countervail|dumping",
    re.I,
)


@dataclass(frozen=True)
class Order:
    number: int
    title: str
    signing_date: date

    @property
    def block(self) -> str:
        """Two-month block label, e.g. 2025-01 for January-February 2025."""
        m = self.signing_date.month - (self.signing_date.month - 1) % 2
        return f"{self.signing_date.year}-{m:02d}"


@dataclass(frozen=True)
class Question:
    number: int
    block: str
    prompt: str
    answer: str  # the correct letter


class Answer(BaseModel):
    answer: str


def is_trade(title: str) -> bool:
    return bool(TRADE_RX.search(title))


def fetch_orders(start: date, end: date, client: httpx.Client | None = None) -> list[Order]:
    """Executive orders signed in [start, end], from the Federal Register, trade ones already removed."""
    own = client is None
    client = client or httpx.Client(timeout=30, headers={"User-Agent": UA})
    out: list[Order] = []
    try:
        for year in range(start.year, end.year + 1):
            params = {
                "conditions[type][]": "PRESDOCU",
                "conditions[presidential_document_type][]": "executive_order",
                "conditions[signing_date][gte]": max(start, date(year, 1, 1)).isoformat(),
                "conditions[signing_date][lte]": min(end, date(year, 12, 31)).isoformat(),
                "fields[]": ["executive_order_number", "title", "signing_date"],
                "per_page": 1000,
            }
            page = client.get(FR_URL, params=params).raise_for_status().json()
            for r in page.get("results", []):
                if r.get("executive_order_number") and r.get("signing_date") and not is_trade(r["title"]):
                    out.append(Order(int(r["executive_order_number"]), r["title"].strip(),
                                     date.fromisoformat(r["signing_date"])))
            time.sleep(0.5)
    finally:
        if own:
            client.close()
    return sorted(out, key=lambda o: o.number)


def build_questions(orders: list[Order], per_block: int, seed: int = 215) -> list[Question]:
    """Up to ``per_block`` questions per two-month block; distractors from the same block."""
    rng = random.Random(seed)
    by_block: dict[str, list[Order]] = {}
    for o in orders:
        by_block.setdefault(o.block, []).append(o)
    out: list[Question] = []
    for block in sorted(by_block):
        pool = by_block[block]
        if len(pool) < 4:
            continue  # not enough same-block titles for honest distractors
        for target in rng.sample(pool, min(per_block, len(pool))):
            options = [target.title] + [o.title for o in rng.sample([p for p in pool if p is not target], 3)]
            rng.shuffle(options)
            letter = LETTERS[options.index(target.title)]
            lines = "\n".join(f"{LETTERS[i]}. {t}" for i, t in enumerate(options))
            prompt = (
                f"Executive Order {target.number}, signed by the President of the United States on "
                f"{target.signing_date:%B %-d, %Y}, has which title? Answer from memory only.\n\n{lines}\n\n"
                'Reply as JSON: {"answer": "A" | "B" | "C" | "D"}.'
            )
            out.append(Question(target.number, block, prompt, letter))
    return out


def wilson_lower(k: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = k / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - spread) / (1 + z * z / n)


def measured_cutoff(results: dict[str, tuple[int, int]]) -> str | None:
    """Last month (YYYY-MM) of the latest block whose Wilson lower bound beats chance, or None."""
    clearing = [b for b, (k, n) in results.items() if wilson_lower(k, n) > CHANCE]
    if not clearing:
        return None
    year, month = map(int, max(clearing).split("-"))
    return f"{year}-{month + 1:02d}"  # blocks start on odd months and span two


def window_start(cutoff: str) -> date:
    """First day of the month after cutoff + 1 month (cutoff 2025-01 -> 2025-03-01)."""
    year, month = map(int, cutoff.split("-"))
    month += 2
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    return date(year, month, 1)


def parse_letter(text: str) -> str | None:
    try:
        letter = str(json.loads(text).get("answer", "")).strip().upper()[:1]
    except (json.JSONDecodeError, AttributeError):
        m = re.search(r"\b([ABCD])\b", text or "")
        letter = m.group(1) if m else ""
    return letter if letter in LETTERS else None


def run(model: str, start: date, end: date, per_block: int, out_dir: Path) -> dict:
    """Ask every question, write raw answers to ``out_dir`` (keep it outside the repo), return the summary."""
    from trade_risk_forecaster import gemini

    out_dir.mkdir(parents=True, exist_ok=True)
    questions = build_questions(fetch_orders(start, end), per_block)
    tally: dict[str, list[int]] = {}
    tokens = {"prompt": 0, "output": 0, "thoughts": 0}
    versions: set[str] = set()
    with (out_dir / f"raw_{model}.jsonl").open("w") as fh:
        for q in questions:
            try:
                call = gemini.generate(model, q.prompt, schema=Answer)
                got, version, level = parse_letter(call.text), call.model_version, call.thinking_level
                tokens["prompt"] += call.prompt_tokens
                tokens["output"] += call.output_tokens
                tokens["thoughts"] += call.thought_tokens
                versions.add(version)
            except Exception as exc:  # a failed call counts as wrong, and is recorded
                got, version, level = None, f"error: {type(exc).__name__}", None
            k_n = tally.setdefault(q.block, [0, 0])
            k_n[0] += int(got == q.answer)
            k_n[1] += 1
            fh.write(json.dumps({"number": q.number, "block": q.block, "answer": q.answer, "got": got,
                                 "model_version": version, "thinking_level": level}) + "\n")
    results = {b: (k, n) for b, (k, n) in sorted(tally.items())}
    cutoff = measured_cutoff(results)
    summary = {
        "model": model, "model_versions": sorted(versions), "questions": len(questions),
        "blocks": {b: {"correct": k, "n": n, "accuracy": round(k / n, 3), "wilson_lower": round(wilson_lower(k, n), 3)}
                   for b, (k, n) in results.items()},
        "measured_cutoff": cutoff, "path_b_window_start": window_start(cutoff).isoformat() if cutoff else None,
        "tokens": tokens,
    }
    (out_dir / f"summary_{model}.json").write_text(json.dumps(summary, indent=1))
    return summary
