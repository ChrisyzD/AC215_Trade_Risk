"""Gemini on Vertex AI behind the loop's Chat interface.

One GeminiChat is one conversation: the instructions, the tools as function declarations, and the contents so far.
The model's own content is appended unchanged after each turn, because Gemini 3 returns a thought signature with a
function call and wants it back with the function's answer.

- Vertex AI only, with Application Default Credentials and the project as quota project (as layer 3 and the linker
  experiment call it). No API-key fallback: an agent run costs too much to bill by accident to a personal key.
- The location is the caller's choice (the verify agent uses config.VERIFY_LOCATION): on 2026-12-06 calls on the
  global endpoint took 2 to 60 seconds with gateway timeouts, the same calls on the "us" multi-region 1.5 to 3.5.
- Function calling in mode ANY: every turn is a tool call, and the run ends with the task's final tool. Automatic
  function calling is off: the loop runs the tools.
- Temperature 0, thinking LOW (layer 3's and the linker's setting), safety filters off (news of sanctions and wars).
- A call that fails with a server error or a timeout is tried again after 2 and 6 seconds; after a 429 (the
  per-minute quota), after 5, 15 and 30.
- Each turn's usage is priced at the list price (PRICES: the processor's table).
"""

from __future__ import annotations

import logging
import threading
import time

from trade_risk_api import config
from trade_risk_api.agent.loop import Call, Reply, Tool, Turn, Usage

log = logging.getLogger(__name__)

MODEL = "gemini-3.8-flash"
# USD per million tokens, Vertex AI online calls, global endpoint (src/data-processor config.PRICES, read from the
# Cloud Billing Catalog 2026-11-28; thinking tokens are billed as output). Prices double on 2027-01-01.
PRICES = {"gemini-3.8-flash": {"in": 1.50, "cached_in": 0.15, "out": 7.50},
          "gemini-3.5-flash-lite": {"in": 0.30, "cached_in": 0.03, "out": 2.50}}
# A regional or multi-region endpoint costs 10% more than the global one (src/data-processor/experiments/layer3/PROMPTS.md)
REGIONAL_FACTOR = 1.10
RETRY_AFTER_S = (2.0, 6.0)
RETRY_QUOTA_S = (5.0, 15.0, 30.0)      # after a 429: the per-minute quota needs longer to come back
TIMEOUT_S = 40.0            # a call that hangs is cut and tried again: most answer in 2 to 6 seconds


class Unavailable(RuntimeError):
    """Vertex AI cannot be called from this process: no project or no credentials."""


def usd(model: str, prompt: int, cached: int, output: int, thoughts: int, location: str = "global") -> float:
    p = PRICES.get(model) or PRICES[MODEL]
    cost = ((prompt - cached) * p["in"] + cached * p["cached_in"] + (output + thoughts) * p["out"]) / 1e6
    return cost if location == "global" else cost * REGIONAL_FACTOR


def available() -> bool:
    return bool(config.GOOGLE_CLOUD_PROJECT and config.adc_available())


_CLIENTS: dict[str, object] = {}
_CLIENT_LOCK = threading.Lock()


def client(location: str | None = None):
    """The Vertex AI client for a location, made once."""
    location = location or config.GOOGLE_CLOUD_LOCATION
    with _CLIENT_LOCK:
        if location not in _CLIENTS:
            if not available():
                raise Unavailable("Vertex AI is not configured: GOOGLE_CLOUD_PROJECT and Google credentials are needed")
            import google.auth
            from google import genai
            from google.genai import types

            creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"],
                                           quota_project_id=config.GOOGLE_CLOUD_PROJECT)
            _CLIENTS[location] = genai.Client(vertexai=True, project=config.GOOGLE_CLOUD_PROJECT, location=location,
                                              credentials=creds,
                                              http_options=types.HttpOptions(timeout=int(TIMEOUT_S * 1000)))
        return _CLIENTS[location]


def _retryable(e: Exception) -> bool:
    code = getattr(e, "code", None)
    if code in (408, 429, 500, 502, 503, 504):
        return True
    return type(e).__name__ in ("ReadTimeout", "ConnectTimeout", "ConnectError", "RemoteProtocolError", "TimeoutError")


