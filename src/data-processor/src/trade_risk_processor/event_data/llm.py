"""Model calls for event extraction: a Gemini client (google-genai structured output, as rag-baseline's generate.py;
the Gemini API or Vertex AI),
its retry rule, a response cache, and token cost.

google-genai is imported only by GeminiClient, so everything else (and the tests) runs without it. It is not a
dependency of this project: its tenacity<9.2 pin would downgrade typesafe-sdk's tenacity in the pipeline image.

Cache: responses/<key>.json per request, where the key hashes everything sent (provider, model, generation settings,
system instruction, prompt, response schema). Only answered requests are cached, valid or not (validation runs on
the cached text again); exceptions are not, so a failed request is asked again by the next run.
"""

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

# rag-baseline generate.py: 429 and 5xx clear on their own; 402 (billing) and the 4xx below never do
RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})


def _status_code(e: Exception) -> int | None:
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code
    head = f"{e}".lstrip()[:3]
    return int(head) if head.isdigit() else None


def retryable(e: Exception) -> bool:
    code = _status_code(e)
    if code is not None:
        return code in RETRY_STATUS
    text = f"{type(e).__name__} {e}".lower()
    return any(s in text for s in ("connect", "read timeout", "transport", "temporarily"))


def request_key(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Cache:
    def __init__(self, root: Path):
        self.root = Path(root) / "responses"

    def get(self, key: str) -> dict | None:
        p = self.root / f"{key}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def put(self, key: str, rec: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        p = self.root / f"{key}.json"
        tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
        os.replace(tmp, p)


def price(model: str, day: str, pricing: dict) -> dict | None:
    """The {input, output} USD per 1M tokens of the model on that day (YYYY-MM-DD), or None if unknown."""
    rows = [r for r in pricing.get(model, []) if r["from"] <= day]
    return max(rows, key=lambda r: r["from"]) if rows else None


def cost(usage: dict | None, p: dict | None) -> float | None:
    """USD of one response: prompt tokens at the input price, answer and thinking tokens at the output price."""
    if not usage or p is None:
        return None
    out = (usage.get("output_tokens") or 0) + (usage.get("thinking_tokens") or 0)
    return round(((usage.get("prompt_tokens") or 0) * p["input"] + out * p["output"]) / 1e6, 6)


class GeminiClient:
    """generate(system, prompt, schema, settings) -> {text, usage, model_version, finish_reason}. One HTTP request;
    retries are the caller's (ask). Gemini API with an api_key, or Vertex AI (vertex={project, location}) with
    application default credentials."""

    def __init__(self, api_key: str | None = None, vertex: dict | None = None):
        from google import genai  # the SDK, only for live runs
        from google.genai import types

        self.types = types
        self.client = genai.Client(vertexai=True, project=vertex["project"], location=vertex["location"]) if vertex \
            else genai.Client(api_key=api_key)

    def generate(self, system: str, prompt: str, schema, settings: dict) -> dict:
        t = self.types
        thinking = t.ThinkingConfig(thinking_level=settings["thinking_level"]) if settings.get("thinking_level") \
            else None
        resp = self.client.models.generate_content(
            model=settings["model"], contents=prompt,
            config=t.GenerateContentConfig(
                system_instruction=system, response_mime_type="application/json", response_schema=schema,
                seed=settings["seed"],
                max_output_tokens=settings["max_output_tokens"], thinking_config=thinking))
        u = getattr(resp, "usage_metadata", None)
        cand = (getattr(resp, "candidates", None) or [None])[0]
        return {
            "text": resp.text,
            "model_version": getattr(resp, "model_version", "") or "",
            "finish_reason": str(getattr(getattr(cand, "finish_reason", None), "name", "") or ""),
            "usage": {"prompt_tokens": getattr(u, "prompt_token_count", None),
                      "output_tokens": getattr(u, "candidates_token_count", None),
                      "thinking_tokens": getattr(u, "thoughts_token_count", None),
                      "cached_tokens": getattr(u, "cached_content_token_count", None),
                      "total_tokens": getattr(u, "total_token_count", None)} if u else None,
        }


def ask(client, request: dict, schema, cache: Cache, settings: dict, sleep=time.sleep) -> tuple[dict, bool]:
    """The response to one request, from the cache or from the model with bounded retries; (record, from_cache).
    Raises the last exception when the model cannot answer (not cached)."""
    key = request_key(request)
    hit = cache.get(key)
    if hit is not None:
        return hit, True
    if client is None:
        raise RuntimeError("not in the cache and no client (dry run or offline)")
    for attempt in range(1, settings["api_attempts"] + 1):
        started = time.monotonic()
        try:
            r = client.generate(request["system"], request["prompt"], schema, request["settings"])
        except Exception as e:
            if not retryable(e) or attempt == settings["api_attempts"]:
                raise
            delay = settings["backoff_s"] * 2 ** (attempt - 1)
            log.warning("model call failed (%s), retry %d/%d in %.0fs", type(e).__name__, attempt,
                        settings["api_attempts"] - 1, delay)
            sleep(delay)
            continue
        rec = r | {"key": key, "attempts": attempt, "latency_ms": round((time.monotonic() - started) * 1000),
                   "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        cache.put(key, rec)
        return rec, False
    raise RuntimeError("unreachable")
