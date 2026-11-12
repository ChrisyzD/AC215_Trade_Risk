"""Layer-3 prompts: one module per version, compared with each other in layer3_eval like Jev's question sets.

A prompt module defines
    NAME          its file name (v1, v2, ...)
    DESCRIPTION   one line: what changed and why
    INSTRUCTIONS  the system instruction, the same for every article (static, so implicit caching can apply)
    Answer        the pydantic model Gemini must answer with (its response_schema), built from layer3_vocab
    render(state) the user content for one article: the state's fields as text, the article inside delimiters

The fingerprint covers all of that plus the call settings (model, thinking level, temperature, output cap, safety,
text cap), so a cached answer is reused only for exactly the same request.
"""

import hashlib
import importlib
import inspect
import json
import pkgutil
from types import ModuleType

REQUIRED = ("NAME", "DESCRIPTION", "INSTRUCTIONS", "Answer", "render")


def available() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(__path__))


def load(name: str) -> ModuleType:
    try:
        mod = importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError as e:
        raise SystemExit(f"no layer-3 prompt '{name}'. Available: {', '.join(available())}") from e
    missing = [k for k in REQUIRED if not hasattr(mod, k)]
    if missing:
        raise SystemExit(f"layer-3 prompt '{name}' is missing {missing} (see layer3_prompts/__init__.py)")
    if mod.NAME != name:
        raise SystemExit(f"layer-3 prompt file '{name}.py' has NAME = '{mod.NAME}'; make them the same")
    return mod


def fingerprint(mod: ModuleType, settings: dict) -> str:
    """Changes whenever the instructions, the rendering of an article, the answer schema or a call setting changes."""
    spec = {"instructions": mod.INSTRUCTIONS, "render": inspect.getsource(mod.render),
            "schema": mod.Answer.model_json_schema(), "settings": settings}
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]
