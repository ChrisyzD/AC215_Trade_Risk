import httpx
from trade_risk_collector import gdelt, parse, storage

with httpx.Client(follow_redirects=True) as c:
    ts, data, lookback = gdelt.find_available(gdelt.latest_ts(c), c)

print("raw:", storage.save_raw(ts, data))
df = parse.parse_gkg(data, ts)
print("clean:", storage.save_clean(ts, df))
storage.append_run({"ts": ts, "status": "ok", "n_articles": len(df), "lookback": lookback})

print("cached bytes:", len(storage.load_raw(ts)))
import pandas as pd
print("reread shape:", pd.read_parquet(storage.clean_path(ts)).shape)