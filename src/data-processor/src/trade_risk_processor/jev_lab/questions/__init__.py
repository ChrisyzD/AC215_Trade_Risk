"""Question sets: one module per set. See template.py for the contract."""

import hashlib
import importlib
import json
import pkgutil
from types import ModuleType

from trade_risk_processor.jev_lab import client

FIELDS = ("title", "source", "url_words", "locations", "organizations", "date", "themes")
REQUIRED = ("NAME", "AUTHOR", "DESCRIPTION", "INPUTS", "QUESTIONS", "score")


def available() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(__path__))


def load(name: str) -> ModuleType:
    try:
        mod = importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError as e:
        raise SystemExit(f"no question set '{name}'. Available: {', '.join(available())}") from e
    missing = [k for k in REQUIRED if not hasattr(mod, k)]
    if missing:
        raise SystemExit(f"question set '{name}' is missing {missing} (see questions/template.py)")
    bad = [f for f in mod.INPUTS if f not in FIELDS]
    if bad:
        raise SystemExit(f"question set '{name}': unknown INPUTS {bad}; allowed {FIELDS}")
    if mod.NAME != name:
        raise SystemExit(f"question set file '{name}.py' has NAME = '{mod.NAME}'; make them the same")
    return mod


def fingerprint(mod: ModuleType, model: str = client.MODEL) -> str:
    """Changes whenever the questions, the inputs or the Jev model version change, so cached answers are never
    reused for a different set or model. The model is left out for client.LEGACY_MODEL only, so the caches made
    under `jev-latest` before the model was pinned (all of them that version) keep their fingerprint."""
    spec = {"inputs": list(mod.INPUTS),
            "questions": {k: q.model_dump(mode="json", exclude_none=True) for k, q in mod.QUESTIONS.items()}}
    if model != client.LEGACY_MODEL:
        spec["model"] = model
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]
