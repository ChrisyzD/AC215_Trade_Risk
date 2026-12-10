"""Model calls for event extraction: a Gemini client (google-genai structured output, as rag-baseline's generate.py;
the Gemini API or Vertex AI),
its retry rule, a response cache, and token cost.

google-genai (a main dependency, as for layer 3) is imported only by GeminiClient, so everything else (and the tests)
runs without a model SDK call.

Cache: responses/<key>.json per request, where the key hashes everything sent (provider, model, generation settings,
system instruction, prompt, response schema). Only answered requests are cached, valid or not (validation runs on
the cached text again); exceptions are not, so a failed request is asked again by the next run.
"""

import contextlib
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
    return any(s in text for s in ("connect", "timeout", "timed out", "transport", "temporarily"))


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

    def __init__(self, api_key: str | None = None, vertex: dict | None = None, timeout_s: float | None = None):
        from google import genai  # the SDK, only for live runs
        from google.genai import types

        self.types = types
        # the SDK has no request timeout of its own: without one a stalled connection blocks the run for good
        kw = {k: v for k, v in (("base_url", (vertex or {}).get("base_url")),
                                ("timeout", int(timeout_s * 1000) if timeout_s else None)) if v}   # timeout in ms
        opts = types.HttpOptions(**kw) if kw else None
        self.client = genai.Client(vertexai=True, project=vertex["project"], location=vertex["location"],
                                   http_options=opts) if vertex else genai.Client(api_key=api_key, http_options=opts)
        self.endpoint = str(self.client._api_client._http_options.base_url)     # the host requests actually go to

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
            "endpoint": self.endpoint,
            "text": resp.text,
            "model_version": getattr(resp, "model_version", "") or "",
            "finish_reason": str(getattr(getattr(cand, "finish_reason", None), "name", "") or ""),
            "traffic_type": str(getattr(getattr(u, "traffic_type", None), "name", "") or ""),
            "usage": {"prompt_tokens": getattr(u, "prompt_token_count", None),
                      "output_tokens": getattr(u, "candidates_token_count", None),
                      "thinking_tokens": getattr(u, "thoughts_token_count", None),
                      "cached_tokens": getattr(u, "cached_content_token_count", None),
                      "total_tokens": getattr(u, "total_token_count", None)} if u else None,
        }


class StatusError(Exception):
    """An HTTP error of OpenAPIClient, with its status code (retryable() and the ledger's billing rule read it)."""

    def __init__(self, code: int, message: str):
        super().__init__(f"{code} {message}")
        self.code = code


