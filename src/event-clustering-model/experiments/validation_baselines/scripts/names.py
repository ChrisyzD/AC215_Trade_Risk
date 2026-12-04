"""Human-readable configuration names shared by every script of this experiment."""

ALGORITHM = {"online_best": "online_best_link", "online_mean": "online_mean_link", "average": "average_linkage"}
SAME_ARTICLE = {False: "same_article_allowed", True: "same_article_blocked"}


def bge_name(algorithm: str, threshold: float, same_article: bool) -> str:
    """same_article_blocked: two mentions of one article are never put in one cluster; allowed: no such constraint."""
    return f"{ALGORITHM[algorithm]}_threshold_{threshold:.3f}_{SAME_ARTICLE[same_article]}"
