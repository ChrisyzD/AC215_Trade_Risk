"""Moved to src/event-extractor: trade_risk_event_extractor.inputs (version policy-input-v1, the default of its main()).
Compatibility alias only, no code: importing this module gives that module object.

    python -m trade_risk_processor.policy_input 20261012     (as before: policy-input-v1)
"""

import importlib
import sys

_inputs = importlib.import_module("trade_risk_event_extractor.inputs")

if __name__ == "__main__":
    _inputs.cli()
else:
    sys.modules[__name__] = _inputs
