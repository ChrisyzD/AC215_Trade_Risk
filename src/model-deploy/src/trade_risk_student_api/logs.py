"""One JSON object per log line on stdout, the form Cloud Logging reads into jsonPayload: `severity` sets the entry's
level, `logging.googleapis.com/trace` ties the line to its request in the Logs Explorer."""

import json
import logging
import sys
from datetime import datetime, timezone


class CloudJson(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"severity": r.levelname, "message": r.getMessage(), "logger": r.name,
             "time": datetime.fromtimestamp(r.created, timezone.utc).isoformat(timespec="milliseconds")}
        d.update(getattr(r, "fields", {}))
        if r.exc_info:
            d["exception"] = self.formatException(r.exc_info)
        return json.dumps(d, default=str)


def setup(level: str = "INFO") -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(CloudJson())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(level)
    for noisy in ("uvicorn.access",):
        logging.getLogger(noisy).disabled = True      # Cloud Run's request log has every request already
