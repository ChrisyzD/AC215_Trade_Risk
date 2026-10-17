"""Talking to GDELT and find the latest batch timestamp and download GKG zips"""

import logging
from datetime import datetime, timedelta

import httpx

from trade_risk_collector import config

log = logging.getLogger(__name__)

def gkg_url(ts:str) -> str:
    """Timestamp -> dowanload URL of that GKG batch"""
    return f"{config.BASE_URL}/{ts}.gkg.csv.zip"

def prev_ts(ts:str) -> str:
    """The batch 15 minutes before ts"""
    t = datetime.strptime(ts,config.TS_FORMAT) - timedelta(minutes=config.BATCH_MINUTES)
    return t.strftime(config.TS_FORMAT)

def latest_ts(client: httpx.Client) -> str:
    """Read lastupdate.txt and return Newest GDELT timestamp"""
    resp = client.get(f"{config.BASE_URL}/lastupdate.txt",timeout = config.HTTP_TIMEOUT)
    resp.raise_for_status()
    url = resp.text.split()[-1]
    assert url.endswith(".gkg.csv.zip"),url
    return url.rsplit("/",1)[-1][:14] #first 14 is timestamp eg:20261016014500


def fetch_gkg(ts:str,client:httpx.Client) -> bytes | None:
    """Download GKG batch. Return None if GDELT hasn't published it (404)."""
    url = gkg_url(ts)
    resp = client.get(url,timeout=config.HTTP_TIMEOUT)
    if resp.status_code == 404:
        log.warning("GKG not published: %s", ts)
        return None
    resp.raise_for_status()
    log.info("Downloaded %s (%d bytes)",ts,len(resp.content))
    return resp.content

def find_available(ts:str,client:httpx.Client) -> tuple[str,bytes,int] | None:
    """Starting at ts, step back 15 min at a time until gkg batch exists.
    Returns (actual timestamp, zip_bytes, lookback) or None if nothing with MAX_LOOKBACK"""
    for lookback in range(config.MAX_LOOKBACK + 1):
        data = fetch_gkg(ts,client)
        if data is not None:
            return ts, data, lookback
        ts = prev_ts(ts)
    return None