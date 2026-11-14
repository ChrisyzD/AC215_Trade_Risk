"""Hard USD budget per scope, persistent across runs and resumes.

The ledger (<root>/ledger/<scope>.jsonl) is append-only: one line per HTTP attempt with what it is charged. Spent is
the sum of every line ever written, so a resumed or repeated run can never exceed the limit. A lock file stops two
processes from spending in one scope at once. Charges:
- a response with usage: its gross observed cost (all prompt tokens at the input price, answer and thinking tokens
  at the output price);
- an HTTP error status (429, 5xx, 4xx): 0 (no answer was produced), recorded;
- an attempt whose outcome is unknown (timeout or connection loss after sending): its worst case.
"""

import json
import math
import os
import time
from pathlib import Path


def usage_cost(usage: dict | None, price: dict) -> float:
    """Gross USD of one Gemini response: every prompt token at the full input price (implicitly cached tokens too:
    conservative), answer and thinking tokens at the output price."""
    u = usage or {}
    usd = ((u.get("prompt_tokens") or 0) * price["input"]
           + ((u.get("output_tokens") or 0) + (u.get("thinking_tokens") or 0)) * price["output"]) / 1e6
    return round(usd, 6)


def worst_case(body: dict, price: dict, budget_cfg: dict) -> float:
    """Upper bound of one request: every input character (system, contents, schema) as a token at chars_per_token,
    plus a margin, at the input price; plus output_cap_factor x max_output_tokens at the output price (in case the
    cap does not include thinking tokens)."""
    chars = len(json.dumps({"system": body["system"], "contents": body["contents"],
                            "schema": body["config"]["response_json_schema"]}))
    tokens_in = math.ceil(chars / budget_cfg["chars_per_token"] * (1 + budget_cfg["input_margin"]))
    tokens_out = budget_cfg["output_cap_factor"] * body["config"]["max_output_tokens"]
    return round((tokens_in * price["input"] + tokens_out * price["output"]) / 1e6, 6)


class Budget:
    def __init__(self, root: Path, scope: str, limit_usd: float):
        self.dir = Path(root) / "ledger"
        self.path = self.dir / f"{scope}.jsonl"
        self.lock = self.dir / f"{scope}.lock"
        self.scope, self.limit = scope, float(limit_usd)
        self._held = False

    def spent(self) -> float:
        if not self.path.exists():
            return 0.0
        return round(sum(json.loads(line)["usd"] for line in self.path.read_text().splitlines() if line.strip()), 6)

    def spent_by(self, field: str = "stage") -> dict:
        """Spent per value of a ledger field (stage: r1 / r2; kind: observed / worst_case_unknown_outcome / ...)."""
        out = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    out[str(r.get(field))] = round(out.get(str(r.get(field)), 0.0) + r["usd"], 6)
        return out

    def allows(self, worst_usd: float) -> bool:
        return self.spent() + worst_usd <= self.limit + 1e-12

    def charge(self, usd: float, **meta) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "scope": self.scope, "usd": round(usd, 6),
               **meta}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def __enter__(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit(f"budget scope {self.scope} is locked by another run ({self.lock}); if no run is "
                             f"active, remove the lock file by hand") from None
        os.write(fd, f"{os.getpid()} {time.time()}\n".encode())
        os.close(fd)
        self._held = True
        return self

    def __exit__(self, *exc):
        if self._held:
            self.lock.unlink(missing_ok=True)
            self._held = False
        return False
