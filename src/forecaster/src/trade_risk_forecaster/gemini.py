"""Gemini calls for the forecaster: Vertex AI first, API key as fallback, every call recorded.

Same rule as the api-service (``src/api-service/src/trade_risk_api/nl.py``): Vertex AI on
``locations/global`` when GOOGLE_GENAI_USE_VERTEXAI and GOOGLE_CLOUD_PROJECT are set, else
GEMINI_API_KEY. Authentication is Application Default Credentials; no key files. Vertex AI has no
versioned model ids, so every call returns the served ``model_version`` and its token counts
(thought tokens included) for the caller to store, and a version change for one model id logs an
alert.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class Call:
    """One recorded call: what was asked of which model, what came back, and what it cost in tokens."""

    model: str
    model_version: str
    backend: str
    thinking_level: str
    text: str
    prompt_tokens: int
    output_tokens: int
    thought_tokens: int


def backends() -> list[str]:
    out = []
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in {"1", "true", "yes"}
    if use_vertex and os.environ.get("GOOGLE_CLOUD_PROJECT"):
        out.append("vertex")
    if os.environ.get("GEMINI_API_KEY"):
        out.append("api_key")
    return out


def client(backend: str):
    from google import genai

    if backend == "vertex":
        path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        if path and not os.path.isfile(path):  # the .env.example placeholder would break ADC
            log.warning("GOOGLE_APPLICATION_CREDENTIALS=%s is not a file; ignoring it and using ADC", path)
            del os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
        return genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"],
                            location=os.environ.get("GOOGLE_CLOUD_LOCATION") or "global")
    return genai.Client(vertexai=False, api_key=os.environ["GEMINI_API_KEY"])


_VERSIONS: dict[str, str] = {}


def generate(model: str, prompt: str, schema: type | None = None, thinking: str = "minimal") -> Call:
    """One call with no tools and no grounding, temperature 0. Tries Vertex AI, then the API key."""
    from google.genai import types

    order = backends()
    if not order:
        raise RuntimeError("Gemini is not configured: set GOOGLE_GENAI_USE_VERTEXAI + GOOGLE_CLOUD_PROJECT, "
                           "or GEMINI_API_KEY")
    level = _THINKING.get(model, thinking.upper())
    last: Exception | None = None
    for backend in order:
        try:
            c = client(backend)
            resp = c.models.generate_content(model=model, contents=prompt, config=_config(types, level, schema))
            return _record(model, backend, resp, level)
        except Exception as exc:
            if "Thinking level is unsupported" in str(exc) and level in _LOWER:
                # e.g. gemini-3.8-flash has no MINIMAL: use the next level up, remember it, say so.
                level = _THINKING[model] = _LOWER[level]
                log.warning("model %s does not support that thinking level; using %s", model, level)
                resp = c.models.generate_content(model=model, contents=prompt, config=_config(types, level, schema))
                return _record(model, backend, resp, level)
            last = exc  # auth, quota, network: try the next backend
            log.warning("Gemini via %s failed (%s: %s)", backend, type(exc).__name__, str(exc)[:200])
    assert last is not None
    raise last


_LOWER = {"MINIMAL": "LOW", "LOW": "MEDIUM"}
_THINKING: dict[str, str] = {}


def _config(types, level: str, schema):
    return types.GenerateContentConfig(
        temperature=0.0,
        thinking_config=types.ThinkingConfig(thinking_level=level),
        **({"response_mime_type": "application/json", "response_schema": schema} if schema else {}),
    )


def _record(model: str, backend: str, resp, thinking_level: str) -> Call:
    usage = getattr(resp, "usage_metadata", None)
    version = getattr(resp, "model_version", None) or "unknown"
    previous = _VERSIONS.get(model)
    if previous is not None and previous != version:
        log.warning("ALERT gemini model version changed: model=%s %s -> %s", model, previous, version)
    _VERSIONS[model] = version
    return Call(
        model=model, model_version=version, backend=backend, thinking_level=thinking_level, text=resp.text or "",
        prompt_tokens=getattr(usage, "prompt_token_count", None) or 0,
        output_tokens=getattr(usage, "candidates_token_count", None) or 0,
        thought_tokens=getattr(usage, "thoughts_token_count", None) or 0,
    )
