"""Moved to src/event-extractor: trade_risk_event_extractor.cli (the `event-extractor` command). Compatibility alias
only, no code:

    python -m trade_risk_processor.event_data.cli ...     (as before; same as `event-extractor ...`)
"""

import importlib
import sys

_cli = importlib.import_module("trade_risk_event_extractor.cli")

if __name__ == "__main__":
    _cli.main()
else:
    sys.modules[__name__] = _cli
