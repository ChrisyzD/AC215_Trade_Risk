"""The LLM behind the LLM and Hybrid methods: one Gemini call, cached under everything that can change the answer, with a hard
budget. Offline (no client) it only replays the cache and fails loudly on a miss."""

import hashlib
import json
import os
import threading
import time
from pathlib import Path

MODEL = {"model": "gemini-3.8-flash", "thinking_level": "LOW", "max_output_tokens": 8192, "seed": 215, "location": "global"}
PRICE = {"input": 1.50, "output": 7.50}              # USD per 1M, Vertex standard online (Cloud Billing Catalog, 2026-11-19)


DEEPSEEK = {"model": "deepseek-ai/deepseek-v4.1-flash-1017-maas", "provider": "vertex-openapi", "thinking_level": None,
            "reasoning_effort": "low", "location": "global", "price": {"input": 0.6, "output": 2.4}}
# USD per 1M: the ceiling the project's extractor uses for this model (unverified third-party listing, not billing); thinking is output


class CacheMiss(RuntimeError):
    pass


class BudgetStop(RuntimeError):
    pass


class Judge:
    def __init__(self, cache: Path, budget_usd: float = 0.0, client=None, model: dict | None = None, attempts: int = 5,
                 sleep=time.sleep):
        self.cache, self.budget, self.client, self.m = Path(cache), budget_usd, client, {**MODEL, **(model or {})}
        self.attempts, self.sleep, self.mu = attempts, sleep, threading.Lock()
        self._tl, self.reserved = threading.local(), 0.0      # `last` is per thread; `reserved` = worst case of requests in flight
        self.used: dict[str, float] = {}      # every distinct request this run needed -> its recorded cost (cache hits included)
        self.stats = {"calls": 0, "cached": 0, "retries": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0,
                      "latency_ms": [], "response_model_versions": {}}

    @property
    def last(self) -> dict:
        """The most recent ask of THIS thread (callers that must detect a truncated answer)."""
        return getattr(self._tl, "last", {"output_tokens": 0, "cached": False})

    def key(self, system: str, user: str, schema: dict) -> str:
        return hashlib.sha256(json.dumps([self.m, system, user, schema], sort_keys=True).encode()).hexdigest()

    def ask(self, system: str, user: str, schema: dict) -> dict | None:
        """The parsed answer, or None when the model's answer is not JSON (cached like any other)."""
        f = self.cache / f"{self.key(system, user, schema)}.json"
        if f.exists():
            hit = json.loads(f.read_text())
            with self.mu:
                self.stats["cached"] += 1
                self.used[f.stem] = float(hit.get("usd", 0.0))
                if version := hit.get("model_version"):
                    versions = self.stats["response_model_versions"]
                    versions[version] = versions.get(version, 0) + 1
            self._tl.last = {"output_tokens": int(hit.get("output_tokens", 0)), "cached": True}
            return self._parse(hit["text"])
        if self.client is None:
            raise CacheMiss(f.name)
        pr = self.m.get("price", PRICE)
        worst = (len(system + user) / 2.8 * pr["input"] + 2 * self.m["max_output_tokens"] * pr["output"]) / 1e6
        while True:
            with self.mu:
                if self.stats["usd"] + worst > self.budget:           # settled spend alone leaves no room: a real stop
                    raise BudgetStop(f"{self.stats['usd']:.3f} of {self.budget:.2f} used")
                if self.stats["usd"] + self.reserved + worst <= self.budget:
                    self.reserved += worst
                    break
            time.sleep(0.02)                                          # only requests in flight block it: wait for them to settle
        try:
            r, t = self._call(system, user, schema)
        finally:
            with self.mu:
                self.reserved -= worst
        return self._record(f, r, t)

    def _call(self, system, user, schema):
        for n in range(self.attempts):
            t = time.monotonic()
            try:
                return self.client(self.m, system, user, schema), t
            except Exception as e:
                if getattr(e, "code", None) not in (408, 429, 500, 502, 503, 504, None) or n == self.attempts - 1:
                    raise
                with self.mu:
                    self.stats["retries"] += 1      # a failed attempt that is tried again (not billed as a call)
                self.sleep(min(4 * 2 ** n, 60))

    def _record(self, f: Path, r: dict, t: float):
        pr = self.m.get("price", PRICE)
        usd = (r["input_tokens"] * pr["input"] + r["output_tokens"] * pr["output"]) / 1e6
        with self.mu:
            self.stats["calls"] += 1
            self.stats["usd"] += usd
            for k in ("input_tokens", "output_tokens"):
                self.stats[k] += r[k]
            self.stats["latency_ms"].append(round((time.monotonic() - t) * 1000))
            self.used[f.stem] = usd
            if version := r.get("model_version"):
                versions = self.stats["response_model_versions"]
                versions[version] = versions.get(version, 0) + 1
        self._tl.last = {"output_tokens": int(r["output_tokens"]), "cached": False}
        self.cache.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps({**r, "model": self.m, "usd": usd}))
        os.replace(tmp, f)
        return self._parse(r["text"])

    @staticmethod
    def _parse(t):
        try:
            x = json.loads(t)
        except (TypeError, json.JSONDecodeError):
            return None
        return x if isinstance(x, dict) else None


