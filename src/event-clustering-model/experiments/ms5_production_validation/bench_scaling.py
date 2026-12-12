"""B1: BGE encode + `online_best` clustering time and peak memory at window sizes n, in the production image.

Run one n per container (cpus 2, memory 2g, 2 threads) so the cgroup's memory.peak belongs to that n alone. Mention texts are
real descriptions (frozen research table + the 2026-10-12 production mentions), sampled with replacement to reach n; ids and
crawl times are synthetic. Timing only: the clusters are not evaluated. $0, no network.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_event_clustering import cluster, encoder


def peak() -> int | None:
    for p in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
        try:
            return int(Path(p).read_text())
        except (OSError, ValueError):
            pass
    return None


def rss() -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) * 1024
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pool", type=Path, nargs="+", required=True, help="parquet files with a description column")
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--seed", type=int, default=215)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    texts = pd.concat([pd.read_parquet(f, columns=["description"]) for f in a.pool])["description"].dropna().unique()
    rng = np.random.default_rng(a.seed)
    pick = rng.choice(len(texts), size=a.n, replace=a.n > len(texts))
    M = [{"mention_id": f"x{i:06d}:m00", "description": texts[j]} for i, j in enumerate(pick)]
    art = [f"a{i // 2:06d}" for i in range(a.n)]                    # ~2 mentions per article, as in production
    crawl = sorted(f"2026-10-{12 - (i % 7):02d}T{(i * 7) % 24:02d}:00:00Z" for i in range(a.n))
    t = {"start": time.monotonic()}
    model = encoder.load()
    t["load"] = time.monotonic()
    X = encoder.embed(model, M, "desc")
    t["encode"] = time.monotonic()
    order = cluster.stream_order(crawl, art, [0] * a.n)
    labels = cluster.online(X, order, art, 0.75, "best", 10, False)
    t["cluster"] = time.monotonic()
    row = {"n": a.n, "unique_texts_in_pool": int(len(texts)), "distinct_texts_used": int(len(set(pick))),
           "threads": int(__import__("torch").get_num_threads()),
           "load_s": round(t["load"] - t["start"], 2), "encode_s": round(t["encode"] - t["load"], 2),
           "cluster_s": round(t["cluster"] - t["encode"], 2), "total_s": round(t["cluster"] - t["start"], 2),
           "texts_per_s": round(a.n / (t["encode"] - t["load"]), 1), "clusters": len(set(labels)),
           "similarity_matrix_mb": round(a.n * a.n * 4 / 2**20, 1),
           "peak_rss_mb": round(rss() / 2**20, 1), "cgroup_memory_peak_mb": round((peak() or 0) / 2**20, 1)}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("a") as fh:
        fh.write(json.dumps(row) + "\n")
    print(json.dumps(row))


if __name__ == "__main__":
    main()
