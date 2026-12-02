"""Layer 3, Gemini on the text of what layer 2 keeps (experiments/layer3/PROMPTS.md). Pure functions, no I/O.

Each article layer 2 keeps is sent once: its title, source, date seen and URL words, with its fetched text capped at
TEXT_CAP characters, or, when no body could be fetched, its GKG card (the place and organisation names GDELT found;
place names, never FIPS codes). The prompt (layer3_prompts) asks for a label (relevant / borderline / none), the
category it has or would have (policy / disruption / none), a borderline type, and nested policy or disruption
fields. normalise() checks the answer against layer3_vocab and repairs what it safely can (country spellings, HS
codes, dates, fields that do not belong to the label), recording each repair. An article is relevant when its label
is relevant; borderline articles are kept in the output as their own class, for downstream to choose.

Like layer2.py, nothing here imports the evaluations: their repo-relative paths do not exist in the image.
"""

import hashlib
import inspect
import json
import re
from datetime import date

import pandas as pd

from trade_risk_processor import config, layer3_prompts
from trade_risk_processor.jev_lab import client
from trade_risk_processor.jev_lab.inputs import names, slug
from trade_risk_processor.layer3_vocab import ALL, EU, ISO2, ISO_FIXES, SECTORS

PROMPT = layer3_prompts.load(config.LAYER3_PROMPT)

COLUMNS = ("GKGRECORDID", "dkey", "title", "SourceCommonName", "DocumentIdentifier", "Locations", "Organizations",
           "crawl_time")   # what is read from layer 1's articles.parquet
POLICY = ("implementers", "affected", "instrument", "direction", "stage", "evidence", "products", "hs_codes",
          "effective_date", "announced_rate", "measure_name", "more_measures")   # announced_rate: prompts from v5
DISRUPTION = {"disruption_type": "disruption_type", "countries": "disruption_countries", "place": "place",
              "chokepoint": "chokepoint", "status": "disruption_status"}   # answer field -> column
TS = "datetime64[us, UTC]"
JUDGMENTS = {
    "GKGRECORDID": "string", "dkey": "string",
    # When: seen by GDELT, published (the page's own date), text fetched, answered; available_at is the latest of
    # them, the time from which the row may be used by anything as of a later date (point-in-time)
    "crawl_time": TS, "pub_date": "string", "fetched_at": TS, "judged_at": TS, "available_at": TS,
    # What the model read: the fetched text, or the GKG card when there was none
    "text_source": "string", "fetch_status": "string", "text_chars": "Int64", "text_sha256": "string",
    # The judgment: ok, or blocked / invalid (terminal answers), or failed (no answer: transient errors only)
    "judge_status": "string", "relevant": "boolean", "label": "string", "category": "string",
    "borderline_type": "string", "text_ok": "boolean", "note": "string", "summary": "string", "sectors": "object",
    "implementers": "object", "affected": "object", "instrument": "string", "direction": "string", "stage": "string",
    "evidence": "string", "products": "string", "hs_codes": "object", "effective_date": "string",
    "announced_rate": "Float64", "measure_name": "string", "more_measures": "boolean",
    "disruption_type": "string", "disruption_countries": "object", "place": "string", "chokepoint": "string",
    "disruption_status": "string",
    "repairs": "object",
    "model": "string", "model_version": "string",
    "tokens_in": "Int64", "tokens_cached": "Int64", "tokens_out": "Int64", "tokens_thought": "Int64",
}   # the columns of judgments.parquet, in order
TEXTS = {"GKGRECORDID": "string", "url": "string", "text_source": "string", "fetch_status": "string",
         "http_status": "Int64", "final_url": "string", "attempt_at": TS, "via": "string", "extractor": "string",
         "text_sha256": "string", "text": "string"}   # texts.parquet: what each article's call was sent