class GeminiChat:
    """One conversation with a model that must answer with tool calls."""

    def __init__(self, system: str, tools: list[Tool], model: str = MODEL, thinking: str = "LOW",
                 max_output_tokens: int = 4096, client_=None, sleep=time.sleep, location: str | None = None) -> None:
        from google.genai import types

        self._types = types
        self.location = location or config.GOOGLE_CLOUD_LOCATION
        self._client = client_ or client(self.location)
        self._sleep = sleep
        self.model = model
        self.contents: list = []
        off = [types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.OFF)
               for c in (types.HarmCategory.HARM_CATEGORY_HARASSMENT, types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                         types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                         types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT)]
        decls = [types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                 for t in tools]
        self._config = types.GenerateContentConfig(
            system_instruction=system, temperature=0.0, max_output_tokens=max_output_tokens,
            tools=[types.Tool(function_declarations=decls)],
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="ANY")),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=thinking), safety_settings=off)

    def _user(self, message: str | list[Reply], note: str | None):
        types = self._types
        if isinstance(message, str):
            return types.Content(role="user", parts=[types.Part.from_text(text=f"{message}\n\n{note}" if note
                                                                          else message)])
        # A note goes inside the last function's answer: Vertex AI refuses a turn that mixes function answers with
        # text ("Requests ending with a model turn are not supported", seen 2026-12-06)
        last = len(message) - 1
        parts = [types.Part(function_response=types.FunctionResponse(
            name=r.call.name, id=r.call.id, response={**r.response, "note_to_you": note} if note and i == last
            else r.response)) for i, r in enumerate(message)]
        return types.Content(role="user", parts=parts)

    def _generate(self):
        tried = 0
        while True:
            try:
                return self._client.models.generate_content(model=self.model, contents=self.contents,
                                                            config=self._config)
            except Exception as e:
                waits = RETRY_QUOTA_S if getattr(e, "code", None) == 429 else RETRY_AFTER_S
                if tried >= len(waits) or not _retryable(e):
                    raise
                log.warning("agent: Gemini call failed (%s %s), trying again in %.0f s", type(e).__name__,
                            getattr(e, "code", ""), waits[tried])
                self._sleep(waits[tried])
                tried += 1

    def send(self, message: str | list[Reply], note: str | None = None) -> Turn:
        self.contents.append(self._user(message, note))
        resp, total = None, Usage()
        t0 = time.monotonic()
        for attempt in range(2):          # an answer with no content (a malformed call) is asked for once more
            resp = self._generate()
            u = getattr(resp, "usage_metadata", None)
            n_in = getattr(u, "prompt_token_count", None) or 0
            cached = getattr(u, "cached_content_token_count", None) or 0
            out = getattr(u, "candidates_token_count", None) or 0
            thoughts = getattr(u, "thoughts_token_count", None) or 0
            total.add(Usage(calls=1, prompt=n_in, cached=cached, output=out, thoughts=thoughts,
                            usd=usd(self.model, n_in, cached, out, thoughts, self.location)))
            cand = (resp.candidates or [None])[0]
            content = getattr(cand, "content", None)
            if content is not None and content.parts:
                break
            log.warning("agent: Gemini gave no content (finish reason %s), attempt %d",
                        getattr(cand, "finish_reason", None), attempt + 1)
        else:
            return Turn(calls=[], text="", usage=total, model=getattr(resp, "model_version", None),
                        ms=int((time.monotonic() - t0) * 1000))
        self.contents.append(content)
        calls, text = [], []
        for p in content.parts:
            fc = getattr(p, "function_call", None)
            if fc is not None and fc.name:
                calls.append(Call(name=fc.name, args=dict(fc.args or {}), id=getattr(fc, "id", None)))
            elif getattr(p, "text", None) and not getattr(p, "thought", False):
                text.append(p.text)
        return Turn(calls=calls, text="\n".join(text), usage=total, model=getattr(resp, "model_version", None),
                    ms=int((time.monotonic() - t0) * 1000))
