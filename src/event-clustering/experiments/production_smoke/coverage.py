"""Read-only coverage of published snapshots against the served story export (processor `stories` JSONL).

For each scope: how many served stories of that category have at least one mention (directly by story id, or via the
Layer 3 dedupe key when the mention's article lost the dedupe), how many mention articles have no served story, how
many articles span several clusters, and the largest clusters counted in served stories. Writes nothing but stdout.
"""

import argparse
import gzip
import json
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering import io, snapshot


def stories(path: Path) -> pd.DataFrame:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    rows = [r for r in rows if "meta" not in r]
    S = pd.DataFrame(rows)
    if not S["id"].is_unique:
        raise ValueError("duplicate story ids in the story export")
    return S


def dkeys(judgments: Path | None) -> dict[str, str]:
    if judgments is None:
        return {}
    J = pd.read_parquet(judgments, columns=["GKGRECORDID", "dkey"])
    return dict(zip(J["GKGRECORDID"], J["dkey"]))


def scope_report(home: Path, S: pd.DataFrame, dkey_of: dict[str, str], top: int = 5) -> dict:
    run, m = io.current(home)
    snapshot.validate(run, m)
    A = pd.read_parquet(run / "assignments.parquet")
    scope = m["scope"]
    served = S.set_index("id")
    served_scope = S[S["category"].eq(scope)]
    by_dkey = dict(zip(served["dkey"], served.index))
    art = A.drop_duplicates("article_id")[["article_id", "story_id"]].copy()
    art["direct"] = art["story_id"].isin(served.index)
    art["served_story"] = art["story_id"].where(art["direct"])
    via = art.loc[~art["direct"], "story_id"].map(lambda s: by_dkey.get(dkey_of.get(s)))
    art.loc[~art["direct"], "served_story"] = via
    art["via"] = art["direct"].map({True: "gkg", False: "dkey"}).where(art["served_story"].notna(), "none")
    art["category"] = art["served_story"].map(served["category"])
    A = A.merge(art[["article_id", "served_story"]], on="article_id")
    covered = set(art["served_story"].dropna())
    clusters_per_article = A.groupby("article_id")["cluster_id"].nunique()
    sizes = A.groupby("cluster_id").agg(mentions=("mention_id", "size"), articles=("article_id", "nunique"),
                                        served_stories=("served_story", "nunique")).sort_values("mentions",
                                                                                                ascending=False)
    return {
        "scope": scope, "run_id": m["run_id"], "complete_window": m["complete_window"],
        "mentions": len(A), "clusters": int(A["cluster_id"].nunique()), "singletons": int((sizes["mentions"] == 1).sum()),
        "mention_articles": len(art),
        "articles_by_join": art["via"].value_counts().to_dict(),
        "articles_in_other_category": int((art["category"].notna() & art["category"].ne(scope)).sum()),
        "served_stories_in_scope": len(served_scope),
        "served_stories_covered": len(covered & set(served_scope["id"])),
        "served_stories_uncovered": len(set(served_scope["id"]) - covered),
        "story_coverage": round(len(covered & set(served_scope["id"])) / max(len(served_scope), 1), 4),
        "multi_cluster_articles": int((clusters_per_article > 1).sum()),
        "largest_clusters": sizes.head(top).reset_index().to_dict("records"),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", type=Path, help="output root holding <scope>/<method>/CURRENT.json")
    p.add_argument("--stories", type=Path, required=True)
    p.add_argument("--judgments", type=Path, help="Layer 3 judgments.parquet of the day, for the dedupe-key join")
    p.add_argument("--method", default="bge-pretrained")
    a = p.parse_args()
    S, dk = stories(a.stories), dkeys(a.judgments)
    out = {"stories": {"path": str(a.stories), "n": len(S), "by_category": S["category"].value_counts().to_dict()},
           "scopes": [scope_report(a.results / s / a.method, S, dk) for s in ("policy", "disruption")
                      if (a.results / s / a.method / "CURRENT.json").exists()]}
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