def settings() -> dict:
    """What a call depends on besides the prompt and the article (read now, not at import)."""
    return {"model": config.LLM_MODEL, "thinking": config.LLM_THINKING, "temperature": config.LLM_TEMPERATURE,
            "max_output_tokens": config.LLM_MAX_OUTPUT_TOKENS, "safety": "off", "text_cap": config.TEXT_CAP,
            "min_text_chars": config.MIN_TEXT_CHARS}


def fingerprint() -> str:
    return layer3_prompts.fingerprint(PROMPT, settings())


def profile_fingerprint(name: str) -> str:
    """The fingerprint a profile of config.LAYER3_PROFILES would have (its prompt, model and thinking level with the
    other settings as they are now): what its pin is checked against."""
    p = config.LAYER3_PROFILES[name]
    return layer3_prompts.fingerprint(layer3_prompts.load(p["prompt"]),
                                      settings() | {"model": p["model"], "thinking": p["thinking"]})


def cache_identity() -> dict:
    """What a cached answer must have been written under to be reused: the prompt's fingerprint and the model."""
    return {"prompt": PROMPT.NAME, "fingerprint": fingerprint(), "model": config.LLM_MODEL}


# --- what the model is sent ------------------------------------------------------------------------------------------

def ok(text: dict | None) -> bool:
    return bool(text) and text.get("status") == "ok"


def sent_text(text: dict | None) -> str | None:
    """The part of a fetched body that is sent: the first TEXT_CAP characters."""
    return text["text"][:config.TEXT_CAP] if ok(text) else None


def state(row, text: dict | None) -> dict:
    """One article's input: title, source, date seen, URL words, and the capped text; or, without a body, the place
    and organisation names of its GKG record. Empty fields are left out."""
    s = {"title": row.title, "source": row.SourceCommonName, "date": str(row.crawl_time)[:10] or None,
         "url_words": slug(row.DocumentIdentifier)}
    if ok(text):
        s["text"] = sent_text(text)
    else:
        s |= {"locations": names(row.Locations, loc=True), "organizations": names(row.Organizations)}
    return {k: v for k, v in s.items() if v not in (None, "", [])}


def states(f: pd.DataFrame, texts: dict) -> list[dict]:
    """One input per article row (COLUMNS), in order. texts: GKGRECORDID -> its URL's selected fetch attempt."""
    return [state(r, texts.get(r.GKGRECORDID)) for r in f.itertuples()]


key = client.key   # an input's cache key: a hash of exactly what is sent, as in layer 2


# --- what comes back -------------------------------------------------------------------------------------------------

def problem(a: dict) -> str | None:
    """A contradiction no repair can settle: a relevant or borderline article without a category. Such an answer is
    asked once more, then cached as invalid."""
    if a.get("label") in ("relevant", "borderline") and a.get("category") == "none":
        return f"label {a['label']} with category none"
    return None


def _clip(s, n: int) -> str | None:
    s = s.strip() if isinstance(s, str) else ""
    return s[:n] if s else None


def _codes(values, n: int, eu: bool, field: str, rep: list) -> list[str]:
    """ISO 3166-1 alpha-2 codes (and EU when allowed), fixed spellings, unknown codes dropped, at most n."""
    out = []
    for v in values or []:
        c = ISO_FIXES.get(str(v).strip().upper(), str(v).strip().upper())
        if c in ISO2 or (eu and c == EU):
            out.append(c)
        else:
            rep.append(f"{field}: dropped {v!r}")
    out = list(dict.fromkeys(out))
    if len(out) > n:
        rep.append(f"{field}: cut to {n}")
    return out[:n]


def _affected(values, rep: list) -> list[str]:
    if any(str(v).strip().upper() == ALL for v in values or []):
        if len(values) > 1:
            rep.append("affected: ALL with other codes")
        return [ALL]
    return _codes(values, 6, True, "affected", rep)


