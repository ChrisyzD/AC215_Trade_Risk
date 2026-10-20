import time
from pathlib import Path

import pandas as pd
from typesafe_sdk import Choice, Noul, TypeSafeClient


COLS = ["DocumentIdentifier", "title", "V2Themes", "V2Locations", "V2Organizations"]


def load_candidates() -> pd.DataFrame:
    """Rule filter: GDELT trade theme AND a trade word in the title, deduped by title."""
    files = sorted(Path("data/clean/gkg").glob("*.parquet"))
    df = pd.concat([pd.read_parquet(f, columns=COLS) for f in files], ignore_index=True)
    is_trade = df["V2Themes"].fillna("").str.contains("WB_698_TRADE")
    has_kw = df["title"].fillna("").str.contains(
        r"tariff|export|import|customs|trade deal|trade war", case=False
    )
    return df[is_trade & has_kw].drop_duplicates("title").reset_index(drop=True)


def short_list(field, n: int = 8) -> list[str]:
    """'Name,123;Name,456;...' -> first n unique names. Empty/NaN -> []."""
    if not isinstance(field, str):
        return []
    names = [item.split(",")[0].split("#")[1] if "#" in item else item.split(",")[0]
             for item in field.split(";") if item]
    return list(dict.fromkeys(names))[:n]


QUESTIONS = {
    "topic": Choice(
        instructions="What is this news article mainly about?",
        criteria={
            "tariff_policy": "A government trade measure: tariffs, duties, quotas, anti-dumping, export controls, or a trade deal, whether proposed, announced, or in effect.",
            "trade_business": "Trade-related economic or business news without a specific government measure, e.g. export volumes, sourcing, prices.",
            "not_trade": "Not about international trade, e.g. sports trades, stock trading, unrelated politics.",
        },
    ),
    "involves_us": Noul(instructions="The United States is one of the parties directly involved."),
}


client = TypeSafeClient()
cand = load_candidates()
rows = []
start = time.perf_counter()

for _, row in cand.iterrows():
    state = {
        "title": row["title"],
        "locations": short_list(row["V2Locations"]),
        "organizations": short_list(row["V2Organizations"]),
    }
    r = client.system_one(state=state, questions=QUESTIONS)
    topic = r.answers["topic"]
    rows.append({
        "title": row["title"][:70],
        "topic": topic.choice,
        "topic_conf": round(topic.confidence, 2),
        "involves_us": round(r.answers["involves_us"].noul, 2),
        "url": row["DocumentIdentifier"],
    })

elapsed = time.perf_counter() - start
out = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(out.drop(columns="url").to_string())
print(f"\n{len(out)} articles in {elapsed:.1f}s ({elapsed / len(out):.2f}s each)")
print(out["topic"].value_counts().to_string())

Path("data/dev").mkdir(parents=True, exist_ok=True)
out.to_csv("data/dev/jev_titles.csv", index=False)