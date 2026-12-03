"""Run layer 3 for one day under a hard USD cap, without changing layer 3's code:

    python -m trade_risk_processor.layer3_guard 20261012 --cap-usd 13.5 --max-calls 1500 \
        --ledger /data/guards/l3_20261012.jsonl

Before every chunk of Gemini calls (gemini.ask), the guard checks

    spent + reservation(next chunk) <= cap        otherwise SystemExit before the chunk is sent

- reservation: per article RESERVE_ATTEMPTS worst-case calls (an answer and layer 3's one re-ask after an invalid
  answer), each with the full instruction, schema and rendered article at CHARS_PER_TOKEN characters per token, plus
  WORST_OUT_TOKENS of output (thinking included).
- spent, after each chunk: the usage Gemini returned (cached input at the full input price), at LIST_PRICES (Vertex
  standard online, not layer 3's config price); plus one worst-case call for every attempt that failed (gemini._one
  retries 429, 5xx and timeouts; a timed-out attempt may be billed), except a 429; plus, for a call that failed
  outright, one worst-case call for each of its LLM_CALL_ATTEMPTS attempts not seen failing (an answer it received,
  such as an invalid one asked again, is billed but its usage is lost with the call).
  - A 429 (RESOURCE_EXHAUSTED) is not charged (v3): Vertex refuses the request before the model runs and returns no
    usage, so it is taken as not billed (check against the billing report's token counts). v2 charged every 429 and
    counted a failed call's attempts twice; during bursts of 429s its ledger read three times the tokens' cost.
  - Attempts are followed per call by wrapping gemini._one. A call that fails without it (a fake call in tests) is
    charged as in v2: its retried attempts plus LLM_CALL_ATTEMPTS worst-case calls.
- the ledger (JSONL, one line per chunk) carries `spent` across invocations, so a re-run of the day shares the cap. A
  lock file beside it stops two runs from sharing one ledger.
- `--stop-failed-per-call X` (off by default) ends the run after a chunk with more than X charged failed attempts per
  call: when Gemini times out on most calls (on 2026-12-02 Vertex answered 504 DEADLINE_EXCEEDED to most calls for
  hours), each timeout is charged at its worst case and the cap would go on timeouts instead of answers.
- `--allow-unjudged` publishes the day even if some articles still have no answer, as `processor layer3` does with
  the same flag (their rows have judge_status failed; the manifest records it).

Stopping mid-day is safe: layer 3 publishes no run, the answers received stay in its cache, and a later run reuses
them for free. Real calls are refused unless they go to Vertex AI: GOOGLE_CLOUD_PROJECT set, GEMINI_API_KEY empty (so
layer 3 cannot fall back to the API key), the client actually made reporting backend vertex; and unless the model has
a list price here and explicit context caching (billed separately) is off.
"""

import argparse
import contextlib
import contextvars
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# USD per 1M tokens, Vertex AI global endpoint, standard online (Cloud Billing Catalog, service C7E2-9256-1C43, SKUs
# "Gemini 3.8 Flash Global Text Input / Output - Predictions", checked 2026-11-11; gemini-3.7-flash's, checked
# 2026-12-02, are the same)
LIST_PRICES = {"gemini-3.7-flash": {"in": 1.50, "out": 7.50}, "gemini-3.8-flash": {"in": 1.50, "out": 7.50}}
PRICE_SOURCE = {"url": "https://cloudbilling.googleapis.com/v1/services/C7E2-9256-1C43/skus", "checked": "2026-11-11"}
CHARS_PER_TOKEN = 3.0                  # conservative: English is ~4 characters per token
WORST_OUT_TOKENS = 3 * 1024            # LLM_MAX_OUTPUT_TOKENS 1024, plus up to 2048 thinking tokens outside the cap
RESERVE_ATTEMPTS = 2                   # an answer and one re-ask after an invalid answer (gemini._one)
CHUNK = 20                             # articles per chunk: bounds the reservation and any overrun from timeouts
VERSION = "v3"                         # v2: retried attempts are charged too; v3: except a 429, and each attempt once
REFUSED = 429                          # RESOURCE_EXHAUSTED: refused before the model runs, not billed

log = logging.getLogger("layer3_guard")
_CALL: contextvars.ContextVar[list | None] = contextvars.ContextVar("layer3_guard_call", default=None)


