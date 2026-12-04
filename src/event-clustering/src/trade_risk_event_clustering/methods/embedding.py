"""BGE and Fine-tuned BGE: the same code, another encoder."""

from trade_risk_event_clustering import cluster


def run(M: list[dict], X, config: dict) -> dict[str, str]:
    """mention id -> cluster id. config: algorithm (online_best, online_mean, average), threshold, k, same_article."""
    art = [m["article_id"] for m in M]
    if config["algorithm"] == "average":
        lab = cluster.average_linkage(X, art, config["threshold"], config["same_article"])
    else:
        order = cluster.stream_order([m["crawl_time"] for m in M], art, [m["mention_index"] for m in M])
        lab = cluster.online(X, order, art, config["threshold"], config["algorithm"].removeprefix("online_"),
                             config.get("k", 10), config["same_article"])
    return cluster.names([m["mention_id"] for m in M], lab)