def vertex(project: str, location: str = "global"):
    """client(model, system, user, schema) over google-genai (dependency group `llm`)."""
    from google import genai
    from google.genai import types as t
    base = os.environ.get("VERTEX_BASE_URL")          # endpoint override only; model, prompts and cache keys are unchanged
    location = os.environ.get("VERTEX_LOCATION", location)
    c = genai.Client(vertexai=True, project=project, location=location,
                     http_options=t.HttpOptions(base_url=base) if base else None)

    def call(m, system, user, schema):
        r = c.models.generate_content(model=m["model"], contents=user, config=t.GenerateContentConfig(
            system_instruction=system, response_mime_type="application/json", response_json_schema=schema, seed=m["seed"],
            max_output_tokens=m["max_output_tokens"], thinking_config=t.ThinkingConfig(thinking_level=m["thinking_level"])))
        u = r.usage_metadata
        return {"text": r.text, "input_tokens": u.prompt_token_count or 0,
                "output_tokens": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0),
                "model_version": r.model_version}
    return call


class _HTTPError(RuntimeError):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def vertex_openapi(project: str, timeout_s: float = float(os.environ.get("DEEPSEEK_TIMEOUT_S", 600))):
    """client(model, system, user, schema) for Vertex Model Garden partner models (OpenAI-compatible endpoint, ADC)."""
    import google.auth
    import google.auth.transport.requests
    import httpx
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    req, mu, http = google.auth.transport.requests.Request(), threading.Lock(), httpx.Client(timeout=timeout_s)

    def call(m, system, user, schema):
        with mu:
            if not creds.valid:
                creds.refresh(req)
            token = creds.token
        payload = {"model": m["model"], "max_tokens": m["max_output_tokens"], "seed": m["seed"],
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                   "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
        if m.get("reasoning_effort"):
            payload["reasoning_effort"] = m["reasoning_effort"]
        url = (f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{m['location']}/endpoints/openapi/chat/completions")
        try:
            r = http.post(url, json=payload, headers={"Authorization": f"Bearer {token}"})
        except httpx.TimeoutException as e:
            raise _HTTPError(599, f"{type(e).__name__} after {timeout_s:.0f}s (not retried)") from None      # a slow answer is not retried 5 times
        except httpx.TransportError as e:
            raise _HTTPError(503, type(e).__name__) from None
        if r.status_code != 200:
            raise _HTTPError(r.status_code, r.text[:300])
        d = r.json()
        u = d.get("usage") or {}
        return {"text": ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "",
                "input_tokens": u.get("prompt_tokens") or 0, "output_tokens": u.get("completion_tokens") or 0,
                "model_version": d.get("model")}
    return call