class Guard:
    def __init__(self, cap: float, ledger: Path, model: str, layer3, config, stop_failed: float | None = None):
        if model not in LIST_PRICES:
            raise SystemExit(f"USD guard: no list price for {model}")
        self.cap, self.ledger, self.price, self.layer3, self.config = cap, ledger, LIST_PRICES[model], layer3, config
        self.model, self.stop_failed = model, stop_failed
        self.spent, self.calls = 0.0, 0
        self.new_chunk()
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

    def new_chunk(self) -> None:
        self.retried = 0        # failed attempts: every exception gemini._one asks `retryable` about
        self.refused = 0        # of them, 429s (not charged)
        self.failed = 0         # calls that failed outright, followed through gemini._one
        self.unseen = 0         # their attempts not seen failing: answers billed but lost with the call

    def counting(self, retryable, status_code):
        def counted(e):
            seen = _CALL.get()
            if seen is not None:
                seen.append(e)
            self.retried += 1
            self.refused += int(status_code(e) == REFUSED)
            return retryable(e)
        return counted

    def following(self, one):
        """gemini._one, its attempts followed: the exceptions `counted` sees within one call."""
        async def followed(*args, **kwargs):
            token = _CALL.set(seen := [])
            try:
                return await one(*args, **kwargs)
            except BaseException:
                self.failed += 1
                self.unseen += max(0, self.config.LLM_CALL_ATTEMPTS - len(seen))
                raise
            finally:
                _CALL.reset(token)
        return followed

    def wrap(self, ask):
        def guarded(states, cache, identity, concurrency, call=None, prompt=None, s=None):
            res = self.reservation(states)
            if self.spent + res > self.cap:
                raise SystemExit(f"USD guard: spent {self.spent:.4f} + reservation {res:.4f} for the next "
                                 f"{len(states)} calls exceeds the cap {self.cap:.2f}; nothing more is sent. Answers "
                                 "so far are cached; no layer-3 run is published for the day")
            self.new_chunk()
            r = ask(states, cache, identity, concurrency, call, prompt, s)
            u = r["usage"]
            worst_each = max((self.worst_call(st) for st in states), default=0.0)
            unfollowed = max(0, r["errors"] - self.failed)         # failed calls not made through gemini._one
            worst_calls = (self.retried - self.refused + self.unseen
                           + unfollowed * self.config.LLM_CALL_ATTEMPTS)
            charged = self.usd(u["prompt"], u["output"] + u["thoughts"]) + worst_calls * worst_each
            self.spent += charged
            self.calls += r["new_calls"]
            rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "guard": VERSION,
                   "model": self.model, "calls": r["new_calls"], "errors": r["errors"],
                   "retried_attempts": self.retried, "refused_429": self.refused, "worst_case_calls": worst_calls,
                   "usage": u, "reservation_usd": round(res, 6), "charged_usd": round(charged, 6),
                   "spent_usd": round(self.spent, 6), "cap_usd": self.cap}
            with self.ledger.open("a") as fh:
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            log.info("chunk: %d calls, %d errors, %d failed attempts (%d of them 429, not charged), %d worst-case "
                     "calls charged, charged $%.4f, spent $%.4f of $%.2f", r["new_calls"], r["errors"], self.retried,
                     self.refused, worst_calls, charged, self.spent, self.cap)
            if self.stop_failed is not None and worst_calls > self.stop_failed * r["new_calls"]:
                raise SystemExit(f"USD guard: {worst_calls} charged failed attempts for {r['new_calls']} calls in the "
                                 f"last chunk (more than {self.stop_failed:g} per call: Gemini is failing or timing "
                                 "out); the run stops. Answers so far are cached; no layer-3 run is published for "
                                 "the day")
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
    """gemini.ask guarded, failed attempts counted and followed per call, and (vertex_only) the client checked;
    restored on exit."""
    saved = gemini.ask, gemini.retryable, gemini.make_client, gemini._one
    gemini.ask, gemini.retryable = g.wrap(gemini.ask), g.counting(gemini.retryable, gemini.status_code)
    gemini._one = g.following(gemini._one)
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
        gemini.ask, gemini.retryable, gemini.make_client, gemini._one = saved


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
    p.add_argument("--concurrency", type=int, default=None,
                   help="overrides LLM_CONCURRENCY for this run: fewer calls at once when Gemini answers many with 429")
    p.add_argument("--stop-failed-per-call", type=float, default=None,
                   help="end the run after a chunk with more than this many charged failed attempts per call")
    p.add_argument("--timeout-s", type=float, default=None,
                   help="overrides LLM_TIMEOUT_S for this run: the deadline each Gemini call gives the server")
    p.add_argument("--allow-unjudged", action="store_true",
                   help="publish the day even if some articles still have no answer (judge_status failed)")
    a = p.parse_args(argv)

    from trade_risk_processor import config, gemini, layer3, steps_layer3

    if call is None:
        refuse_unless_vertex(config)
    model = layer3.cache_identity()["model"]
    with _lock(a.ledger):
        g = Guard(a.cap_usd, a.ledger, model, layer3, config, stop_failed=a.stop_failed_per_call)
        saved = config.LLM_CHUNK, config.LLM_MAX_NEW_CALLS_PER_DAY, config.LLM_CONCURRENCY, config.LLM_TIMEOUT_S
        config.LLM_CHUNK, config.LLM_MAX_NEW_CALLS_PER_DAY = a.chunk, a.max_calls
        config.LLM_CONCURRENCY = a.concurrency or config.LLM_CONCURRENCY
        config.LLM_TIMEOUT_S = a.timeout_s or config.LLM_TIMEOUT_S
        try:
            with installed(g, gemini, vertex_only=call is None):
                log.info("cap $%.2f, already spent $%.4f (ledger %s), chunk %d, concurrency %d, timeout %g s, max "
                         "calls %d, model %s, stop after a chunk with more than %s charged failed attempts per call",
                         a.cap_usd, g.spent, a.ledger, a.chunk, config.LLM_CONCURRENCY, config.LLM_TIMEOUT_S,
                         a.max_calls, model, a.stop_failed_per_call)
                m = steps_layer3.run(a.day, a.day, a.allow_unjudged, call, transport)[0]
        finally:
            config.LLM_CHUNK, config.LLM_MAX_NEW_CALLS_PER_DAY, config.LLM_CONCURRENCY, config.LLM_TIMEOUT_S = saved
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