class OpenAPIClient:
    """A Vertex Model Garden partner model (config.FALLBACK_MODELS) through Vertex's OpenAI-compatible endpoint, with
    application default credentials; the transport of event_identity's VertexOpenAPI. Same generate() contract as
    GeminiClient: the schema is the pydantic class, sent as a strict JSON schema. Requests are spaced at least
    min_interval_s apart (the model's per-minute quota)."""

    def __init__(self, project: str, location: str, min_interval_s: float = 0.0, timeout_s: float = 600.0):
        import google.auth
        import google.auth.transport.requests
        import httpx

        self._creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        self._req, self._mu = google.auth.transport.requests.Request(), threading.Lock()
        self.http = httpx.Client(timeout=timeout_s)
        self.endpoint = (f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/endpoints/"
                         "openapi/chat/completions")
        self.min_interval_s, self._last = min_interval_s, 0.0

    def generate(self, system: str, prompt: str, schema, settings: dict) -> dict:
        payload = {"model": settings["model"], "max_tokens": settings["max_output_tokens"], "seed": settings["seed"],
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                   "response_format": {"type": "json_schema", "json_schema": {
                       "name": "answer", "strict": True, "schema": schema.model_json_schema()}}}
        if settings.get("reasoning_effort"):
            payload["reasoning_effort"] = settings["reasoning_effort"]
        with self._mu:
            if not self._creds.valid:
                self._creds.refresh(self._req)
            wait = self._last + self.min_interval_s - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            token = self._creds.token
        r = self.http.post(self.endpoint, json=payload, headers={"Authorization": f"Bearer {token}"})
        if r.status_code != 200:
            raise StatusError(r.status_code, r.text[:300])
        d = r.json()
        ch = (d.get("choices") or [{}])[0]
        u = d.get("usage") or {}
        think = (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        return {"endpoint": self.endpoint, "text": (ch.get("message") or {}).get("content") or "",
                "model_version": d.get("model") or "", "response_id": d.get("id"),
                "finish_reason": {"stop": "STOP", "length": "MAX_TOKENS", "content_filter": "SAFETY"}.get(
                    ch.get("finish_reason"), ch.get("finish_reason") or ""),
                "usage": {"prompt_tokens": u.get("prompt_tokens"),
                          "output_tokens": (u.get("completion_tokens") or 0),   # xAI reports reasoning apart
                          "thinking_tokens": think, "total_tokens": u.get("total_tokens")} if u else None}


# ---------------------------------------------------------------- cumulative spend (several runs, one budget)
# The row format and billing rule of the Milestone 3 full-LLM clustering ledger (milestone3 branch, commit 2417367).
NOT_BILLED = frozenset({400, 401, 402, 403, 404, 413, 422, 429})   # 402: billing / prepaid credits exhausted


class BudgetStop(Exception):
    """A request not sent: the ledger's spend plus its worst case would pass the cap. Not retried."""
    code = 402


class Spend:
    """Append-only spend ledger shared by the runs (and processes) of one campaign. Its total is the sum of every row's
    usd. Guarded writes a reservation (the attempt's worst case) before sending and a settlement (actual minus worst
    case) after, both under an exclusive lock on <ledger>.lock, so parallel workers never pass the cap together and an
    attempt cut off mid-flight stays charged at its worst case."""

    def __init__(self, path: Path):
        self.path = Path(path)

    @contextlib.contextmanager
    def locked(self):
        import fcntl

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(f"{self.path}.lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                yield self
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)

    def rows(self) -> list[dict]:
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()] if self.path.exists() else []

    def total(self) -> float:
        return round(sum(r["usd"] for r in self.rows()), 6)

    def add(self, row: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())


class Guarded:
    """A client whose every HTTP attempt is checked against, and written to, a Spend ledger: sent only if the ledger
    total plus the attempt's worst case (worst(system, prompt, schema)) stays within cap; an answer is charged from its
    usage at price p, a failure at 0 when the status is never billed, else at the worst case."""

    def __init__(self, inner, spend: Spend, cap: float, p: dict, worst, run_id: str):
        self.inner, self.spend, self.cap, self.p, self.worst, self.run_id = inner, spend, cap, p, worst, run_id

    def generate(self, system: str, prompt: str, schema, settings: dict) -> dict:
        worst = round(self.worst(system, prompt, schema), 6)
        base = {"run_id": self.run_id, "attempt_id": f"{os.getpid()}-{threading.get_ident()}-{time.monotonic_ns()}",
                "endpoint": getattr(self.inner, "endpoint", None), "worst_case_usd": worst, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}
        with self.spend.locked():                       # check and reserve as one step across processes
            spent = self.spend.total()
            if spent + worst > self.cap + 1e-9:
                raise BudgetStop(f"402 not sent: ledger {spent} USD + worst case {worst} > cap {self.cap}")
            self.spend.add(base | {"at": _now(), "outcome": "reserved", "usd": worst})
        try:
            r = self.inner.generate(system, prompt, schema, settings)
        except Exception as e:
            code = _status_code(e)
            charged = 0.0 if code in NOT_BILLED else worst
            with self.spend.locked():
                self.spend.add(base | {"at": _now(), "outcome": "error", "code": code, "charged_usd": charged,
                                       "usd": round(charged - worst, 6), "error": f"{type(e).__name__}: {e}"[:300],
                                       "basis": "not_billed" if charged == 0 else "unknown_outcome_worst_case"})
            raise
        c = cost(r.get("usage"), self.p)
        charged, basis = (worst, "usage_missing_worst_case") if c is None else (c, "usage")
        with self.spend.locked():
            self.spend.add(base | {"at": _now(), "outcome": "answered", "charged_usd": charged,
                                   "usd": round(charged - worst, 6), "basis": basis, "usage": r.get("usage")})
        return r


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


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
            if isinstance(e, BudgetStop) or not retryable(e) or attempt == settings["api_attempts"]:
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
