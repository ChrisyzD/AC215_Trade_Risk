"""One Jev call per article (all questions of a set at once), cached on disk so re-scoring is free.

Cache: experiments/cache/<set>-<fingerprint>.jsonl, one line per article: {"key", "answers", "tokens"} or
{"key", "error"}. The key hashes the exact state sent, so changing INPUTS or the gold text never reuses answers.
Failed calls are not cached and are retried on the next run.
"""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

Call = Callable[[dict, dict], Awaitable[tuple[dict, int]]]  # (state, questions) -> (answers, tokens)


def key(state: dict) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def _plain(answer) -> dict:
    a = getattr(answer, "root", answer)
    d = a.model_dump(mode="json")
    d.pop("type", None)
    d.pop("legend", None)
    return d


async def _typesafe_calls(states: list[dict], questions: dict, concurrency: int) -> list:
    import os

    from typesafe_sdk import AsyncTypeSafeClient  # only needed when something is not cached yet

    if not os.environ.get("TYPESAFE_API_KEY"):
        raise SystemExit(f"{len(states)} articles need Jev answers: set TYPESAFE_API_KEY (or put it in the repo .env)")
    sem = asyncio.Semaphore(concurrency)
    async with AsyncTypeSafeClient() as client:
        async def one(s):
            async with sem:
                r = await client.system_one(state=s, questions=questions)
                tokens = (r.usage.input_tokens or 0) + (r.usage.output_tokens or 0) if r.usage else 0
                return {k: _plain(v) for k, v in r.answers.items()}, tokens
        return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


async def _fake_calls(states, questions, concurrency, call: Call) -> list:
    sem = asyncio.Semaphore(concurrency)

    async def one(s):
        async with sem:
            return await call(s, questions)
    return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


def ask(states: list[dict], questions: dict, cache: Path, concurrency: int = 50, call: Call | None = None) -> dict:
    """Answers for every state, keyed by key(state). Returns {"answers": {key: answers}, "new_calls", "errors",
    "tokens"} where tokens counts only the calls made in this run."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    done: dict[str, dict] = {}
    if cache.exists():
        for line in cache.read_text().splitlines():
            rec = json.loads(line)
            if "answers" in rec:
                done[rec["key"]] = rec["answers"]
    todo = {key(s): s for s in states if key(s) not in done}
    errors, tokens = 0, 0
    if todo:
        keys, sts = list(todo), list(todo.values())
        runner = _fake_calls(sts, questions, concurrency, call) if call else _typesafe_calls(sts, questions, concurrency)
        results = asyncio.run(runner)
        with cache.open("a") as f:
            for k, r in zip(keys, results):
                if isinstance(r, Exception):
                    errors += 1
                    continue
                answers, n = r
                tokens += n
                done[k] = answers
                f.write(json.dumps({"key": k, "answers": answers, "tokens": n}, ensure_ascii=False) + "\n")
    return {"answers": done, "new_calls": len(todo), "errors": errors, "tokens": tokens}
