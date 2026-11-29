"""Run layer 3 for one day under a hard USD cap, without changing layer 3's code:

    python -m trade_risk_processor.layer3_guard 20261012 --cap-usd 13.5 --max-calls 1500 \
        --ledger /data/guards/l3_20261012.jsonl

Before every chunk of Gemini calls (gemini.ask), the guard checks

    spent + reservation(next chunk) <= cap        otherwise SystemExit before the chunk is sent

- reservation: per article RESERVE_ATTEMPTS worst-case calls (an answer and layer 3's one re-ask after an invalid
  answer), each with the full instruction, schema and rendered article at CHARS_PER_TOKEN characters per token, plus
  WORST_OUT_TOKENS of output (thinking included).
- spent, after each chunk: the usage Gemini returned (cached input at the full input price), at LIST_PRICES (Vertex
  standard online, not layer 3's config price); plus one worst-case call per retried attempt (gemini._one retries
  429, 5xx and timeouts; a timed-out attempt may be billed) and LLM_CALL_ATTEMPTS worst-case calls per call that
  failed outright. A failed call's attempts are therefore counted twice: deliberately conservative.
- the ledger (JSONL, one line per chunk) carries `spent` across invocations, so a re-run of the day shares the cap. A
  lock file beside it stops two runs from sharing one ledger.

Stopping mid-day is safe: layer 3 publishes no run, the answers received stay in its cache, and a later run reuses
them for free. Real calls are refused unless they go to Vertex AI: GOOGLE_CLOUD_PROJECT set, GEMINI_API_KEY empty (so
layer 3 cannot fall back to the API key), the client actually made reporting backend vertex; and unless the model has
a list price here and explicit context caching (billed separately) is off.
"""

import argparse
import contextlib
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# USD per 1M tokens, Vertex AI global endpoint, standard online (Cloud Billing Catalog, service C7E2-9256-1C43, SKUs
# "Gemini 3.8 Flash Global Text Input / Output - Predictions", checked 2026-11-11)
LIST_PRICES = {"gemini-3.8-flash": {"in": 1.50, "out": 7.50}}
PRICE_SOURCE = {"url": "https://cloudbilling.googleapis.com/v1/services/C7E2-9256-1C43/skus", "checked": "2026-11-11"}
CHARS_PER_TOKEN = 3.0                  # conservative: English is ~4 characters per token
WORST_OUT_TOKENS = 3 * 1024            # LLM_MAX_OUTPUT_TOKENS 1024, plus up to 2048 thinking tokens outside the cap
RESERVE_ATTEMPTS = 2                   # an answer and one re-ask after an invalid answer (gemini._one)
CHUNK = 20                             # articles per chunk: bounds the reservation and any overrun from timeouts
VERSION = "v2"                         # v2: retried attempts are charged too

log = logging.getLogger("layer3_guard")


class Guard:
    def __init__(self, cap: float, ledger: Path, model: str, layer3, config):
        if model not in LIST_PRICES:
            raise SystemExit(f"USD guard: no list price for {model}")
        self.cap, self.ledger, self.price, self.layer3, self.config = cap, ledger, LIST_PRICES[model], layer3, config
        self.spent, self.calls, self.retried = 0.0, 0, 0
        if ledger.exists():
            for line in ledger.read_text().splitlines():
                if line.strip():
                    self.spent += json.loads(line)["charged_usd"]
        schema = json.dumps(layer3.PROMPT.Answer.model_json_schema())
        self.fixed_chars = len(layer3.PROMPT.INSTRUCTIONS) + len(schema)

    def usd(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.price["in"] + tokens_out * self.price["out"]) / 1e6

    def worst_call(self, st: dict) -> float:
        chars = self.fixed_chars + len(self.layer3.PROMPT.render(st))
        return self.usd(int(chars / CHARS_PER_TOKEN) + 1, WORST_OUT_TOKENS)

    def reservation(self, states: list[dict]) -> float:
        return RESERVE_ATTEMPTS * sum(self.worst_call(st) for st in states)

    def counting(self, retryable):
        def counted(e):
            ok = retryable(e)
            if ok:
                self.retried += 1
            return ok
        return counted

    def wrap(self, ask):
        def guarded(states, cache, identity, concurrency, call=None, prompt=None, s=None):
            res = self.reservation(states)
            if self.spent + res > self.cap:
                raise SystemExit(f"USD guard: spent {self.spent:.4f} + reservation {res:.4f} for the next "
                                 f"{len(states)} calls exceeds the cap {self.cap:.2f}; nothing more is sent. Answers "
                                 "so far are cached; no layer-3 run is published for the day")
            self.retried = 0
            r = ask(states, cache, identity, concurrency, call, prompt, s)
            u = r["usage"]
            worst_each = max((self.worst_call(st) for st in states), default=0.0)
            charged = (self.usd(u["prompt"], u["output"] + u["thoughts"])
                       + r["errors"] * self.config.LLM_CALL_ATTEMPTS * worst_each + self.retried * worst_each)
            self.spent += charged
            self.calls += r["new_calls"]
            rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "guard": VERSION,
                   "calls": r["new_calls"], "errors": r["errors"], "retried_attempts": self.retried, "usage": u,
                   "reservation_usd": round(res, 6), "charged_usd": round(charged, 6),
                   "spent_usd": round(self.spent, 6), "cap_usd": self.cap}
            with self.ledger.open("a") as fh:
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            log.info("chunk: %d calls, %d errors, %d retried, charged $%.4f, spent $%.4f of $%.2f", r["new_calls"],
                     r["errors"], self.retried, charged, self.spent, self.cap)
            return r
        return guarded


