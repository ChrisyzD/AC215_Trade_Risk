"""BatchJudge: many items per LLM request, strictly validated, on top of Judge (cache, budget, offline mode unchanged).

A Task says what is asked (system prompt, JSON schema, how to render items, which answer values are legal). BatchJudge cuts
the items into chunks of `batch_size`, asks once per chunk, checks the answer (schema shape, every id exactly once, no unknown
or duplicate ids, legal values) and, if the answer is invalid, asks once more with the errors listed. A chunk that hits a
context or output limit is split in half and retried (up to `max_splits` times). Items that still have no valid answer are
returned as `unresolved` with a reason; they are never turned into DIFFERENT or any other label. CacheMiss and BudgetStop
propagate to the caller."""

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

LIMIT_PATTERN = re.compile(r"exceed|too long|context (length|window)|token limit|too many tokens|maximum.*tokens", re.I)


@dataclass
class Task:
    name: str
    system: str
    schema: dict
    render: Callable[[list[dict], list[str]], str]      # (items, errors of the previous answer) -> user prompt
    rows_key: str                                        # the answer's list, e.g. "decisions"
    id_key: str                                          # the field of each row that carries the item id
    check_row: Callable[[dict], str | None] = lambda row: None   # an error text for an illegal value, else None
    item_id: Callable[[dict], str] = lambda item: item["id"]


@dataclass
class Result:
    answers: dict = field(default_factory=dict)          # item id -> its validated row
    unresolved: dict = field(default_factory=dict)       # item id -> reason (invalid after repair, or limit at size 1)


def _split_error(e: Exception) -> bool:
    return bool(LIMIT_PATTERN.search(str(e))) and type(e).__name__ not in ("CacheMiss", "BudgetStop")


class BatchJudge:
    def __init__(self, judge, batch_size: int = 20, max_splits: int = 3, workers: int = 1):
        if batch_size < 1 or workers < 1:
            raise ValueError("batch_size and workers must be at least 1")
        self.judge, self.batch_size, self.max_splits, self.workers = judge, batch_size, max_splits, workers
        self._mu = threading.Lock()
        self.stats = {"logical_batches": 0, "requests": 0, "api_requests": 0, "cache_hits": 0, "items": 0, "items_judged": 0,
                      "items_unresolved": 0, "repairs": 0, "splits": 0, "invalid_answers": 0, "input_tokens": 0,
                      "output_tokens": 0, "usd": 0.0, "retries": 0, "latency_ms": []}

    def check(self, task: Task, ids: list[str], ans) -> tuple[list[str], dict]:
        """(errors, valid rows by id). Valid rows are the ones whose id is expected, unique and whose values are legal."""
        rows = ans.get(task.rows_key) if isinstance(ans, dict) else None
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            return [f"{task.rows_key} must be a list of objects"], {}
        errors, good, seen, dup = [], {}, set(), set()
        for r in rows:
            i = r.get(task.id_key)
            if not isinstance(i, str):
                errors.append(f"every row needs a string {task.id_key}")
            elif i not in ids:
                errors.append(f"unknown id {i}")
            elif i in seen:
                dup.add(i)
            else:
                seen.add(i)
                bad = task.check_row(r)
                if bad:
                    errors.append(f"{i}: {bad}")
                else:
                    good[i] = r
        errors += [f"duplicate id {i}" for i in sorted(dup)]
        for i in dup:
            good.pop(i, None)                    # an id answered twice is ambiguous: neither answer is kept
        missing = [i for i in ids if i not in seen]
        return errors + ([f"missing ids: {', '.join(missing)}"] if missing else []), good

    def _ask(self, task: Task, items: list[dict], errors: list[str]):
        with self._mu:
            self.stats["requests"] += 1
        j = self.judge
        ans = j.ask(task.system, task.render(items, errors), task.schema)
        cap = getattr(j, "m", {}).get("max_output_tokens", 0)
        truncated = ans is None and cap and j.last["output_tokens"] >= 0.95 * cap
        return ans, bool(truncated)

    def _bump(self, key: str, n: int = 1) -> None:
        with self._mu:
            self.stats[key] += n

    def _chunk(self, task: Task, items: list[dict], res: Result, depth: int, leaf: list[int]) -> None:
        ids = [task.item_id(x) for x in items]
        errors, rows = [], {}
        leaf[0] += 1
        mine = leaf[0]                                       # rows answered in one request share `_request` (labels are local to it)
        for attempt in range(2):
            try:
                ans, truncated = self._ask(task, items, errors)
            except Exception as e:                                     # noqa: BLE001
                if not _split_error(e):
                    raise
                ans, truncated = None, True
            if truncated:
                if len(items) > 1 and depth < self.max_splits:
                    self._bump("splits")
                    h = len(items) // 2
                    self._chunk(task, items[:h], res, depth + 1, leaf)
                    self._chunk(task, items[h:], res, depth + 1, leaf)
                else:
                    res.unresolved |= {i: "context or output limit" for i in ids}
                return
            errors, rows = self.check(task, ids, ans) if ans is not None else (["the answer is not a JSON object"], {})
            if not errors:
                break
            self._bump("invalid_answers")
            self._bump("repairs", attempt == 0)
        res.answers |= {i: {**r, "_request": mine} for i, r in rows.items()}
        res.unresolved |= {i: "; ".join(errors)[:300] for i in ids if i not in rows}

    def run(self, task: Task, items: list[dict]) -> Result:
        """Chunks are asked in parallel when workers > 1; answers, request scopes and statistics are assembled in chunk order,
        so the result does not depend on which request finishes first."""
        ids = [task.item_id(x) for x in items]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate item ids")
        j, before, n_lat = self.judge, dict(self.judge.stats), len(self.judge.stats["latency_ms"])
        chunks = [items[s:s + self.batch_size] for s in range(0, len(items), self.batch_size)]
        self.stats["logical_batches"] += len(chunks)

        def one(k: int) -> Result:
            part = Result()
            self._chunk(task, chunks[k], part, 0, [k * 1000])
            return part

        try:
            if self.workers > 1 and len(chunks) > 1:
                with ThreadPoolExecutor(self.workers) as pool:
                    futures = [pool.submit(one, k) for k in range(len(chunks))]
                    try:
                        parts = [f.result() for f in futures]
                    except BaseException:
                        for f in futures:
                            f.cancel()
                        raise
            else:
                parts = [one(k) for k in range(len(chunks))]
        finally:                                             # what this run spent, also when it stops on the budget or an error
            for key, own in (("calls", "api_requests"), ("cached", "cache_hits"), ("input_tokens", "input_tokens"),
                             ("output_tokens", "output_tokens"), ("usd", "usd"), ("retries", "retries")):
                self.stats[own] += j.stats.get(key, 0) - before.get(key, 0)
            self.stats["latency_ms"] += j.stats["latency_ms"][n_lat:]
        res = Result()
        for part in parts:
            res.answers |= part.answers
            res.unresolved |= part.unresolved
        self.stats["items"] += len(items)
        self.stats["items_judged"] = len(res.answers)
        self.stats["items_unresolved"] = len(res.unresolved)
        return res
