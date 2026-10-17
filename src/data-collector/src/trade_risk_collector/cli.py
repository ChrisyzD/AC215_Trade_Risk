"""Entry point! only one entry uv run collect --ts timestamp or --backfill start end"""

import argparse
import logging
import time
import httpx
from trade_risk_collector import config,gdelt,parse,storage

log = logging.getLogger(__name__)

def collect(ts:str, client:httpx.Client,data:bytes|None=None,lookback:int = 0)->str:
    """Workflow: Fetch->Archive->Parse->save one batch. Safe to re-run. Returns the run status"""
    start = time.monotonic()
    record = {"ts":ts,"lookback":lookback}
    if storage.clean_path(ts).exists():
        log.info("skip %s: already collected",ts)
        return "skipped"

    try:
        data = data or storage.load_raw(ts) or gdelt.fetch_gkg(ts,client)
        if data is None:
            record["status"] = "missing"
        else:
            storage.save_raw(ts,data)
            df = parse.parse_gkg(data,ts)
            storage.save_clean(ts,df)
            record |= {"status":"ok","n_articles":len(df)}
            log.info("collected %s:%d articles",ts,len(df))
    except Exception as e:
        record |= {"status":"error","error":repr(e)}
        raise
    finally:
        record["duration_s"] = round(time.monotonic() - start, 2)
        storage.append_run(record)
    return record["status"]

def backfill_range(start: str, end: str) -> list[str]:
    """All 15-min timestamps from start to end, inclusive, oldest first."""
    out, ts = [], end
    while ts >= start:
        out.append(ts)
        ts = gdelt.prev_ts(ts)
    return out[::-1]


def main() -> None:
    p = argparse.ArgumentParser(description="Collect GDELT GKG batches.")
    p.add_argument("--ts", default="latest",help="'latest' or a timestamp like 20261016183000")
    p.add_argument("--backfill",nargs=2,metavar=("START","END"), help="collect every batch in [START,END]")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    with httpx.Client(follow_redirects=True) as client:
        if args.backfill:
            for ts in backfill_range(*args.backfill):
                collect(ts, client)
        elif args.ts == "latest":
            ts = gdelt.latest_ts(client)
            for lookback in range(config.MAX_LOOKBACK + 1):
                if storage.clean_path(ts).exists():
                    log.info("skip %s: already collected", ts)
                    return
                data = storage.load_raw(ts) or gdelt.fetch_gkg(ts, client)
                if data is not None:
                    collect(ts, client, data, lookback)
                    return
                ts = gdelt.prev_ts(ts)
            raise SystemExit("no GKG batch available in lookback window")
        else:
            collect(args.ts, client)


if __name__ == "__main__":
    main()