"""Gemini calls for layer 3: one call per article, every answer cached on disk.

Client: Vertex AI on GOOGLE_CLOUD_PROJECT (location GOOGLE_CLOUD_LOCATION, default global) with Application Default
Credentials whose quota project is set to that project (local user credentials have none, and Vertex refuses some
calls without one); the Gemini API key (GEMINI_API_KEY) when no project is set or no credentials are found. The
backend is chosen once per run and recorded on every answer.

Each call: the prompt's system instruction, the article rendered as user content, temperature, thinking level and
output cap from layer3.settings(), a JSON answer constrained by the prompt's Answer schema, no tools, safety filters
off (news of attacks on ships must not be blocked), and the returned model_version and token counts (prompt, cached,
output, thoughts) recorded.

Outcomes. ok: an answer that validates. blocked: the API refused the prompt or the answer (safety, recitation,
prohibited content). invalid: an answer cut off at the output cap, or one that does not validate, after asking once
more. All three are cached and never asked again: asking cannot change a deterministic outcome. A transient failure
(429, 5xx, a timeout) is retried with backoff and jitter, up to LLM_CALL_ATTEMPTS times; if it still fails it is not
cached, and the caller asks again in its next pass. A request the API rejects as such (400, 401, 403, 404) is Fatal:
the caller stops the day at once.

Cache lines (JSONL, one per answer): key, outcome, answer, raw (the text of an invalid answer), finish_reason, usage,
model, model_version, backend, prompt, fingerprint, answered_at. A line is reused only under the same fingerprint and
model (compatible).
"""

import asyncio
import json
import logging
import os
import random
import sys
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path

from trade_risk_processor import config, layer3

log = logging.getLogger(__name__)

Call = Callable[[dict], Awaitable[dict]]   # state -> {"outcome", "answer", "finish_reason", "model_version", "usage"}
RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})
FATAL_STATUS = frozenset({400, 401, 402, 403, 404, 422})   # 402: billing, which waiting does not fix
BLOCKED = frozenset({"SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"})
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


class Fatal(Exception):
    """A request the API rejects as such (bad request, credentials, permission, unknown model): retrying cannot help."""


def status_code(e: Exception) -> int | None:
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code
    head = f"{e}".lstrip()[:3]
    return int(head) if head.isdigit() else None


def fatal(e: Exception) -> bool:
    return isinstance(e, Fatal) or status_code(e) in FATAL_STATUS


def retryable(e: Exception) -> bool:
    code = status_code(e)
    if code is not None:
        return code in RETRY_STATUS
    text = f"{type(e).__name__} {e}".lower()
    return any(s in text for s in ("timeout", "timed out", "connect", "transport", "temporarily", "reset by peer"))


def compatible(rec: dict, identity: dict) -> bool:
    """Whether a cache line can be reused: an outcome, written under this fingerprint and answered by this model."""
    return "outcome" in rec and rec.get("fingerprint") == identity["fingerprint"] and rec.get("model") == identity["model"]


def read(paths: list[Path], keys: set[str], identity: dict) -> tuple[dict, int]:
    """Cache records of these keys from these files, and how many lines of another identity were skipped. A line that
    cannot be read (a write cut short) is skipped; its article is asked again."""
    out, skipped = {}, 0
    for p in paths:
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    log.warning("%s: an unreadable cache line is skipped", p)
                    continue
                if rec.get("key") not in keys:
                    continue
                if compatible(rec, identity):
                    out[rec["key"]] = rec
                else:
                    skipped += 1
    return out, skipped


# --- the client ------------------------------------------------------------------------------------------------------

def make_client():
    """(client, backend): Vertex AI with ADC on GCP_PROJECT, else the Gemini API key; SystemExit when neither works."""
    from google import genai
    from google.genai import types

    http = types.HttpOptions(timeout=int(config.LLM_TIMEOUT_S * 1000))
    if config.GCP_PROJECT:
        import google.auth
        from google.auth.exceptions import DefaultCredentialsError

        path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        if path and not os.path.isfile(path):     # the .env.example placeholder would break ADC
            log.warning("GOOGLE_APPLICATION_CREDENTIALS points to a missing file (%s); it is ignored", path)
            del os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
        try:
            creds, _ = google.auth.default(scopes=SCOPES, quota_project_id=config.GCP_PROJECT)
            return genai.Client(vertexai=True, project=config.GCP_PROJECT, location=config.GCP_LOCATION,
                                credentials=creds, http_options=http), "vertex"
        except DefaultCredentialsError as e:
            if not config.GEMINI_API_KEY:
                raise SystemExit(f"GOOGLE_CLOUD_PROJECT is {config.GCP_PROJECT}, but no Application Default "
                                 f"Credentials were found ({e}): run `gcloud auth application-default login`, or set "
                                 "GEMINI_API_KEY") from e
            log.warning("no Application Default Credentials (%s); using GEMINI_API_KEY", e)
    if config.GEMINI_API_KEY:
        return genai.Client(vertexai=False, api_key=config.GEMINI_API_KEY, http_options=http), "gemini_api"
    raise SystemExit("layer 3 calls Gemini: set GOOGLE_CLOUD_PROJECT (Vertex AI, after `gcloud auth "
                     "application-default login`) or GEMINI_API_KEY, in the shell or the repo .env")


