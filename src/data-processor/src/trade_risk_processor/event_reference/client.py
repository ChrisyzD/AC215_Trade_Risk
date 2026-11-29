"""Gemini 4 Argon on Vertex AI (google-genai, application default credentials), and the budgeted, cached call.

A request ("body") is a plain JSON-serialisable dict, so it hashes to the cache key and can be dumped for review:
  {"model", "system", "contents", "config": {response_mime_type, response_json_schema, thinking_level,
                                             max_output_tokens, seed}}
VertexGemini.create(body) turns it into one generate_content call and returns a normalised response:
  {"text" (answer parts, thought parts excluded), "finish_reason", "model_version", "response_id",
   "usage": {"prompt_tokens", "cached_tokens", "output_tokens", "thinking_tokens", "total_tokens"}}
The SDK's own retries are disabled (attempts=1): call() owns retries, and checks every attempt against the budget.
Credentials stay inside the SDK; nothing about them is logged, cached or written.
"""

import logging
import time

from trade_risk_processor.event_data import llm   # request_key and the response cache only
from trade_risk_processor.event_reference.budget import Budget, usage_cost, worst_case

log = logging.getLogger(__name__)

RETRY_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})
# Finish reasons a re-ask cannot fix: the same request would end the same way
TERMINAL = {"MAX_TOKENS": "truncated", "SAFETY": "blocked", "BLOCKLIST": "blocked", "PROHIBITED_CONTENT": "blocked",
            "SPII": "blocked"}


class HTTPStatusError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"{status} {message}")
        self.status = status


class UnknownOutcome(Exception):
    """The request may have been processed (timeout or connection loss after sending)."""


def _kind(e: Exception) -> str:
    n = type(e).__name__
    if n in ("ConnectError", "ConnectTimeout"):
        return "not_sent"
    if "Timeout" in n or n in ("RemoteProtocolError", "ReadError", "WriteError"):
        return "unknown"
    return "other"


class VertexGemini:
    def __init__(self, project: str, location: str, timeout_s: float):
        from google import genai
        from google.genai import types

        self.types = types
        self.client = genai.Client(vertexai=True, project=project, location=location,
                                   http_options=types.HttpOptions(timeout=int(timeout_s * 1000),
                                                                  retry_options=types.HttpRetryOptions(attempts=1)))

    def _config(self, body: dict):
        t, c = self.types, body["config"]
        return t.GenerateContentConfig(
            system_instruction=body["system"], response_mime_type=c["response_mime_type"],
            response_json_schema=c["response_json_schema"], max_output_tokens=c["max_output_tokens"],
            seed=c.get("seed"), thinking_config=t.ThinkingConfig(thinking_level=c["thinking_level"]))

    def create(self, body: dict) -> dict:
        from google.genai import errors
        try:
            resp = self.client.models.generate_content(model=body["model"], contents=body["contents"],
                                                       config=self._config(body))
        except errors.APIError as e:
            raise HTTPStatusError(int(e.code or 0), f"{e.status or ''} {str(e.message or '')[:300]}") from None
        except Exception as e:          # transport errors surface from httpx inside the SDK
            k = _kind(e)
            if k == "not_sent":
                raise HTTPStatusError(0, f"not sent: {type(e).__name__}") from None
            if k == "unknown":
                raise UnknownOutcome(type(e).__name__) from None
            raise
        return normalise(resp)

    def count_tokens(self, body: dict) -> int:
        """Input tokens of a request (CountTokens API: no charge, nothing generated)."""
        r = self.client.models.count_tokens(model=body["model"], contents=body["contents"],
                                            config=self.types.CountTokensConfig(system_instruction=body["system"]))
        return int(r.total_tokens)


def normalise(resp) -> dict:
    u = getattr(resp, "usage_metadata", None)
    cand = (getattr(resp, "candidates", None) or [None])[0]
    parts = getattr(getattr(cand, "content", None), "parts", None) or []
    text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
    fr = getattr(cand, "finish_reason", None)
    return {"text": text, "finish_reason": getattr(fr, "name", None) or (str(fr) if fr else None),
            "model_version": getattr(resp, "model_version", None), "response_id": getattr(resp, "response_id", None),
            "usage": {"prompt_tokens": getattr(u, "prompt_token_count", None),
                      "cached_tokens": getattr(u, "cached_content_token_count", None),
                      "output_tokens": getattr(u, "candidates_token_count", None),
                      "thinking_tokens": getattr(u, "thoughts_token_count", None),
                      "total_tokens": getattr(u, "total_token_count", None)} if u else None}


