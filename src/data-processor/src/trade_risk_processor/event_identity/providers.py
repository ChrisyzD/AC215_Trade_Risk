"""Annotation providers behind one call: create(body) -> {text, finish_reason, model_version, usage}.

body = {"model", "system", "contents", "config": {response_json_schema, max_output_tokens, seed?, thinking_level?,
effort?}}: plain JSON, so it hashes to the cache key. Errors: HTTPStatusError (status 0 = never sent; 429 and 5xx are
retried by the runner) or UnknownOutcome (may have been processed: charged at the worst case)."""

import json
import os
import shutil
import subprocess
import tempfile
import threading

from trade_risk_processor.event_reference.client import HTTPStatusError, UnknownOutcome, VertexGemini


def status_error(status: int, message: str, retry_after=None) -> HTTPStatusError:
    e = HTTPStatusError(status, message)
    try:
        e.retry_after = max(0.0, float(retry_after)) if retry_after is not None else None
    except (TypeError, ValueError):
        e.retry_after = None
    return e


class VertexOpenAPI:
    """Model Garden partner models (xAI Grok) through Vertex's OpenAI-compatible endpoint, with ADC."""

    def __init__(self, project: str, location: str, timeout_s: float):
        import google.auth
        import google.auth.transport.requests
        import httpx
        self._creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        self._req, self._mu = google.auth.transport.requests.Request(), threading.Lock()
        self.httpx = httpx
        self.http = httpx.Client(timeout=timeout_s)
        self.url = (f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/endpoints/openapi/"
                    "chat/completions")

    def _token(self) -> str:
        with self._mu:
            if not self._creds.valid:
                try:
                    self._creds.refresh(self._req)
                except Exception as e:  # noqa: BLE001  nothing was sent: expired login (401) or no network (0)
                    raise HTTPStatusError(0 if "Transport" in type(e).__name__ else 401,
                                          f"token refresh: {type(e).__name__}") from None
            return self._creds.token

    def create(self, body: dict) -> dict:
        c = body["config"]
        payload = {"model": body["model"], "max_tokens": c["max_output_tokens"], "seed": c.get("seed"),
                   "messages": [{"role": "system", "content": body["system"]},
                                {"role": "user", "content": body["contents"]}],
                   "response_format": {"type": "json_schema", "json_schema": {
                       "name": "answer", "strict": True, "schema": c["response_json_schema"]}}}
        if c.get("reasoning_effort"):
            payload["reasoning_effort"] = c["reasoning_effort"]
        token = self._token()
        try:
            r = self.http.post(self.url, json=payload, headers={"Authorization": f"Bearer {token}"})
        except (self.httpx.ConnectError, self.httpx.ConnectTimeout) as e:
            raise HTTPStatusError(0, f"not sent: {type(e).__name__}") from None
        except self.httpx.TransportError as e:
            raise UnknownOutcome(type(e).__name__) from None
        if r.status_code != 200:
            raise status_error(r.status_code, r.text[:300], r.headers.get("retry-after"))
        return openapi_response(r.json())


def openapi_response(d: dict) -> dict:
    ch = (d.get("choices") or [{}])[0]
    u = d.get("usage") or {}
    det, pdet = u.get("completion_tokens_details") or {}, u.get("prompt_tokens_details") or {}
    think, out = det.get("reasoning_tokens") or 0, u.get("completion_tokens") or 0
    return {"text": (ch.get("message") or {}).get("content") or "",
            "finish_reason": {"stop": "STOP", "length": "MAX_TOKENS", "content_filter": "SAFETY"}.get(
                ch.get("finish_reason"), ch.get("finish_reason")),
            "model_version": d.get("model"), "response_id": d.get("id"),
            "usage": {"prompt_tokens": u.get("prompt_tokens"), "cached_tokens": pdet.get("cached_tokens"),
                      "output_tokens": out, "thinking_tokens": think,      # xAI reports reasoning apart from the answer
                      "total_tokens": u.get("total_tokens")} if u else None}


KEY_FILE = os.path.expanduser("~/.config/trade-risk/anthropic_api_key")


def anthropic_key() -> str | None:
    """ANTHROPIC_API_KEY, else the key file (0600, outside the repository). Never logged, cached or written."""
    k = os.environ.get("ANTHROPIC_API_KEY")
    if k:
        return k.strip()
    f = os.environ.get("ANTHROPIC_API_KEY_FILE", KEY_FILE)
    if not os.path.exists(f):
        return None
    if os.stat(f).st_mode & 0o077:
        raise SystemExit(f"{f} is readable by others: chmod 600 it")
    with open(f) as fh:
        return fh.read().strip() or None


class AnthropicAPI:
    """Claude through the official SDK (streamed; the SDK's own retries off). No server-side fallback: an answer by another
    model would break the provenance of the annotator."""

    def __init__(self, timeout_s: float, client=None):
        if client is None:
            key = anthropic_key()
            if not key:
                raise SystemExit(f"no Anthropic credential: set ANTHROPIC_API_KEY or write the key to {KEY_FILE} (chmod 600)")
            import anthropic
            client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=timeout_s)
        self.client = client

    def create(self, body: dict) -> dict:
        c = body["config"]
        try:
            with self.client.messages.stream(
                    model=body["model"], max_tokens=c["max_output_tokens"], thinking={"type": "adaptive"},
                    system=[{"type": "text", "text": body["system"], "cache_control": {"type": "ephemeral"}}],
                    messages=[{"role": "user", "content": body["contents"]}],
                    output_config={"effort": c["effort"], "format": {"type": "json_schema",
                                                                     "schema": c["response_json_schema"]}}) as st:
                m = st.get_final_message()
        except Exception as e:
            st = getattr(e, "status_code", None)
            if st is not None:
                h = getattr(getattr(e, "response", None), "headers", None) or {}
                raise status_error(int(st), f"{type(e).__name__}: {str(e)[:200]}", h.get("retry-after")) from None
            if type(e).__name__ in ("APIConnectionError", "APITimeoutError") or "Timeout" in type(e).__name__ \
                    or "Protocol" in type(e).__name__ or "Read" in type(e).__name__:
                raise UnknownOutcome(type(e).__name__) from None
            raise
        return anthropic_response(m)