def generate_config(prompt, s: dict | None = None, cached: str | None = None):
    """The call's configuration. With `cached` (an explicit cache holding the prompt's system instruction), the
    instruction is referenced instead of sent: the model reads the same text either way."""
    from google.genai import types

    s = s or layer3.settings()
    off = [types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.OFF)
           for c in (types.HarmCategory.HARM_CATEGORY_HARASSMENT, types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                     types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                     types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT)]
    instruction = {"cached_content": cached} if cached else {"system_instruction": prompt.INSTRUCTIONS}
    return types.GenerateContentConfig(**instruction, temperature=s["temperature"],
                                       max_output_tokens=s["max_output_tokens"],
                                       response_mime_type="application/json", response_schema=prompt.Answer,
                                       thinking_config=types.ThinkingConfig(thinking_level=s["thinking"]),
                                       safety_settings=off)


async def create_cache(client, prompt, model: str) -> str | None:
    """An explicit cache of the prompt's system instruction for this model, or None when it cannot be made (too short
    for the model's minimum, not offered for the model or location, a quota): the calls then send the instruction."""
    from google.genai import types

    try:
        c = await client.aio.caches.create(model=model, config=types.CreateCachedContentConfig(
            system_instruction=prompt.INSTRUCTIONS, ttl=f"{int(config.LLM_CACHE_TTL_S)}s",
            display_name=f"trade-risk-layer3-{prompt.NAME}"))
        return c.name
    except Exception as e:
        log.warning("no explicit cache for %s (%s); the calls send the instruction instead", model, f"{e}"[:300])
        return None


async def delete_cache(client, name: str | None) -> None:
    if not name:
        return
    try:
        await client.aio.caches.delete(name=name)
    except Exception as e:   # it expires after LLM_CACHE_TTL_S anyway
        log.warning("explicit cache %s not deleted (%s); it expires on its own", name, f"{e}"[:200])


def usage(resp) -> dict:
    u = getattr(resp, "usage_metadata", None)
    get = lambda k: int(getattr(u, k, None) or 0) if u else 0   # noqa: E731
    return {"prompt": get("prompt_token_count"), "cached": get("cached_content_token_count"),
            "output": get("candidates_token_count"), "thoughts": get("thoughts_token_count")}


def _value(x) -> str:
    return str(getattr(x, "value", x) or "")


def outcome(resp, prompt) -> tuple[str, dict | None, str, str | None]:
    """(outcome, answer, finish_reason, raw text): ok, blocked or invalid, from one response."""
    fb = getattr(resp, "prompt_feedback", None)
    if fb is not None and getattr(fb, "block_reason", None):
        return "blocked", None, f"prompt {_value(fb.block_reason)}", None
    if not getattr(resp, "candidates", None):
        return "blocked", None, "no candidates", None
    reason = _value(resp.candidates[0].finish_reason)
    if reason in BLOCKED:
        return "blocked", None, reason, None
    parts = getattr(resp.candidates[0].content, "parts", None) or []
    raw = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
    if reason == "MAX_TOKENS":
        return "invalid", None, reason, raw
    try:
        answer = prompt.Answer.model_validate_json(raw).model_dump(mode="json")
    except Exception as e:
        return "invalid", None, f"{reason} {type(e).__name__}".strip(), raw
    p = layer3.problem(answer)
    if p:
        return "invalid", answer, f"{reason} {p}".strip(), raw
    return "ok", answer, reason, None


