"""One Jev call per article (all questions of a set at once), cached on disk so re-scoring is free.

Cache: experiments/cache/<set>-<fingerprint>.jsonl, one line per article: {"key", "answers", "tokens", "model"}.
The key hashes the exact state sent, so changing INPUTS or the gold text never reuses answers. Failed calls are not
cached and are retried on the next run.

The model is pinned (MODEL), not the SDK's default alias `jev-latest`, whose answers change when the alias moves.
Every cache written before the pin (2026-10-25 to 2026-10-30) was made under `jev-latest`, which `GET /v1/models`
dates to 2026-10-22 and the TypeSafe docs resolve to jev-1.14.0: that is LEGACY_MODEL, and `questions.fingerprint`
leaves the model out of the fingerprint for exactly that version so those caches stay valid. Any other version gets
its own fingerprint, and a response from a model other than the one asked for is an error, never cached.

The lab and the evaluations keep one cache file per fingerprint, so the key alone is enough there. The processor's
layer 2 also passes an `identity` (question set, fingerprint, model): each new line then records it, and a line read
back is reused only when it carries the same fingerprint and model (`compatible`). Lines written without an identity
never match one, so an answer whose questions or model cannot be shown is asked again, not reused.
"""

import asyncio
import hashlib
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

Call = Callable[[dict, dict], Awaitable[tuple]]  # (state, questions) -> (answers, tokens[, model])

MODEL = "jev-1.14.0"         # the version every call asks for (TypeSafe docs: jev-latest -> jev-1.14.0 since 2026-10-22)
LEGACY_MODEL = "jev-1.14.0"  # the version behind the caches made under `jev-latest` before the pin; see the docstring


def key(state: dict) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def compatible(rec: dict, identity: dict | None) -> bool:
    """Whether a cache line can be reused: it holds answers and, when an identity is given, was written under that
    identity's fingerprint and answered by its model."""
    if "answers" not in rec:
        return False
    return identity is None or (rec.get("fingerprint") == identity["fingerprint"]
                                and rec.get("model") == identity["model"])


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
                r = await client.system_one(state=s, questions=questions, model=MODEL)
                if r.model != MODEL:
                    raise RuntimeError(f"asked for model {MODEL}, the answer came from {r.model}")
                tokens = (r.usage.input_tokens or 0) + (r.usage.output_tokens or 0) if r.usage else 0
                return {k: _plain(v) for k, v in r.answers.items()}, tokens, r.model
        return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


async def _fake_calls(states, questions, concurrency, call: Call) -> list:
    sem = asyncio.Semaphore(concurrency)

    async def one(s):
        async with sem:
            return await call(s, questions)
    return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


def ask(states: list[dict], questions: dict, cache: Path, concurrency: int = 50, call: Call | None = None,
        identity: dict | None = None) -> dict:
    """Answers for every state, keyed by key(state). Returns {"answers": {key: answers}, "new_calls", "errors",
    "tokens"} where tokens counts only the calls made in this run. Each new line records the model that answered
    (a fake `call` may return (answers, tokens) only; its lines say "fake"). With an identity (question_set,
    fingerprint, model), new lines also record its question_set and fingerprint, and only compatible lines of the
    cache count as answered."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    done: dict[str, dict] = {}
    if cache.exists():
        for line in cache.read_text().splitlines():
            rec = json.loads(line)
            if compatible(rec, identity):
                done[rec["key"]] = rec["answers"]
    todo = {key(s): s for s in states if key(s) not in done}
    errors, tokens, seen = 0, 0, {}
    tag = {"question_set": identity["question_set"], "fingerprint": identity["fingerprint"]} if identity else {}
    if todo:
        keys, sts = list(todo), list(todo.values())
        runner = _fake_calls(sts, questions, concurrency, call) if call else _typesafe_calls(sts, questions, concurrency)
        results = asyncio.run(runner)
        with cache.open("a") as f:
            for k, r in zip(keys, results):
                if isinstance(r, Exception):
                    errors += 1
                    msg = f"{type(r).__name__}: {r}"[:300]
                    seen[msg] = seen.get(msg, 0) + 1
                    continue
                answers, n, *rest = r
                tokens += n
                done[k] = answers
                f.write(json.dumps({"key": k, "answers": answers, "tokens": n, "model": rest[0] if rest else "fake"}
                                   | tag, ensure_ascii=False) + "\n")
    for msg, n in sorted(seen.items(), key=lambda x: -x[1])[:3]:
        print(f"  {n:,} calls failed with {msg}", file=sys.stderr)
    return {"answers": done, "new_calls": len(todo), "errors": errors, "tokens": tokens}
