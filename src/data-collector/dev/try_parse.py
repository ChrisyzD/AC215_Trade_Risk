import httpx
from trade_risk_collector import gdelt,parse

with httpx.Client(follow_redirects=True) as c:
    ts, data, lookback = gdelt.find_available(gdelt.latest_ts(c), c)
df = parse.parse_gkg(data, ts)
print(df.shape)
print(df["title"].isna().sum(), "missing titles")
print(df[["pub_time", "title"]].head())
print(df.dtypes[["pub_time", "batch_ts"]])
print(f"pub_time missing: {df['pub_time'].isna().mean():.0%}")