def response_text(resp: dict) -> str:
    return resp.get("text") or ""


def request_key(body: dict) -> str:
    """Cache key: provider and the whole request (model, system prompt, article or mentions, schema, settings)."""
    return llm.request_key({"provider": "vertex-gemini", "body": body})


def call_row(stage: str, item: str, rnd: int, rec: dict, errors: list[str], price: dict) -> dict:
    """One tables.CALLS row."""
    resp = rec.get("response") or {}
    u = resp.get("usage") or {}
    return {"stage": stage, "item": item, "round": rnd, "request_key": rec["key"], "status": rec["status"],
            "cached": bool(rec.get("cached")), "attempts": int(rec.get("attempts", 0)),
            "finish_reason": resp.get("finish_reason"), "model_version": resp.get("model_version"),
            "prompt_tokens": u.get("prompt_tokens"), "cached_tokens": u.get("cached_tokens"),
            "output_tokens": u.get("output_tokens"), "thinking_tokens": u.get("thinking_tokens"),
            "cost_usd": usage_cost(u, price) if u else None, "spent_this_run_usd": float(rec.get("usd", 0.0)),
            "errors": errors}


def call(client, body: dict, cache: llm.Cache, budget: Budget, price: dict, settings: dict, budget_cfg: dict,
         meta: dict, sleep=time.sleep) -> dict:
    """One request: from the cache (no spend), or sent with bounded retries, each attempt checked against the budget
    first and charged after. Returns {status: ok | budget_stopped | api_error | offline, response?, key, ...}."""
    key = request_key(body)
    hit = cache.get(key)
    if hit is not None:
        return {"status": "ok", "response": hit["response"], "key": key, "cached": True, "attempts": 0, "usd": 0.0}
    if client is None:
        return {"status": "offline", "key": key, "cached": False, "attempts": 0, "usd": 0.0}
    worst = worst_case(body, price, budget_cfg)
    spent, last = 0.0, None
    for attempt in range(1, settings["api_attempts"] + 1):
        if not budget.allows(worst):
            return {"status": "budget_stopped", "key": key, "cached": False, "attempts": attempt - 1, "usd": spent,
                    "error": f"worst case ${worst:.4f} does not fit: spent ${budget.spent():.4f} of "
                             f"${budget.limit:.2f}"}
        started = time.monotonic()
        try:
            resp = client.create(body)
        except HTTPStatusError as e:
            budget.charge(0.0, kind="http_error", status=e.status, key=key, attempt=attempt, **meta)
            last = f"http {e.status}"
            if e.status not in RETRY_STATUS and e.status != 0:
                return {"status": "api_error", "key": key, "cached": False, "attempts": attempt, "usd": spent,
                        "error": str(e)[:300]}
        except UnknownOutcome as e:
            budget.charge(worst, kind="worst_case_unknown_outcome", key=key, attempt=attempt, **meta)
            spent += worst
            last = f"unknown outcome {e}"
        else:
            usd = usage_cost(resp.get("usage"), price)
            budget.charge(usd, kind="observed", key=key, attempt=attempt, usage=resp.get("usage"),
                          finish_reason=resp.get("finish_reason"), **meta)
            spent += usd
            cache.put(key, {"response": resp, "key": key, "attempts": attempt,
                            "latency_ms": round((time.monotonic() - started) * 1000),
                            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            return {"status": "ok", "response": resp, "key": key, "cached": False, "attempts": attempt, "usd": spent}
        if attempt < settings["api_attempts"]:
            delay = settings["backoff_s"] * 2 ** (attempt - 1)
            log.warning("request failed (%s), retry %d/%d in %.0fs", last, attempt, settings["api_attempts"] - 1,
                        delay)
            sleep(delay)
    return {"status": "api_error", "key": key, "cached": False, "attempts": settings["api_attempts"], "usd": spent,
            "error": last}