@contextlib.contextmanager
def _lock(ledger: Path):
    ledger.parent.mkdir(parents=True, exist_ok=True)
    lock = ledger.with_name(ledger.name + ".lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f"USD guard: {lock} exists: another run uses this ledger (remove it if none does)") from None
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


@contextlib.contextmanager
def installed(g: Guard, gemini, vertex_only: bool):
    """gemini.ask guarded, retries counted, and (vertex_only) the client checked; restored on exit."""
    saved = gemini.ask, gemini.retryable, gemini.make_client
    gemini.ask, gemini.retryable = g.wrap(gemini.ask), g.counting(gemini.retryable)
    if vertex_only:
        make = gemini.make_client

        def checked():
            client, backend = make()
            if backend != "vertex":
                raise SystemExit(f"USD guard: Gemini client backend is {backend}, not vertex")
            return client, backend
        gemini.make_client = checked
    try:
        yield g
    finally:
        gemini.ask, gemini.retryable, gemini.make_client = saved


def refuse_unless_vertex(config) -> None:
    if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
        raise SystemExit("USD guard: GOOGLE_CLOUD_PROJECT is not set")
    if os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("USD guard: GEMINI_API_KEY is set; unset it so layer 3 cannot fall back to the API key")
    if config.LLM_EXPLICIT_CACHE:
        raise SystemExit("USD guard: explicit context caching is billed separately; run with LAYER3_EXPLICIT_CACHE=0")


def main(argv=None, call=None, transport=None) -> dict:
    """call / transport: a fake Gemini and web (tests); with them nothing is checked against the environment."""
    p = argparse.ArgumentParser(prog="python -m trade_risk_processor.layer3_guard")
    p.add_argument("day")
    p.add_argument("--cap-usd", type=float, required=True)
    p.add_argument("--max-calls", type=int, required=True, help="overrides LLM_MAX_NEW_CALLS_PER_DAY for this run")
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--chunk", type=int, default=CHUNK)
    a = p.parse_args(argv)

    from trade_risk_processor import config, gemini, layer3, steps_layer3

    if call is None:
        refuse_unless_vertex(config)
    model = layer3.cache_identity()["model"]
    with _lock(a.ledger):
        g = Guard(a.cap_usd, a.ledger, model, layer3, config)
        saved = config.LLM_CHUNK, config.LLM_MAX_NEW_CALLS_PER_DAY
        config.LLM_CHUNK, config.LLM_MAX_NEW_CALLS_PER_DAY = a.chunk, a.max_calls
        try:
            with installed(g, gemini, vertex_only=call is None):
                log.info("cap $%.2f, already spent $%.4f (ledger %s), chunk %d, max calls %d, model %s", a.cap_usd,
                         g.spent, a.ledger, a.chunk, a.max_calls, model)
                m = steps_layer3.run(a.day, a.day, False, call, transport)[0]
        finally:
            config.LLM_CHUNK, config.LLM_MAX_NEW_CALLS_PER_DAY = saved
    out = {"day": m["day"], "run_id": m["run_id"], "counts": m["counts"], "fetch": m["fetch"],
           "llm_layer3_accounting": m["llm"], "guard_spent_usd": round(g.spent, 4), "guard_cap_usd": a.cap_usd,
           "guard": VERSION, "prices": LIST_PRICES[model], "price_source": PRICE_SOURCE}
    print(json.dumps(out, indent=2, default=str))
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    for name in ("httpx", "google_genai", "google.auth", "trafilatura", "htmldate", "courlan", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
    main()
