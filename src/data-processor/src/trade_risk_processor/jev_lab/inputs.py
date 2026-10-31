"""What Jev sees for one article, and the layer-1 coarse rule. Same text handling as the dev experiments."""

import re

SLUG_JUNK = re.compile(r"\.(?:html?|php|aspx?|cms)$|[0-9]{5,}")

# Layer 1 adds these supply-chain disruption words to the old loose trade rule and the GDELT theme filter
# (written from 9/21 titles only). Matched on title + URL words. Copied from data-collector/dev/jev_v2_scope.py.
DISRUPTION_KW = re.compile(
    r"(?i)\b(?:hormuz|red sea|bab[- ]al[- ]mandab|suez|panama canal|strait|houthis?|blockade|shipping|freight|"
    r"tankers?|vessels?|cargo|ports?|bulkers?|containers?|container ship|maritime|pipelines?|refiner(?:y|ies)|crude|"
    r"diesel|petrol|gasoline|fuel|lng|natural gas|gas prices?|oil (?:prices?|supply|output|crunch|shock|sales|field|"
    r"exports?|imports?)|opec|drought|el ni[nñ]o|harvest|crops?|hurricanes?|typhoons?|cyclones?|floods?|wildfires?|"
    r"earthquakes?|shortages?|supply chains?|supply shock|disruptions?|outages?|shut(?:s|down)?|halts?|explosion|"
    r"blast|strikes? (?:at|by|shut|hit)|walkout|dockworkers?|longshore|rail strike|fertili[sz]ers?|rare earths?|"
    r"chips? shortage|semiconductors?|grain|wheat|corn|soybeans?|coffee|cocoa|rice|sugar|palm oil|copper|nickel|"
    r"lithium|cobalt|aluminium|aluminum|steel output|production (?:cut|fall|drop|halt))\b")


def slug(url) -> str:
    """https://site.com/news/2026/10/14/trump-waives-russia-sanctions-1234.html -> 'trump waives russia sanctions'"""
    if not isinstance(url, str):
        return ""
    parts = [p for p in url.split("?")[0].split("/")[3:] if p]
    words = SLUG_JUNK.sub(" ", " ".join(parts[-2:])).replace("-", " ").replace("_", " ")
    return " ".join(w for w in words.split() if not w.isdigit())[:200]


def names(field, n: int = 8, loc: bool = False) -> list[str]:
    """GKG 'a;b;c' list (Locations: '1#Name#CC#...') -> up to n distinct names."""
    if not isinstance(field, str):
        return []
    out = [(i.split("#")[1] if loc and "#" in i else i).strip() for i in field.split(";")]
    return list(dict.fromkeys(x for x in out if x))[:n]


# GKG theme families that describe actors, languages, species or parties, not what the article is about
THEME_JUNK = re.compile(r"^TAX_(?:FNCACT|WORLDLANGUAGES|ETHNICITY|RELIGION|WORLD(?:MAMMALS|BIRDS|FISH|REPTILES|INSECTS|"
                        r"AMPHIBIANS|SPIDERS)|POLITICAL_PARTY|MILITARY_TITLE|SPECIALDEATH|TERROR_GROUP|AIDGROUPS)")


def themes(field, n: int = 20) -> list[str]:
    """GKG Themes 'A;B;A;' -> up to n distinct theme codes in document order, without the THEME_JUNK families."""
    if not isinstance(field, str):
        return []
    out = dict.fromkeys(t.strip() for t in field.split(";") if t.strip() and not THEME_JUNK.match(t.strip()))
    return list(out)[:n]


def disruption_kw(title, url) -> bool:
    return bool(DISRUPTION_KW.search(f"{title or ''} {slug(url)}"))


def state(row: dict, fields) -> dict:
    """The Jev input for one article, limited to the fields a question set asks for. Missing fields are left out."""
    full = {"title": row.get("title"), "source": row.get("source"), "url_words": slug(row.get("url")),
            "locations": row.get("locations"), "organizations": row.get("organizations"),
            "date": str(row.get("crawl_time") or "")[:10] or None, "themes": row.get("themes")}
    return {f: full[f] for f in fields if full.get(f) not in (None, "", [])}
