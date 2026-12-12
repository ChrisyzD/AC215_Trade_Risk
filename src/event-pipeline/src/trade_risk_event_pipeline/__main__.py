import sys

from trade_risk_event_pipeline.cli import main

# the exit code is the tick's: events-tick.sh runs `python3 -m trade_risk_event_pipeline`, and systemd marks the
# service failed only on a non-zero code
sys.exit(main())
