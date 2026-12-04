"""What the API's own model calls may cost in one UTC day (config.API_DAY_BUDGET_USD).

The app is open to anyone, and two things a visitor does call a paid model: reading their description (Gemini) and
judging the news for them (the tuned relevance model). Each call's tokens are added here at the list price; once the
day's limit is reached no further call is made and the paths that need no model answer instead (the rule-based reader,
the matched shortlist), until the next UTC day. Kept in memory: the API runs one worker, and a restart starts the day
again, so the limit is a guard against a flood of requests, not an account of the bill.
"""

import logging
import threading
from datetime import datetime, timezone

from trade_risk_api import config

log = logging.getLogger(__name__)

# USD per million tokens, input and output (thinking tokens are billed as output): gemini-3.5-flash-lite, standard
# online calls (the data processor's price table, read from the Cloud Billing Catalog 2026-11-28). The tuned
# gemini-3.1-flash-lite endpoint is counted at the same price.
PRICE_IN, PRICE_OUT = 0.30, 2.50

_LOCK = threading.Lock()
_STATE = {"day": "", "usd": 0.0, "calls": 0, "warned": False}


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d")


def _roll() -> None:
    if _STATE["day"] != _today():
        _STATE.update(day=_today(), usd=0.0, calls=0, warned=False)


def left() -> bool:
    """Whether today's limit still allows a call."""
    with _LOCK:
        _roll()
        ok = _STATE["usd"] < config.API_DAY_BUDGET_USD
        if not ok and not _STATE["warned"]:
            _STATE["warned"] = True
            log.warning("ALERT api day budget reached: $%.2f in %d calls; model calls are off until the next UTC day",
                        _STATE["usd"], _STATE["calls"])
        return ok


def add(resp) -> None:
    """Count one answered call from the usage it reports."""
    u = getattr(resp, "usage_metadata", None)
    n_in = getattr(u, "prompt_token_count", None) or 0
    n_out = (getattr(u, "candidates_token_count", None) or 0) + (getattr(u, "thoughts_token_count", None) or 0)
    with _LOCK:
        _roll()
        _STATE["usd"] += (n_in * PRICE_IN + n_out * PRICE_OUT) / 1e6
        _STATE["calls"] += 1


def today() -> dict:
    with _LOCK:
        _roll()
        return {"day": _STATE["day"], "usd": round(_STATE["usd"], 4), "calls": _STATE["calls"],
                "limit_usd": config.API_DAY_BUDGET_USD}
