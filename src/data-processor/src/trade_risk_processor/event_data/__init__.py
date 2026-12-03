"""Moved to src/event-extractor (package trade_risk_event_extractor). Compatibility aliases only, no code.

The data processor ends at layer 3; event extraction is its own component. The processor's earlier event experiments
(event_identity, event_reference, event_protocol, event_cluster, event_expansion and their scripts) still import
trade_risk_processor.event_data.<module>; each such name is the extractor's module object itself (sys.modules), so
reading or setting a module attribute (e.g. config.LLM_MAX_COST_USD) acts on the one implementation.

Needs the extractor in this environment: `uv sync --group events` (pyproject.toml).
"""

import importlib
import sys

MOVED = ("build", "chunking", "cleaning", "config", "extraction", "extractrun", "fulltext", "l3input", "llm",
         "schema", "textrun")

for _name in MOVED:
    _module = importlib.import_module(f"trade_risk_event_extractor.{_name}")
    sys.modules[f"{__name__}.{_name}"] = _module
    globals()[_name] = _module
