"""The concurrent, resumable annotation engine.

A work item is {id, system, contents, schema, validate(dict) -> [errors], split() -> [items] | None}. Every answered request
is cached under the hash of its provider and whole body, valid or not (validation runs again on the cached text), so
the checkpoint is the cache: rerunning the same command repeats nothing that was answered. Per item: cache, else
reserve budget and call with bounded retries; one re-ask with the validation errors; a truncated answer is split when
the item can be; anything else ends as an explicit failure in failed_items.jsonl. STOP (a file, SIGTERM or SIGINT),
budget exhaustion and the circuit breaker stop new requests; running ones finish."""

import json
import random
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from trade_risk_processor.event_data import llm
from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_identity import providers
from trade_risk_processor.event_identity.budget import Budget, Exhausted
from trade_risk_processor.event_identity.pace import Pace
from trade_risk_processor.event_reference.client import TERMINAL, HTTPStatusError, UnknownOutcome

RETRY = frozenset({0, 408, 409, 429, 500, 502, 503, 504, 529})
DONE = ("ok",)
RETRYABLE_FAILURES = ("api_error", "stopped", "budget_stopped", "offline")     # asked again by a rerun


def parse(text: str):
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`").removeprefix("json").strip()
    try:
        x = json.loads(t)
    except json.JSONDecodeError as e:
        return None, [f"not valid JSON: {e.msg} at {e.pos}"]
    return (x, []) if isinstance(x, dict) else (None, ["the answer is not a JSON object"])


def usage_cost(u: dict | None, price: dict) -> float | None:
    if not u or u.get("prompt_tokens") is None:
        return None
    return round(((u.get("prompt_tokens") or 0) * price["input"]
                  + ((u.get("output_tokens") or 0) + (u.get("thinking_tokens") or 0)) * price["output"]) / 1e6, 6)


def worst_case(b: dict, p: dict) -> float:
    chars = len(b["system"]) + len(b["contents"]) + len(json.dumps(b["config"]["response_json_schema"]))
    tin = chars / cfg.BUDGET["chars_per_token"] * (1 + cfg.BUDGET["input_margin"])
    k = 1 if p["kind"] == "claude-cli" else 2          # Claude's limit includes thinking; elsewhere it may not
    return round((tin * p["price"]["input"] + k * p["max_output_tokens"] * p["price"]["output"]) / 1e6, 6)


def feedback(errors: list[str]) -> str:
    return ("\n\nYour previous answer was not valid:\n- " + "\n- ".join(errors[:10])
            + "\nAnswer again with one complete JSON object that fixes this.")


class Engine:
    def __init__(self, provider: str, root: Path, budget: Budget, client=None, settings: dict | None = None,
                 pcfg: dict | None = None, sleep=time.sleep, alts: list[dict] | None = None, pace: Pace | None = None):
        self.name, self.p = provider, pcfg or cfg.PROVIDERS[provider]
        self.alts = alts or []                 # other transports of the same annotator: their cached answers count
        self.root, self.budget, self.client = Path(root), budget, client
        self.s = {**cfg.RUN, **(settings or {})}
        self.cache = llm.Cache(self.root / "cache" / provider)
        self.sleep, self.stop = sleep, threading.Event()
        self._mu, self._bad, self._pauses, self._gate = threading.Lock(), 0, 0, threading.Event()
        self._gate.set()
        rpm = self.p.get("rpm")
        self.pace = pace or (Pace(self.root / f"pace.{provider}.json", rpm) if rpm else None)
        self._t0 = time.time()
        self.stats = {"cached": 0, "sent": 0, "attempts": 0, "retries": 0, "reasked": 0, "split": 0, "failed": 0, "done": 0,
                      "prompt_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "usd": 0.0, "http": {},
                      "latency_ms": []}
        self.stop_reason = None

    # ------------------------------------------------ one request

    def key(self, b: dict, p: dict | None = None) -> str:
        return llm.request_key({"provider": (p or self.p)["kind"], "version": cfg.VERSION, "body": b})

    def _note(self, **kw):
        with self._mu:
            for k, v in kw.items():
                self.stats[k] += v

    def _halt(self, why: str):
        if not self.stop.is_set():
            self.stop_reason = why
        self.stop.set()

    def ask(self, b: dict, item: str, rnd: int, others: list[tuple[dict, dict]] = ()) -> dict:
        k = self.key(b)
        for kk in (k, *(self.key(ob, op) for op, ob in others)):
            hit = self.cache.get(kk)
            if hit is not None:
                self._note(cached=1)
                return {"status": "ok", "response": hit["response"], "key": kk, "cached": True}
        if self.client is None:
            return {"status": "offline", "key": k}
        worst, last = worst_case(b, self.p), None
        for n in range(1, self.s["api_attempts"] + 1):
            self._gate.wait()
            self._wait_turn(len(b["system"]) + len(b["contents"]))
            if self.stop.is_set() or (self.root / "STOP").exists():
                self._halt("stop requested")
                return {"status": "stopped", "key": k}
            try:
                rid = self.budget.reserve(worst, key=k, item=item, round=rnd, attempt=n)
            except Exhausted as e:
                self._halt(f"budget: {e}")
                return {"status": "budget_stopped", "key": k, "error": str(e)}
            t0 = time.monotonic()
            self._note(attempts=1)
            try:
                resp = self.client.create(b)
            except HTTPStatusError as e:
                self.budget.settle(rid, 0.0, kind="http_error", status=e.status)
                with self._mu:
                    self.stats["http"][str(e.status)] = self.stats["http"].get(str(e.status), 0) + 1
                last = str(e)[:200]
                after = getattr(e, "retry_after", None)
                if e.status == 429 and self.pace:
                    self.pace.throttled(after)
                if getattr(e, "plan_limit", False):
                    self._halt(f"circuit: plan limit: {last}")
                    return {"status": "stopped", "key": k, "error": last}
                if e.status in (401, 403):
                    self._halt(f"auth: {last}")        # every other request would fail the same way
                if e.status not in RETRY:
                    return {"status": "api_error", "key": k, "error": last}
            except UnknownOutcome as e:
                self.budget.settle(rid, worst, kind="unknown_outcome")
                last, after = f"unknown outcome: {e}", None
            except BaseException as e:
                self.budget.settle(rid, worst, kind="crashed_request")
                self._halt(f"unexpected {type(e).__name__}")       # never repeat an unknown failure over a whole run
                raise
            else:
                usd = usage_cost(resp.get("usage"), self.p["price"])
                ms = round((time.monotonic() - t0) * 1000)
                # the answer first: a crash between the two charges the worst case but never loses a paid answer
                self.cache.put(k, {"response": resp, "key": k, "item": item, "latency_ms": ms, "attempts": n,
                                   "transport": self.p["kind"], "model": self.p["model"], "effort": self.p.get("effort"),
                                   "thinking": self.p.get("thinking"), "price": self.p["price"],
                                   "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                self.budget.settle(rid, worst if usd is None else usd,
                                   kind="observed" if usd is not None else "no_usage_worst_case",
                                   usage=resp.get("usage"), finish_reason=resp.get("finish_reason"))
                u = resp.get("usage") or {}
                self._note(sent=1, usd=usd or worst, **{c: u.get(c) or 0 for c in
                                                        ("prompt_tokens", "output_tokens", "thinking_tokens")})
                with self._mu:
                    self.stats["latency_ms"].append(ms)
                    self._bad = 0
                if self.pace:
                    self.pace.ok()
                return {"status": "ok", "response": resp, "key": k, "cached": False}
            if n < self.s["api_attempts"]:
                self._note(retries=1)
                d = min(self.s["backoff_s"] * 2 ** (n - 1), self.s["backoff_max_s"])
                if not self.pace:              # a paced provider already moved everybody's next slot
                    self.sleep(max(after or 0.0, d * (0.5 + random.random())))
        self._trip(last)
        return {"status": "api_error", "key": k, "error": last}

    def _wait_turn(self, chars: int = 0) -> None:
        """Wait for the provider's next free slot, in short steps so a stop is seen."""
        left = self.pace.take(chars) if self.pace else 0.0
        while left > 0 and not self.stop.is_set() and not (self.root / "STOP").exists():
            step = min(5.0, left)
            self.sleep(step)
            left -= step

    def _trip(self, why) -> None:
        """After several items in a row failed every attempt, close the gate for a while (provider capacity)."""
        with self._mu:
            self._bad += 1
            if self._bad < self.s["circuit_failures"] or not self._gate.is_set():
                return
            self._bad = 0
            self._pauses += 1
            over = self._pauses > self.s["circuit_max_pauses"]
            if not over:
                self._gate.clear()
        if over:
            self._halt(f"circuit breaker: {why}")
            return
        waited = 0.0
        while waited < self.s["circuit_pause_s"] and not self.stop.is_set() and not (self.root / "STOP").exists():
            step = min(5.0, self.s["circuit_pause_s"] - waited)
            self.sleep(step)
            waited += step
        self._gate.set()

    # ------------------------------------------------ one item

    def item(self, it: dict) -> list[dict]:
        extra, r = "", None
        for rnd in range(self.s["validation_retries"] + 1):
            mk = lambda p: providers.body(p, it["system"], it["contents"] + extra, it["schema"])  # noqa: E731
            r = self.ask(mk(self.p), it["id"], rnd, [(p, mk(p)) for p in self.alts])
            if r["status"] != "ok":
                return [{"id": it["id"], "status": r["status"], "error": r.get("error"), "key": r["key"], "answer": None}]
            resp = r["response"]
            fr = resp.get("finish_reason")
            if fr in TERMINAL:
                kids = it["split"]() if fr == "MAX_TOKENS" and it.get("split") else None
                if kids:
                    self._note(split=1)
                    return [x for k in kids for x in self.item(k)]
                return [{"id": it["id"], "status": TERMINAL[fr], "error": fr, "key": r["key"], "answer": None}]
            x, errs = parse(resp.get("text"))
            if x is not None:
                errs = it["validate"](x)
            if not errs:
                return [{"id": it["id"], "status": "ok", "key": r["key"], "answer": x, "error": None, "item": it}]
            extra = feedback(errs)
            self._note(reasked=1)
        return [{"id": it["id"], "status": "invalid_output", "error": "; ".join(errs)[:400], "key": r["key"],
                 "answer": None}]

    # ------------------------------------------------ all items

    def run(self, items: list[dict], stage: str, handle_signals: bool = False) -> dict:
        ids = [i["id"] for i in items]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate work item ids")
        if handle_signals:
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_: self._halt("signal"))
        out, t0, last = [], time.time(), [0.0]

        def one(it):
            if self.stop.is_set():
                return [{"id": it["id"], "status": "stopped", "key": None, "answer": None, "error": None}]
            try:
                return self.item(it)
            except Exception as e:  # noqa: BLE001  an item never takes the run down
                return [{"id": it["id"], "status": "error", "key": None, "answer": None,
                         "error": f"{type(e).__name__}: {e}"[:300]}]
        with ThreadPoolExecutor(max_workers=self.s["workers"]) as ex:
            for fut in [ex.submit(one, it) for it in items]:
                for r in fut.result():
                    out.append(r)
                    self._note(**({"done": 1} if r["status"] in DONE else {"failed": 1}))
                if time.time() - last[0] > 5:
                    last[0] = time.time()
                    self.status(stage, len(items), t0)
        bad = [{k: r.get(k) for k in ("id", "status", "error", "key")} for r in out if r["status"] not in DONE]
        if self.client is not None:            # an offline replay (often of the other annotator) writes nothing
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / f"failed_items.{self.name}.{stage}.jsonl").write_text(
                "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in bad))
        self.status(stage, len(items), t0, finished=True)
        return {"results": [r for r in out if r["status"] in DONE], "failed": bad,
                "complete": not bad, "stop_reason": self.stop_reason}

    def status(self, stage: str, total: int, t0: float, finished: bool = False) -> None:
        if self.client is None:
            return
        s = {k: v for k, v in self.stats.items() if k != "latency_ms"}
        lat = sorted(self.stats["latency_ms"])
        s |= {"provider": self.name, "stage": stage, "items": total, "pending": total - s["done"] - s["failed"],
              "transport": self.p["kind"],
              "success_per_min": round(s["sent"] / max(1e-9, (time.time() - self._t0) / 60), 3),
              "spent_usd": self.budget.spent(), "limit_usd": self.budget.limit, "finished": finished,
              "stop_reason": self.stop_reason, "elapsed_s": round(time.time() - t0),
              "latency_p50_ms": lat[len(lat) // 2] if lat else None,
              "latency_p95_ms": lat[int(len(lat) * .95)] if lat else None,
              "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        self.root.mkdir(parents=True, exist_ok=True)
        p = self.root / f"status.{self.name}.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(s, indent=1))
        tmp.replace(p)