def _hs(values, rep: list) -> list[str]:
    """HS chapters (2 digits) or headings (4 digits); longer codes cut to the heading; chapters 01-97 except 77."""
    out = []
    for v in values or []:
        d = re.sub(r"\D", "", str(v))
        if len(d) > 4:
            rep.append(f"hs_codes: {v!r} cut to {d[:4]}")
            d = d[:4]
        if len(d) not in (2, 4) or not 1 <= int(d[:2]) <= 97 or int(d[:2]) == 77:
            rep.append(f"hs_codes: dropped {v!r}")
            continue
        out.append(d)
    out = list(dict.fromkeys(out))
    if len(out) > 6:
        rep.append("hs_codes: cut to 6")
    return out[:6]


def _date(v, rep: list) -> str | None:
    """YYYY-MM-DD or YYYY-MM, a real date; anything else is dropped."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            date.fromisoformat(s)
            return s
        if re.fullmatch(r"\d{4}-\d{2}", s) and 1 <= int(s[5:]) <= 12:
            return s
    except ValueError:
        pass
    rep.append(f"effective_date: dropped {v!r}")
    return None


def _rate(v, rep: list) -> float | None:
    """A duty rate in percent, from 0 (duty-free access under a trade deal) to 1000 (rates of 500% exist); anything
    else is dropped. Prompts before v5 do not ask for it: their answers have none."""
    if v is None or v == "":
        return None
    try:
        r = float(str(v).strip().rstrip("%"))
    except ValueError:
        r = float("nan")
    if not 0 <= r <= 1000:         # also false for nan
        rep.append(f"announced_rate: dropped {v!r}")
        return None
    return round(r, 2)


def normalise(a: dict) -> tuple[dict, list[str]]:
    """One answer as columns, and the repairs made: fields that do not belong to the label are dropped (a none has no
    category, sectors or summary; only a relevant policy article has policy fields, only a relevant disruption
    article disruption fields), country codes and HS codes are checked, dates parsed, free text clipped."""
    rep: list[str] = []
    label, cat = a["label"], a["category"]
    if label == "none" and cat != "none":
        rep.append(f"category {cat} dropped (label none)")
        cat = "none"
    bt = a.get("borderline_type")
    if label == "borderline" and bt is None:
        rep.append("borderline_type missing: other")
        bt = "other"
    elif label != "borderline" and bt is not None:
        rep.append("borderline_type dropped")
        bt = None
    sectors = list(dict.fromkeys(x for x in a.get("sectors") or [] if x in SECTORS))
    summary = _clip(a.get("summary"), 400)
    if label == "none" and (sectors or summary):
        rep.append("sectors and summary dropped (label none)")
        sectors, summary = [], None
    if len(sectors) > 3:
        rep.append("sectors: cut to 3")
        sectors = sectors[:3]
    out = {"label": label, "category": cat, "borderline_type": bt, "text_ok": bool(a.get("text_ok")),
           "note": _clip(a.get("note"), 300), "summary": summary, "sectors": sectors}
    out |= {f: None for f in POLICY} | {c: None for c in DISRUPTION.values()}
    pol, dis = a.get("policy"), a.get("disruption")
    if (label, cat) == ("relevant", "policy"):
        if pol:
            out |= {"implementers": _codes(pol.get("implementers"), 3, True, "implementers", rep),
                    "affected": _affected(pol.get("affected"), rep),
                    "instrument": pol.get("instrument"), "direction": pol.get("direction"), "stage": pol.get("stage"),
                    "evidence": pol.get("evidence"), "products": _clip(pol.get("products"), 120),
                    "hs_codes": _hs(pol.get("hs_codes"), rep), "effective_date": _date(pol.get("effective_date"), rep),
                    "announced_rate": _rate(pol.get("announced_rate"), rep),
                    "measure_name": _clip(pol.get("measure_name"), 120),
                    "more_measures": bool(pol.get("more_measures"))}
        else:
            rep.append("policy fields missing")
    elif pol:
        rep.append("policy fields dropped")
    if (label, cat) == ("relevant", "disruption"):
        if dis:
            out |= {"disruption_type": dis.get("disruption_type"),
                    "disruption_countries": _codes(dis.get("countries"), 4, False, "countries", rep),
                    "place": _clip(dis.get("place"), 120), "chokepoint": dis.get("chokepoint"),
                    "disruption_status": dis.get("status")}
        else:
            rep.append("disruption fields missing")
    elif dis:
        rep.append("disruption fields dropped")
    return out, rep


_POST = (problem, _clip, _codes, _affected, _hs, _date, _rate, normalise)


def normalise_source() -> str:
    """What the fingerprint leaves out: the post-processing and the codes it accepts. Pinned in config like layer 2's
    score source; a change makes a new run of every day without new calls."""
    spec = {"code": "".join(inspect.getsource(f) for f in _POST), "iso2": sorted(ISO2), "fixes": ISO_FIXES,
            "sectors": SECTORS}
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]


# --- the US-policy prefilter (LAYER3_INPUT=us_policy; the backfill only) ----------------------------------------------

# Case-sensitive: "US" must not match the pronoun. "America" not after Latin, South or Central
US_TITLE = re.compile(r"(?<![\w.])(?:U\.S\.(?:A\.)?|USA|US|United States|(?<!Latin )(?<!South )(?<!Central )America|"
                      r"Americans?|Washington|White House|Trump|USTR|Congress|Senate|Pentagon|Department of Commerce|"
                      r"Commerce (?:Department|Secretary|Finds)|Lutnick|Bessent|Greer|Rubio)(?![\w])")
US_ORG = re.compile(r"\b(?:united states|u s|us|usa|america|american|white house|congress|senate|pentagon|ustr|"
                    r"trade representative|department of commerce|commerce department|state department|"
                    r"department of state|treasury|federal reserve|customs and border|homeland security|"
                    r"bureau of industry|federal register|house of representatives)\b")


def mentions_us(title, locations, organizations) -> bool:
    """The title names the US or a US institution, a GKG location is in the US (FIPS code US, the same as ISO), or a
    GKG organization is a US one."""
    if isinstance(title, str) and US_TITLE.search(title):
        return True
    if isinstance(locations, str) and any(len(p := e.split("#")) > 2 and p[2] == "US" for e in locations.split(";")):
        return True
    return isinstance(organizations, str) and any(US_ORG.search(o.strip()) for o in organizations.split(";"))


def us_policy(f: pd.DataFrame, category: pd.Series) -> pd.Series:
    """Which kept articles the backfill sends to layer 3: layer 2's category is policy and the article mentions the
    US. On 2026-09-21, with the student's kept set and categories, it passed 358 of 1,307 and 143 of the 157 relevant
    policy articles with the US among the implementers (experiments/layer3/PROMPTS.md has the measurement)."""
    us = [mentions_us(t, loc, org) for t, loc, org in zip(f["title"], f["Locations"], f["Organizations"])]
    return pd.Series(us, index=f.index, dtype=bool) & category.reindex(f.index).eq("policy").fillna(False)


US_POLICY_VERSION = "us_policy-v1"   # bump when mentions_us or us_policy decide differently


def input_rule() -> dict:
    """What decides layer 3's input: the mode and, for us_policy, the rule's version and a hash of its patterns."""
    if config.LAYER3_INPUT == "all":
        return {"mode": "all"}
    pat = US_TITLE.pattern + "\n" + US_ORG.pattern
    return {"mode": config.LAYER3_INPUT, "rule": US_POLICY_VERSION,
            "rule_sha256": hashlib.sha256(pat.encode()).hexdigest()[:12]}


# --- the output ------------------------------------------------------------------------------------------------------

def usd(model, tokens_in, tokens_cached, tokens_out, tokens_thought) -> float:
    """List price of one call or of summed calls: uncached input, cached input, and output with thinking. 0 for a model
    without a price (a fake one)."""
    p = config.PRICES.get(model)
    if p is None:
        return 0.0
    return ((tokens_in - tokens_cached) * p["in"] + tokens_cached * p["cached_in"]
            + (tokens_out + tokens_thought) * p["out"]) / 1e6


def fields(rec: dict | None) -> dict:
    """What is stored of one cache record (outcome, answer, usage, model, ...): the normalised answer when it is ok."""
    if rec is None:
        return {"judge_status": "failed"}
    u = rec.get("usage") or {}
    base = {"judge_status": rec["outcome"], "judged_at": rec.get("answered_at"), "model": rec.get("model"),
            "model_version": rec.get("model_version"), "tokens_in": u.get("prompt", 0),
            "tokens_cached": u.get("cached", 0), "tokens_out": u.get("output", 0), "tokens_thought": u.get("thoughts", 0)}
    if rec["outcome"] != "ok":
        return base
    out, rep = normalise(rec["answer"])
    return base | out | {"relevant": out["label"] == "relevant", "repairs": rep}


def table(f: pd.DataFrame, texts: dict, keys: list[str], records: dict) -> pd.DataFrame:
    """judgments.parquet for the articles f: one row each, in order. texts: GKGRECORDID -> the fetch attempt reported
    (its URL's earliest ok attempt, else its latest); keys: each article's input key; records: key -> cache record."""
    rows = []
    for r, k in zip(f.itertuples(), keys):
        t = texts.get(r.GKGRECORDID)
        sent = sent_text(t)
        rows.append({"GKGRECORDID": r.GKGRECORDID, "dkey": r.dkey, "crawl_time": r.crawl_time,
                     "pub_date": t.get("pub_date") if ok(t) else None,
                     "fetched_at": t["attempt_at"] if ok(t) else None,
                     "text_source": "full_text" if ok(t) else "gkg_card",
                     "fetch_status": t["status"] if t else "not_fetched",
                     "text_chars": t.get("chars") if ok(t) else 0,
                     "text_sha256": hashlib.sha256(sent.encode()).hexdigest() if sent else None,
                     **fields(records.get(k))})
    J = pd.DataFrame(rows, index=range(len(f))).reindex(columns=list(JUDGMENTS))
    for c in ("fetched_at", "judged_at"):
        J[c] = pd.to_datetime(J[c], utc=True, format="ISO8601")
    J["crawl_time"] = pd.to_datetime(J["crawl_time"], utc=True)
    J["available_at"] = J[["crawl_time", "fetched_at", "judged_at"]].max(axis=1)
    for c in ("sectors", "implementers", "affected", "hs_codes", "disruption_countries", "repairs"):
        J[c] = [v if isinstance(v, list) else None for v in J[c]]
    J["relevant"] = J["relevant"].astype("boolean")
    return J.astype(JUDGMENTS)


def texts_table(f: pd.DataFrame, texts: dict) -> pd.DataFrame:
    """texts.parquet: per article, the URL, what the fetch gave, and the text sent (None for a card)."""
    rows = []
    for r in f.itertuples():
        t = texts.get(r.GKGRECORDID) or {}
        sent = sent_text(t)
        rows.append({"GKGRECORDID": r.GKGRECORDID, "url": r.DocumentIdentifier,
                     "text_source": "full_text" if sent else "gkg_card", "fetch_status": t.get("status", "not_fetched"),
                     "http_status": t.get("http_status"), "final_url": t.get("final_url"),
                     "attempt_at": t.get("attempt_at"), "via": t.get("via"), "extractor": t.get("extractor"),
                     "text_sha256": hashlib.sha256(sent.encode()).hexdigest() if sent else None, "text": sent})
    T = pd.DataFrame(rows, index=range(len(f))).reindex(columns=list(TEXTS))
    T["attempt_at"] = pd.to_datetime(T["attempt_at"], utc=True, format="ISO8601")
    return T.astype(TEXTS)


def shares(values: pd.Series) -> dict:
    v = values.dropna()
    return {str(k): float(x) for k, x in v.value_counts(normalize=True).sort_index().items()} if len(v) else {}


def zero_usage() -> dict:
    return {"prompt": 0, "cached": 0, "output": 0, "thoughts": 0}


def add_usage(a: dict, b: dict | None) -> dict:
    return {k: a.get(k, 0) + int((b or {}).get(k) or 0) for k in zero_usage()}
