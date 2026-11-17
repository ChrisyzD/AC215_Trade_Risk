"""The frozen inputs of the layer-3 evaluation: each week's layer-2 kept set in a frozen random order, and the texts
fetched once for the first N_FETCH rows of that order and for the human-audited articles in the set.

A sample is a prefix of the order, so its size can be chosen after the texts are frozen and it is still a simple
random sample of the kept set (weight N / n per row). The texts are fetched with the processor's own fulltext.py, the
way production fetches them, except that the eval keeps the raw pages and fetches weeks after publication (recorded
per attempt as attempt_at; production fetches the next day).
"""

import gzip
import hashlib
import time

import numpy as np
import pandas as pd

from trade_risk_processor import fulltext, layer3
from trade_risk_processor.layer1_eval import frame, manifest
from trade_risk_processor.layer2_eval import config as l2c
from trade_risk_processor.layer2_eval import data as l2d
from trade_risk_processor.layer3_eval import config

KEPT_COLUMNS = ["row_id", "GKGRECORDID", "order", "score", "jev_category", "audit_id"]


def build_kept(week: str) -> tuple[pd.DataFrame, dict]:
    """The rows of the week's layer-1 pass set that v2_mean's frozen full scores keep at the production threshold, in
    a random order drawn from (SEED, week), with the audit id of Cindy's human-audited articles among them."""
    path = l2c.scores_path(config.L2_SET, config.L2_FINGERPRINT, week, "full")
    manifest.require(path)
    S = pd.read_parquet(path)
    P = l2d.load_passset(week)
    if set(S["row_id"]) != set(P["row_id"]):
        raise SystemExit(f"{week}: {config.L2_SET}'s full scores do not cover exactly the layer-1 pass set")
    K = S.loc[S["score"] >= config.L2_THRESHOLD, ["row_id", "score", "tag_category"]]
    K = K.sort_values("row_id").reset_index(drop=True).rename(columns={"tag_category": "jev_category"})
    meta = frame.load_rows(week, ["GKGRECORDID", "DocumentIdentifier"], K["row_id"])
    K["GKGRECORDID"] = meta["GKGRECORDID"].to_numpy()
    K["order"] = np.random.default_rng([config.SEED, int(week)]).permutation(len(K))
    H = pd.read_csv(config.HUMAN_GOLD)
    H = H[H["week"].astype(str) == week]
    audit = dict(zip(H["url"], H["audit_id"]))
    K["audit_id"] = [audit.get(u) for u in meta["DocumentIdentifier"]]
    K = K[KEPT_COLUMNS].astype({"audit_id": "string"})
    info = {"kind": "l3_kept_set", "week": week, "rows": len(K), "pass_set": len(P),
            "kept_share": round(len(K) / len(P), 4), "layer2": {"set": config.L2_SET,
                                                                "fingerprint": config.L2_FINGERPRINT,
                                                                "threshold": config.L2_THRESHOLD},
            "order_seed": [config.SEED, int(week)], "audit_rows": int(K["audit_id"].notna().sum()),
            "jev_category": {str(k): int(v) for k, v in K["jev_category"].value_counts().items()}}
    return K, info


def load_kept(week: str) -> pd.DataFrame:
    manifest.require(config.kept_path(week))
    return pd.read_parquet(config.kept_path(week))


def fetched_rows(K: pd.DataFrame, n: int) -> pd.DataFrame:
    """The rows whose texts are fetched: the first n of the order, and every audited row."""
    return K[(K["order"] < n) | K["audit_id"].notna()].sort_values("order").reset_index(drop=True)


def articles(week: str, row_ids) -> pd.DataFrame:
    """The frame fields layer3.state reads, for these rows (indexed by row_id, in the order given)."""
    return frame.load_rows(week, list(config.FRAME_COLUMNS), row_ids)


def fetch_texts(week: str, n: int, transport=None, wait_s: float | None = None) -> tuple[pd.DataFrame, dict]:
    """Fetch the texts of the week's fetched rows: one pass over every URL, then, after a wait, one more over those
    whose failure was transient. Raw pages are written gzipped to html_dir (named by the page's SHA-256). Returns one
    row per attempt (fulltext's fields, without the page, plus html_sha256) and the counts."""
    K = load_kept(week)
    rows = fetched_rows(K, n)
    urls = list(dict.fromkeys(articles(week, rows["row_id"])["DocumentIdentifier"]))
    first = fulltext.fetch_all(urls, transport, keep_html=True)
    again = [a["url"] for a in first if fulltext.transient(a)]
    if again:
        time.sleep(config.FETCH_RETRY_WAIT_S if wait_s is None else wait_s)
    second = fulltext.fetch_all(again, transport, keep_html=True) if again else []
    out = config.html_dir(week)
    out.mkdir(parents=True, exist_ok=True)
    recs = []
    for a in first + second:
        html = a.pop("html", None)
        a["html_sha256"] = None
        if html:
            a["html_sha256"] = hashlib.sha256(html).hexdigest()
            p = out / f"{a['html_sha256']}.html.gz"
            if not p.exists():
                p.write_bytes(gzip.compress(html, mtime=0))
        recs.append(a)
    T = pd.DataFrame(recs)
    chosen = {u: fulltext.report(g.to_dict("records")) for u, g in T.groupby("url")}
    ok = [a for a in chosen.values() if layer3.ok(a)]
    chars = pd.Series([a["chars"] for a in ok], dtype=float)
    info = {"kind": "l3_texts", "week": week, "rows": len(T), "fetched_rows": len(rows), "urls": len(urls),
            "n_prefix": n, "audit_rows": int(rows["audit_id"].notna().sum()), "passes": 2 if again else 1,
            "retried": len(again), "extractor": fulltext.extractor(), "ua": fulltext.config.FETCH_UA,
            "status_first_pass": {str(k): int(v) for k, v in pd.Series([a["status"] for a in first]).value_counts().items()},
            "status_used": {str(k): int(v) for k, v in pd.Series([a["status"] for a in chosen.values()]).value_counts().items()},
            "ok_share": round(len(ok) / len(urls), 4) if urls else None,
            "chars_quantiles": {str(q): float(chars.quantile(q)) for q in (0.1, 0.5, 0.9)} if len(chars) else {},
            "truncated_share": round(float((chars > layer3.config.TEXT_CAP).mean()), 4) if len(chars) else None}
    return T, info


def load_texts(week: str) -> pd.DataFrame:
    manifest.require(config.texts_path(week))
    return pd.read_parquet(config.texts_path(week))


def chosen_texts(week: str) -> dict[str, dict]:
    """url -> the attempt an article of that URL is judged on (fulltext.report over the frozen attempts)."""
    T = load_texts(week)
    return {u: fulltext.report([{k: (None if pd.isna(v) else v) if not isinstance(v, (list, dict)) else v
                                 for k, v in r.items()} for r in g.to_dict("records")])
            for u, g in T.groupby("url")}