def anthropic_response(m) -> dict:
    u = m.usage
    think = getattr(getattr(u, "output_tokens_details", None), "thinking_tokens", None) or 0
    new, read = getattr(u, "cache_creation_input_tokens", 0) or 0, getattr(u, "cache_read_input_tokens", 0) or 0
    return {"text": "".join(b.text for b in m.content if b.type == "text"),
            "finish_reason": {"max_tokens": "MAX_TOKENS", "refusal": "SAFETY"}.get(m.stop_reason, "STOP"),
            "model_version": m.model, "response_id": m.id,
            "usage": {"prompt_tokens": u.input_tokens + new + read, "cached_tokens": read, "cache_write_tokens": new,
                      "output_tokens": u.output_tokens - think, "thinking_tokens": think}}


class ClaudeCLI:
    """Claude through the logged-in Claude Code CLI (host only, the user's plan). No tools, no settings, no project
    context, no session file; runs in an empty temporary folder."""

    def __init__(self, timeout_s: float, binary: str | None = None):
        self.bin = binary or shutil.which("claude")
        if not self.bin:
            raise SystemExit("claude CLI not found")
        self.timeout_s = timeout_s

    def argv(self, body: dict) -> list[str]:
        c = body["config"]
        return [self.bin, "-p", "--model", body["model"], "--output-format", "json", "--tools", "",
                "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence", "--effort", c["effort"],
                "--system-prompt", body["system"], "--json-schema", json.dumps(c["response_json_schema"])]

    def create(self, body: dict) -> dict:
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE")}
        env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(body["config"]["max_output_tokens"])
        with tempfile.TemporaryDirectory() as cwd:
            try:
                p = subprocess.run(self.argv(body), input=body["contents"], capture_output=True, text=True, cwd=cwd,
                                   env=env, timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                raise UnknownOutcome("claude CLI timeout") from None
        return claude_response(p.stdout, p.stderr, p.returncode)


def claude_response(stdout: str, stderr: str = "", code: int = 0) -> dict:
    try:
        d = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        raise HTTPStatusError(503, f"claude CLI exit {code}: {(stderr or stdout or '')[:200]}") from None
    if d.get("is_error"):
        msg = str(d.get("result"))[:200]
        status = d.get("api_error_status") or (429 if "limit" in msg.lower() else 503)
        e = HTTPStatusError(int(status), msg)
        e.plan_limit = "hit your" in msg.lower() and "limit" in msg.lower()      # the subscription's window: wait, do not retry
        raise e
    u = d.get("usage") or {}
    so = d.get("structured_output")
    stop = d.get("stop_reason")
    think = (u.get("output_tokens_details") or {}).get("thinking_tokens") or 0
    return {"text": json.dumps(so) if so is not None else d.get("result") or "",
            "finish_reason": {"max_tokens": "MAX_TOKENS", "refusal": "SAFETY"}.get(stop, "STOP"),
            "model_version": next(iter(d.get("modelUsage") or {}), None), "response_id": d.get("session_id"),
            "usage": {"prompt_tokens": (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                      + (u.get("cache_read_input_tokens") or 0),
                      "cached_tokens": u.get("cache_read_input_tokens"),
                      "output_tokens": (u.get("output_tokens") or 0) - think, "thinking_tokens": think,
                      "list_cost_usd": d.get("total_cost_usd")} if u else None}


def make(name: str, p: dict):
    if p["kind"] == "claude-cli":
        return ClaudeCLI(p["timeout_s"])
    if p["kind"] == "anthropic-api":
        return AnthropicAPI(p["timeout_s"])
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise SystemExit("GOOGLE_CLOUD_PROJECT is not set")
    if p["kind"] == "vertex-gemini":
        return VertexGemini(project, p["location"], p["timeout_s"])
    if p["kind"] == "vertex-openapi":
        return VertexOpenAPI(project, p["location"], p["timeout_s"])
    raise SystemExit(f"unknown provider kind {p['kind']}")


def body(p: dict, system: str, contents: str, schema: dict) -> dict:
    """The request of one provider. Everything that can change the answer is inside, so it is in the cache key."""
    c = {"response_mime_type": "application/json", "response_json_schema": schema,
         "max_output_tokens": p["max_output_tokens"]}
    if p["kind"] == "vertex-gemini":
        c |= {"thinking_level": p["thinking"], "seed": 215}
    elif p["kind"] == "vertex-openapi":
        c |= {"seed": 215} | ({"reasoning_effort": p["reasoning_effort"]} if p.get("reasoning_effort") else {})
    elif p["kind"] in ("claude-cli", "anthropic-api"):
        c |= {"effort": p["effort"]}
    return {"model": p["model"], "system": system, "contents": contents, "config": c}
