"""Train, validation and test files for Vertex AI supervised tuning, split so the test says something about new days
and new users:

- by time: events of the last `test_days` days are test only; the rest are train or validation;
- by user: a share of the users is held out and appears in test only, so test also covers users never seen in training.

Each line is one example in the Gemini tuning format: the student's short instruction as systemInstruction, the pair
as the user turn and the teacher's judgment (JSON) as the model turn. Only pairs the teacher answered are used.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from trade_risk_tuning.prompts import STUDENT_SYSTEM, user_message
from trade_risk_tuning.schema import Event, Judgment, Pair, Profile


def split(pairs: list[Pair], events: dict[str, Event], profiles: list[Profile], test_days: int, held_out: float,
          val_share: float, seed: int, held_users: set[str] | None = None) -> tuple[dict[str, list[Pair]], dict]:
    """(pairs by split, what was held out: the users and the test days). `held_users` fixes the held-out users,
    for a dataset that must keep an earlier one's test."""
    days = sorted({e.day for e in events.values()})
    test_day_set = set(days[-test_days:]) if test_days else set()
    rng = random.Random(seed)
    ids = sorted(p.id for p in profiles)
    rng.shuffle(ids)
    held = held_users if held_users is not None else set(ids[: round(len(ids) * held_out)])
    out: dict[str, list[Pair]] = {"train": [], "val": [], "test": []}
    for p in pairs:
        e = events[p.event_id]
        if e.day in test_day_set:
            out["test"].append(p)
        elif p.profile_id in held:
            continue   # a held-out user's pair on a training day is used nowhere
        else:
            # validation by event, so one story's pairs are never on both sides
            h = int(hashlib.sha256(f"{seed}:{e.dkey}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
            out["val" if h < val_share else "train"].append(p)
    return out, {"held_out_users": sorted(held), "test_days": sorted(test_day_set)}


def example(p: Profile, e: Event, j: dict) -> dict:
    answer = Judgment.model_validate(j).model_dump()
    return {"systemInstruction": {"role": "system", "parts": [{"text": STUDENT_SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": user_message(p, e)}]},
                         {"role": "model", "parts": [{"text": json.dumps(answer, ensure_ascii=False)}]}]}


def write(out_dir: Path, parts: dict, profiles: dict[str, Profile], events: dict[str, Event],
          labels: dict[str, dict], repeat: dict[str, int] | None = None) -> dict:
    """`repeat` writes train examples of a relevance class several times ({"indirect": 2}): a rare class the student
    otherwise folds into the others. Validation and test are never repeated."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {}
    for name in ("train", "val", "test"):
        rows = [(p, labels[p.id]) for p in parts[name] if p.id in labels]
        if name == "train" and repeat:
            rows = [r for r in rows for _ in range(repeat.get(r[1]["relevance"], 1))]
        with (out_dir / f"{name}.jsonl").open("w") as fh:
            for p, j in rows:
                fh.write(json.dumps(example(profiles[p.profile_id], events[p.event_id], j), ensure_ascii=False) + "\n")
        with (out_dir / f"{name}_pairs.jsonl").open("w") as fh:   # ids and labels, for evaluation
            for p, j in rows:
                fh.write(json.dumps({**p.model_dump(), "label": j}) + "\n")
        stats[name] = {"examples": len(rows), "by_relevance": dict(Counter(j["relevance"] for _, j in rows)),
                       "by_reason": dict(Counter(p.reason for p, _ in rows))}
    return stats