async def _one(client, cfg, model: str, prompt, st: dict, sem) -> dict:
    """One article: retries transient errors; an invalid answer is asked once more. Usage sums every attempt."""
    async with sem:
        total, invalid = layer3.zero_usage(), False
        for attempt in range(1, config.LLM_CALL_ATTEMPTS + 1):
            try:
                resp = await client.aio.models.generate_content(model=model, contents=prompt.render(st), config=cfg)
            except Exception as e:
                if fatal(e):
                    raise Fatal(f"{status_code(e)} {e}"[:500]) from e
                if not retryable(e) or attempt == config.LLM_CALL_ATTEMPTS:
                    raise
                await asyncio.sleep(min(60.0, 2.0 ** attempt) * (0.5 + random.random()))
                continue
            oc, answer, reason, raw = outcome(resp, prompt)
            total = layer3.add_usage(total, usage(resp))
            if oc == "invalid" and not invalid:
                invalid = True
                continue
            return {"outcome": oc, "answer": answer, "finish_reason": reason, "raw": raw,
                    "model_version": getattr(resp, "model_version", None) or "unknown", "usage": total}
        raise RuntimeError("retries exhausted")


async def _gemini_calls(states: list[dict], concurrency: int, prompt=None, s: dict | None = None) -> list:
    """Real calls with the prompt and settings given (the processor's own by default: layer3.PROMPT and settings).
    With LLM_EXPLICIT_CACHE, the system instruction is cached for the chunk and the cache deleted after it."""
    client, backend = make_client()   # keep the reference: the SDK closes its HTTP client when it is collected
    prompt, s = prompt or layer3.PROMPT, s or layer3.settings()
    cached = await create_cache(client, prompt, s["model"]) if config.LLM_EXPLICIT_CACHE and states else None
    try:
        cfg = generate_config(prompt, s, cached)
        sem = asyncio.Semaphore(concurrency)
        out = await asyncio.gather(*(_one(client, cfg, s["model"], prompt, st, sem) for st in states),
                                   return_exceptions=True)
    finally:
        await delete_cache(client, cached)
        await close(client)
    return [r if isinstance(r, BaseException) else r | {"backend": backend, "explicit_cache": bool(cached)}
            for r in out]


async def close(client) -> None:
    """Close the SDK's async HTTP client while the event loop still runs. Left to garbage collection, the SDK schedules
    the close as a task that runs after asyncio.run has closed the loop, and logs "Event loop is closed"."""
    aclose = getattr(getattr(client, "aio", None), "aclose", None)
    if aclose is None:
        return
    try:
        await aclose()
    except Exception as e:
        log.warning("closing the Gemini client failed (%s)", f"{e}"[:200])


async def _fake_calls(states: list[dict], concurrency: int, call: Call) -> list:
    sem = asyncio.Semaphore(concurrency)

    async def one(st):
        async with sem:
            return await call(st)
    return await asyncio.gather(*(one(st) for st in states), return_exceptions=True)


def ask(states: list[dict], cache: Path, identity: dict, concurrency: int, call: Call | None = None, prompt=None,
        s: dict | None = None) -> dict:
    """Ask Gemini (or a fake `call`) about these states and append every outcome to cache. Returns {"records": {key:
    line}, "new_calls", "errors", "usage" (summed over this chunk's answers), "fatal": the first Fatal message or None}.
    Transient failures are counted, not written. prompt and s: another prompt module and settings than the
    processor's (the evaluation compares them); identity must name the same."""
    keys = [layer3.key(st) for st in states]
    runner = _fake_calls(states, concurrency, call) if call else _gemini_calls(states, concurrency, prompt, s)
    results = asyncio.run(runner)
    cache.parent.mkdir(parents=True, exist_ok=True)
    records, errors, seen, first_fatal, used = {}, 0, {}, None, layer3.zero_usage()
    with cache.open("a", encoding="utf-8") as fh:
        for k, r in zip(keys, results):
            if isinstance(r, BaseException):
                errors += 1
                msg = f"{type(r).__name__}: {r}"[:300]
                seen[msg] = seen.get(msg, 0) + 1
                if fatal(r) and first_fatal is None:
                    first_fatal = msg
                continue
            line = {"key": k, "outcome": r["outcome"], "answer": r.get("answer"), "raw": r.get("raw"),
                    "finish_reason": r.get("finish_reason"), "usage": r.get("usage") or layer3.zero_usage(),
                    "model": identity["model"], "model_version": r.get("model_version") or "unknown",
                    "backend": r.get("backend", "fake"), "explicit_cache": r.get("explicit_cache", False),
                    "prompt": identity["prompt"],
                    "fingerprint": identity["fingerprint"],
                    "answered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
            records[k] = line
            used = layer3.add_usage(used, line["usage"])
        fh.flush()
        os.fsync(fh.fileno())
    for msg, n in sorted(seen.items(), key=lambda x: -x[1])[:3]:
        print(f"  {n:,} Gemini calls failed with {msg}", file=sys.stderr)
    return {"records": records, "new_calls": len(states), "errors": errors, "usage": used, "fatal": first_fatal}
