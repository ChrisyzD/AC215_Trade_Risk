"""Is Vertex answering layer 3's calls? For backfill2026.sh, before it tries a day again: N calls at once, configured
exactly as layer 3's (system instruction, JSON schema, thinking level, safety settings; the deadline TIMEOUT_S, by
default LLM_TIMEOUT_S, as the guard's --timeout-s), on a made-up article, one attempt each; exit 0 if every one
answers, or if the only failures are 429s (free, and retried by layer 3) and at most half the calls. Appends a line
per call to LOG: time, model, ok or the error, seconds, input and output tokens.

    (cd src/data-processor && uv run --frozen python ../api-service/scripts/backfill2026_probe.py LOG [N [TIMEOUT_S]])

On 2026-12-02 from 14:38 UTC Vertex let most of layer 3's calls run into the 60-s deadline (504 DEADLINE_EXCEEDED)
while short plain calls answered in a second or two: a test has to look like the real calls. Its calls go outside the
guard's ledger (about 4,500 tokens in and 250 out each).
"""

import asyncio
import sys
import time
from datetime import datetime, timezone

from trade_risk_processor import config, gemini, layer3

ARTICLE = ("Title: US raises tariffs on steel imports from several countries\n"
           "URL: https://example.com/news/us-steel-tariffs\n\n"
           + "The Commerce Department said on Tuesday that tariffs on steel and aluminium imports would rise to 50% "
             "from next month under a new proclamation, affecting shipments from Canada, Mexico and the EU. " * 40)


async def one(client, cfg) -> tuple[bool, str]:
    t = time.monotonic()
    try:
        r = await client.aio.models.generate_content(model=config.LLM_MODEL, contents=ARTICLE, config=cfg)
        u = gemini.usage(r)
        return True, f"ok {time.monotonic() - t:.1f}s {u['prompt']} {u['output'] + u['thoughts']}"
    except Exception as e:
        return False, f"{type(e).__name__} {time.monotonic() - t:.1f}s {str(e)[:100]}"


async def main(log: str, n: int, timeout_s: float | None) -> int:
    config.LLM_TIMEOUT_S = timeout_s or config.LLM_TIMEOUT_S
    client, backend = gemini.make_client()
    if backend != "vertex":
        raise SystemExit(f"probe: the Gemini client's backend is {backend}, not vertex")
    cfg = gemini.generate_config(layer3.PROMPT)
    results = await asyncio.gather(*(one(client, cfg) for _ in range(n)))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(log, "a", encoding="utf-8") as fh:
        fh.writelines(f"{now} {config.LLM_MODEL} {line}\n" for _, line in results)
    failed = [line for ok, line in results if not ok]
    refused = [line for line in failed if "RESOURCE_EXHAUSTED" in line]
    # a 429 costs nothing and layer 3 asks again, so a few are no reason to wait; any other failure is
    if len(failed) > len(refused) or len(refused) > n // 2:
        worst = sorted(failed, key=lambda line: line in refused)[0]        # another error before a 429
        print(f"{len(failed)} of {n} test calls failed ({worst[:90]})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6,
                              float(sys.argv[3]) if len(sys.argv) > 3 else None)))
