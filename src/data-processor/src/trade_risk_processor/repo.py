"""Where the repository is.

Code that reads the repo-root .env, the default data folder or another service's files (src/data-collector/dev) asks
here. TRADE_RISK_REPO_ROOT names the folder; without it the root is found from this file's place in a checkout
(src/data-processor/src/trade_risk_processor/). An image that holds this package without the repo around it sets the
variable: the pipeline image keeps the package in /app like the prod image and sets TRADE_RISK_REPO_ROOT=/app.
"""

import os
from pathlib import Path

ENV = "TRADE_RISK_REPO_ROOT"


def root() -> Path:
    if os.environ.get(ENV):
        return Path(os.environ[ENV])
    here = Path(__file__).resolve()
    if len(here.parents) <= 4:
        raise RuntimeError(f"{here} is not inside a checkout of the repo: set {ENV} to the folder that stands for it")
    return here.parents[4]
