"""Gemini on Vertex AI: concurrent JSON calls with an append-only answer cache, so a rerun never pays twice.

A call is identified by its model (or tuned endpoint), its settings and its full input; its record keeps the answer,
the outcome (ok, invalid, blocked or failed), the token counts, the latency and the served model version.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

from trade_risk_tuning import config

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Target:
    """Where a call goes: a model id, or a tuned model's endpoint, with its location."""

    model: str
    location: str = config.LOCATION
    base_url: str | None = None
    thinking: str | None = None      # thinking level for models that take one; None leaves the default
    temperature: float = 0.0
    max_output_tokens: int = 1024


def key(target: Target, system: str, user: str, schema_name: str) -> str:
    spec = {"model": target.model, "thinking": target.thinking, "t": target.temperature,
            "max": target.max_output_tokens, "schema": schema_name, "system": system, "user": user}
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:24]


def read_cache(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("outcome") != "failed":   # transient failures are asked again
                    out[rec["key"]] = rec
    return out


def make_client(target: Target):
    from google import genai
    from google.genai import types

    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if path and not os.path.isfile(path):   # the .env.example placeholder would break ADC
        del os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
    if not config.GCP_PROJECT:
        raise SystemExit("set GOOGLE_CLOUD_PROJECT (Vertex AI with `gcloud auth application-default login`)")
    http = types.HttpOptions(timeout=int(config.TIMEOUT_S * 1000), base_url=target.base_url)
    return genai.Client(vertexai=True, project=config.GCP_PROJECT, location=target.location, http_options=http)


def _config(target: Target, system: str, schema):
    from google.genai import types

    off = [types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.OFF)
           for c in (types.HarmCategory.HARM_CATEGORY_HARASSMENT, types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                     types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                     types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT)]
    kw = {"system_instruction": system, "temperature": target.temperature,
          "max_output_tokens": target.max_output_tokens, "response_mime_type": "application/json",
          "response_schema": schema, "safety_settings": off}
    if target.thinking:
        kw["thinking_config"] = types.ThinkingConfig(thinking_level=target.thinking)
    return types.GenerateContentConfig(**kw)


def parse(text: str | None, schema):
    if not text:
        return None
    try:
        return schema.model_validate(json.loads(text)).model_dump()
    except Exception:  # noqa: BLE001 - any parse or validation error means no valid answer
        return None


async def _one(client, target: Target, system: str, user: str, schema, sem) -> dict:
    async with sem:
        last = ""
        for attempt in range(7):
            t0 = time.monotonic()
            try:
                resp = await client.aio.models.generate_content(
                    model=target.model, contents=user, config=_config(target, system, schema))
            except Exception as e:  # noqa: BLE001 - quota and server errors back off and retry
                msg = f"{type(e).__name__}: {e}"[:300]
                code = getattr(e, "code", None) or getattr(e, "status_code", None)
                if code in (400, 401, 403, 404):
                    return {"outcome": "failed", "error": msg, "fatal": True}
                last = msg
                await asyncio.sleep(min(60, 2 ** attempt * 2) * (0.5 + random.random()))   # jitter: no thundering herd
                continue
            u = resp.usage_metadata
            usage = {"in": getattr(u, "prompt_token_count", 0) or 0, "out": getattr(u, "candidates_token_count", 0) or 0,
                     "thought": getattr(u, "thoughts_token_count", 0) or 0}
            answer = parse(getattr(resp, "text", None), schema)
            blocked = not resp.candidates
            return {"outcome": "ok" if answer else ("blocked" if blocked else "invalid"), "answer": answer,
                    "raw": None if answer else (getattr(resp, "text", None) or "")[:500], "usage": usage,
                    "latency_s": round(time.monotonic() - t0, 3), "model_version": getattr(resp, "model_version", None)}
        return {"outcome": "failed", "error": f"retries exhausted; last: {last}"}


async def _run(target, items, schema, cache_path: Path, have: dict, concurrency: int, client=None) -> dict:
    client = client or make_client(target)
    sem = asyncio.Semaphore(concurrency)
    todo = [it for it in items if it[0] not in have]
    out = dict(have)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    done = 0
    with cache_path.open("a") as fh:
        for chunk in range(0, len(todo), 200):
            batch = todo[chunk:chunk + 200]
            recs = await asyncio.gather(*(_one(client, target, s, u, schema, sem) for _, s, u in batch))
            for (k, _, _), rec in zip(batch, recs):
                if rec.get("fatal"):
                    raise SystemExit(f"Gemini refused the request ({rec['error']}); check the model id and access")
                rec = {"key": k, "model": target.model, **rec}
                fh.write(json.dumps(rec) + "\n")
                out[k] = rec
            fh.flush()
            done += len(batch)
            log.info("%s: %d of %d new calls done", target.model, done, len(todo))
    return out


def ask(target: Target, items: list[tuple[str, str, str]], schema, cache_path: Path,
        concurrency: int = config.CONCURRENCY, client=None) -> dict[str, dict]:
    """items: (key, system, user). Returns every key's record, from the cache when it has one."""
    have = {k: v for k, v in read_cache(cache_path).items() if k in {i[0] for i in items}}
    log.info("%s: %d calls, %d cached", target.model, len(items), len(have))
    return asyncio.run(_run(target, items, schema, cache_path, have, concurrency, client))


def cost(records, model: str) -> dict:
    t_in = sum(r.get("usage", {}).get("in", 0) for r in records)
    t_out = sum(r.get("usage", {}).get("out", 0) + r.get("usage", {}).get("thought", 0) for r in records)
    p = config.PRICES.get(model)
    return {"tokens_in": t_in, "tokens_out": t_out, "usd": round((t_in * p[0] + t_out * p[1]) / 1e6, 2) if p else None}
