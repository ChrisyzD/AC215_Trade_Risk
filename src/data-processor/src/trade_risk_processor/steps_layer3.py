"""Layer 3 with its I/O: one UTC day of what layer 2 kept -> each article's text, and Gemini's label and tags.

Each run of a day is immutable (runs.py): processed/layer3/<YYYYMMDD>/runs/<run_id>/ gets judgments.parquet (one row
per article layer 2 kept that day, relevant or not: what was read, the label, category, borderline type, the policy or
disruption fields, the call's model, version and tokens, and when the row became available), texts.parquet (the text
each call was sent, so a run is a complete record) and manifest.json (the layer-2 run and the layer-1 run it names,
with hashes; the prompt, its fingerprints and settings; fetch and call counts; cost). <YYYYMMDD>/CURRENT.json selects
the run downstream reads. Layer 2 is read through its CURRENT.json, and only when it is not stale against layer 1;
article fields come from the layer-1 run layer 2's manifest names. Running a day again on the same kept articles,
texts, prompt and settings keeps the selected run instead of writing an identical one.

Texts: the week's fetch log, processed/layer3/text/<monday>/<day>.jsonl (fulltext.py). A URL is fetched until it
works once, and a failed URL is retried on later runs of its day within a window; a run that gets a new text for an
article is a new run. Answers: processed/layer3/llm/<fingerprint>-<model>/<monday>/<day>.jsonl, looked up across the
week, reused only under the same fingerprint and model. Blocked and invalid answers are cached like answers; a call
that fails for a transient reason is not, and is asked again in up to LLM_PASSES passes. A run where some article
still has no answer is not published, unless allow_unjudged: those rows then have judge_status failed and no label.

Each processed day rewrites its week's record, processed/layer3/weekly/<monday>.json, with alerts.
"""

import hashlib
import json
import logging
import time
from collections import Counter
from pathlib import Path

import pandas as pd

from trade_risk_processor import config, fulltext, gemini, layer1, layer3, runs, steps, steps_layer2
from trade_risk_processor.steps import _now, _sha256, _write_json

log = logging.getLogger(__name__)


def day_dir(day: str) -> Path:
    return config.OUT3_DIR / day


def text_dir(monday: str) -> Path:
    return config.OUT3_DIR / "text" / monday


def cache_root(identity: dict) -> Path:
    """The answers of one prompt fingerprint and model: processed/layer3/llm/<fingerprint>-<model>/."""
    return config.OUT3_DIR / "llm" / f"{identity['fingerprint']}-{identity['model']}"


def week_dir(monday: str, identity: dict | None = None) -> Path:
    return cache_root(identity or layer3.cache_identity()) / monday


def weekly_path(monday: str) -> Path:
    return config.OUT3_DIR / "weekly" / f"{monday}.json"


def _rel(p: Path) -> str:
    return str(p.relative_to(config.DATA_DIR))


def run(first_day: str, last_day: str, allow_unjudged: bool = False, call=None, transport=None) -> list[dict]:
    """Every day from first_day to last_day, in order; stops at a day left unprocessed."""
    return [run_day(d, allow_unjudged, call, transport)
            for d in pd.date_range(first_day, last_day, freq="D").strftime("%Y%m%d")]


def current(day: str) -> tuple[Path, dict] | None:
    """Layer 3's selected run of the day (its folder and manifest), or None."""
    return runs.current(day_dir(day))


def articles(day: str) -> tuple[pd.DataFrame, dict]:
    """The articles layer 2 kept that day (layer3.COLUMNS, in layer 1's order) and what identifies them: layer 2's
    run and hashes, the kept set's hash, and the layer-1 run layer 2 read. Refuses a missing, changed or stale day."""
    cur = steps_layer2.current(day)
    if cur is None:
        hint = " (its output is in the layout before runs)" if runs.legacy(steps_layer2.day_dir(day)) else ""
        raise SystemExit(f"layer 2 has not processed {day}{hint}: run `processor layer2` for it first")
    d2, m2 = cur
    sha2 = _sha256(d2 / "scores.parquet")
    if sha2 != m2["outputs"]["scores.parquet"]["sha256"]:
        raise SystemExit(f"{day}: layer 2's scores.parquet differs from its manifest; process layer 2 again")
    rerun = f"processor layer2 {day}000000 {steps.day_batches(day)[-1]}"
    if steps_layer2.stale(day, m2):
        raise SystemExit(f"{day}: layer 1 changed since layer 2 processed it; process layer 2 again: {rerun}")
    p1 = config.DATA_DIR / m2["layer1"]["path"] / "articles.parquet"
    if not p1.exists() or _sha256(p1) != m2["layer1"]["articles_sha256"]:
        raise SystemExit(f"{day}: the layer-1 run layer 2 read ({m2['layer1']['run_id']}) is missing or changed")
    S = pd.read_parquet(d2 / "scores.parquet", columns=["GKGRECORDID", "kept", "category"])
    kept = S.loc[S["kept"], "GKGRECORDID"].tolist()
    f = pd.read_parquet(p1, columns=list(layer3.COLUMNS))
    f = f[f["GKGRECORDID"].isin(set(kept))].reset_index(drop=True)
    if len(f) != len(kept):
        raise SystemExit(f"{day}: {len(kept) - len(f)} articles layer 2 kept are not in layer 1's articles")
    kept_sha = hashlib.sha256("\n".join(sorted(kept)).encode()).hexdigest()
    rule = layer3.input_rule()
    if rule["mode"] == "us_policy":   # the backfill: only layer 2's policy articles that mention the US
        cat = S.set_index("GKGRECORDID")["category"]
        f = f[layer3.us_policy(f, pd.Series(f["GKGRECORDID"].map(cat).to_numpy(), index=f.index))]
        f = f.reset_index(drop=True)
    rule |= {"articles": len(f),
             "articles_sha256": hashlib.sha256("\n".join(sorted(f["GKGRECORDID"])).encode()).hexdigest()}
    return f, {"layer2": {"day": day, "run_id": m2["run_id"], "path": _rel(d2),
                          "manifest_sha256": _sha256(d2 / runs.MANIFEST), "scores_sha256": sha2, "kept": len(kept),
                          "kept_sha256": kept_sha, "threshold": m2["threshold"],
                          "allow_unscored": m2["allow_unscored"]},
               "layer1": {"run_id": m2["layer1"]["run_id"], "path": m2["layer1"]["path"],
                          "articles_sha256": m2["layer1"]["articles_sha256"]},
               "input": rule}


def texts(day: str, f: pd.DataFrame, transport=None, at=None) -> tuple[dict, dict]:
    """Each article's fetch attempt to use (fulltext.report: its URL's earliest ok attempt, else its latest failure),
    after fetching the URLs that are due. Returns it by GKGRECORDID, and the fetch counts."""
    monday = layer1.week_start(day)
    at = at or fulltext.now()
    logged = fulltext.read(sorted(text_dir(monday).glob("*.jsonl")))
    urls = list(dict.fromkeys(f["DocumentIdentifier"]))
    todo = [u for u in urls if fulltext.due(logged.get(u, []), at)]
    new = fulltext.fetch_all(todo, transport) if todo else []
    fulltext.append(text_dir(monday) / f"{day}.jsonl", new)
    for a in new:
        logged.setdefault(a["url"], []).append(a)
    out = {g: fulltext.report(logged.get(u, [])) for g, u in zip(f["GKGRECORDID"], f["DocumentIdentifier"])}
    stats = {"urls": len(urls), "due": len(todo), "attempted": len(new),
             "attempted_by_status": dict(Counter(a["status"] for a in new)),
             "full_text": sum(layer3.ok(t) for t in out.values()),
             "log": _rel(text_dir(monday) / f"{day}.jsonl")}
    return out, stats


def cached(monday: str, keys: set[str], identity: dict | None = None) -> dict:
    """Cache records of these keys from every day file of the week, written under this identity (the current one by
    default). Lines of another fingerprint or model are skipped and counted in a warning."""
    identity = identity or layer3.cache_identity()
    out, skipped = gemini.read(sorted(week_dir(monday, identity).glob("*.jsonl")), keys, identity)
    if skipped:
        log.warning("week %s: %d cached answers of another fingerprint or model are not reused", monday, skipped)
    return out


def ask(sts: list[dict], monday: str, cache: Path, call=None, identity: dict | None = None) -> dict:
    """Answers for every state: the week's cache first, then Gemini, in passes over what is still missing. A chunk
    whose every call fails ends its pass; a Fatal error (the API rejects the request) ends the day at once."""
    identity = identity or layer3.cache_identity()
    keys = [layer3.key(s) for s in sts]
    have = cached(monday, set(keys), identity)
    r = {"cached": len(set(keys) & have.keys()), "new_calls": 0, "failed_calls": 0, "passes": 0,
         "new_usage": layer3.zero_usage()}
    for p in range(config.LLM_PASSES):
        todo = list({k: s for s, k in zip(sts, keys) if k not in have}.values())
        if not todo:
            break
        if p:
            time.sleep(config.LLM_RETRY_WAIT_S * 2 ** (p - 1))
        r["passes"] += 1
        for i in range(0, len(todo), config.LLM_CHUNK):
            c = gemini.ask(todo[i:i + config.LLM_CHUNK], cache, identity, config.LLM_CONCURRENCY, call)
            r["new_calls"] += c["new_calls"]
            r["failed_calls"] += c["errors"]
            r["new_usage"] = layer3.add_usage(r["new_usage"], c["usage"])
            if c["fatal"]:
                raise SystemExit(f"Gemini rejected the request ({c['fatal']}); nothing more is asked. Check "
                                 f"GOOGLE_CLOUD_PROJECT ({config.GCP_PROJECT or 'unset'}), GOOGLE_CLOUD_LOCATION "
                                 f"({config.GCP_LOCATION}), `gcloud auth application-default login`, the role "
                                 f"roles/aiplatform.user, the model name ({identity['model']}), or GEMINI_API_KEY")
            if c["new_calls"] and c["errors"] == c["new_calls"]:
                log.error("pass %d: every call of a chunk of %d failed; %d articles not sent in this pass", p + 1,
                          c["new_calls"], max(len(todo) - i - config.LLM_CHUNK, 0))
                break
        have = cached(monday, set(keys), identity)
    return r | {"records": have}


def prompt_info(identity: dict) -> dict:
    return {"profile": config.LAYER3_PROFILE, "name": layer3.PROMPT.NAME, "fingerprint": identity["fingerprint"],
            "normalise_source": layer3.normalise_source(), **layer3.settings()}


def plan(first_day: str, last_day: str) -> dict:
    """URLs to fetch, calls and cost a run of these days would need, from the logs and the cache as they are. Nothing
    is fetched or called. An article whose URL is due counts as a call: its text may change."""
    identity = layer3.cache_identity()
    at = fulltext.now()
    days = {}
    for day in pd.date_range(first_day, last_day, freq="D").strftime("%Y%m%d"):
        f, _ = articles(day)
        monday = layer1.week_start(day)
        logged = fulltext.read(sorted(text_dir(monday).glob("*.jsonl")))
        due = {u for u in f["DocumentIdentifier"] if fulltext.due(logged.get(u, []), at)}
        sel = {g: fulltext.report(logged.get(u, [])) for g, u in zip(f["GKGRECORDID"], f["DocumentIdentifier"])}
        keys = [layer3.key(s) for s in layer3.states(f, sel)]
        have = cached(monday, set(keys), identity)
        to_call = len({k for k, u in zip(keys, f["DocumentIdentifier"]) if k not in have or u in due})
        days[day] = {"articles": len(f), "to_fetch": len(due), "cached": len(set(keys) & have.keys()),
                     "to_call": to_call}
    n = sum(d["to_call"] for d in days.values())
    price = config.PRICES.get(identity["model"], {"in": 0.0, "out": 0.0})
    usd = n * (config.TOKENS_IN_PER_CALL * price["in"] + config.TOKENS_OUT_PER_CALL * price["out"]) / 1e6
    return {"input": layer3.input_rule(), "days": days, "to_fetch": sum(d["to_fetch"] for d in days.values()),
            "to_call": n,
            "model": identity["model"], "prompt": identity["prompt"], "fingerprint": identity["fingerprint"],
            "tokens_in_per_call": config.TOKENS_IN_PER_CALL, "tokens_out_per_call": config.TOKENS_OUT_PER_CALL,
            "usd": round(usd, 2), "price_version": config.PRICE_VERSION,
            "cache": _rel(cache_root(identity))}


def run_day(day: str, allow_unjudged: bool = False, call=None, transport=None, at=None) -> dict:
    """Process one day into a new run and select it; or, when the selected run was made on the same kept articles,
    texts, prompt and settings and judged every article, keep it. A failed run leaves the selected one as it was."""
    monday = layer1.week_start(day)
    identity = layer3.cache_identity()   # once per day: the cache, the answers and the manifest all name the same one
    f, src = articles(day)
    sel, fetch = texts(day, f, transport, at)
    sts = layer3.states(f, sel)
    keys = [layer3.key(s) for s in sts]
    prompt = prompt_info(identity)
    # What the output depends on: the kept articles (by content), what each call is sent, the prompt and settings,
    # the post-processing. A new layer-2 run that keeps the same articles does not make this one stale
    input_fp = runs.fingerprint({"layer2_kept_sha256": src["layer2"]["kept_sha256"],
                                 "layer1_articles_sha256": src["layer1"]["articles_sha256"],
                                 "inputs_sha256": hashlib.sha256("\n".join(keys).encode()).hexdigest(),
                                 "prompt": prompt, "allow_unjudged": allow_unjudged,
                                 **({"input": src["input"]} if src["input"]["mode"] != "all" else {})})
    cur = current(day)
    if (cur and cur[1].get("input_fingerprint") == input_fp and cur[1]["counts"]["unjudged"] == 0
            and runs.valid(*cur)):
        log.info("%s: same kept articles, texts and prompt as run %s; it stays selected", day, cur[1]["run_id"])
        write_week(monday)
        return cur[1]

    if runs.legacy(day_dir(day)):
        log.warning("%s: output of the layout before runs is not used and is left on disk", day)
    have = cached(monday, set(keys), identity)
    to_call = len(set(keys) - have.keys())
    if to_call > config.LLM_MAX_NEW_CALLS_PER_DAY:
        raise SystemExit(f"{day}: {to_call:,} new Gemini calls, more than LLM_MAX_NEW_CALLS_PER_DAY "
                         f"({config.LLM_MAX_NEW_CALLS_PER_DAY:,}); check layer 2's output before raising it")
    cache = week_dir(monday, identity) / f"{day}.jsonl"
    r = ask(sts, monday, cache, call, identity)
    J = layer3.table(f, sel, keys, r["records"])
    unjudged = int((J["judge_status"] == "failed").sum())
    if unjudged and not allow_unjudged:
        kept = f"; run {cur[1]['run_id']} stays selected" if cur else ""
        raise SystemExit(f"{day}: {unjudged:,} of {len(J):,} articles have no Gemini answer after {r['passes']} "
                         f"passes ({r['failed_calls']:,} failed calls); no run is published{kept}. Run it again later "
                         "(answers so far are cached), or pass --allow-unjudged to publish them unjudged")
    T = layer3.texts_table(f, sel)
    run_id = runs.new_run_id()
    tmp = runs.begin(day_dir(day), run_id)
    try:
        J.to_parquet(tmp / "judgments.parquet", index=False)
        T.to_parquet(tmp / "texts.parquet", index=False)
        manifest = {
            "day": day,
            "week_start": monday,
            "run_id": run_id,
            "created_at": _now(),
            "code_version": config.CODE_VERSION,
            "layer2": src["layer2"],
            "layer1": src["layer1"],
            "input": src["input"],
            "prompt": prompt,
            "allow_unjudged": allow_unjudged,
            "input_fingerprint": input_fp,
            "fetch": fetch | {"ua": config.FETCH_UA, "robots_agent": config.FETCH_ROBOTS_AGENT,
                              "min_text_chars": config.MIN_TEXT_CHARS, "max_attempts": config.FETCH_MAX_ATTEMPTS,
                              "retry_window_h": config.FETCH_RETRY_WINDOW_H},
            "counts": counts(J),
            "llm": llm_stats(J, r, cache),
            "outputs": {name: {"rows": len(D), "sha256": _sha256(tmp / name)}
                        for name, D in (("judgments.parquet", J), ("texts.parquet", T))},
        }
        runs.publish(day_dir(day), tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    c = manifest["counts"]
    log.info("%s: run %s on layer-2 run %s, %d articles (%d full text), %d new Gemini calls (%d failed), "
             "%d relevant, %d borderline, %d none%s", day, run_id, src["layer2"]["run_id"], c["articles"],
             c["by_text_source"].get("full_text", 0), r["new_calls"], r["failed_calls"], c["relevant"],
             c["by_label"].get("borderline", 0), c["by_label"].get("none", 0),
             f", {unjudged} unjudged" if unjudged else "")
    write_week(monday)
    return manifest


def counts(J: pd.DataFrame) -> dict:
    ok = J["judge_status"] == "ok"
    rel = J["label"] == "relevant"
    return {"articles": len(J), "judged": int(ok.sum()), "unjudged": int((J["judge_status"] == "failed").sum()),
            "blocked": int((J["judge_status"] == "blocked").sum()),
            "invalid": int((J["judge_status"] == "invalid").sum()), "relevant": int(rel.sum()),
            "by_label": {str(k): int(v) for k, v in J.loc[ok, "label"].value_counts().items()},
            "by_category": {str(k): int(v) for k, v in J.loc[rel, "category"].value_counts().items()},
            "by_borderline_type": {str(k): int(v) for k, v in J["borderline_type"].value_counts().items()},
            "by_text_source": {str(k): int(v) for k, v in J["text_source"].value_counts().items()},
            "text_not_ok": int((J["text_source"].eq("full_text") & J["text_ok"].eq(False)).sum()),
            "repaired": int(J["repairs"].map(lambda x: bool(x) if isinstance(x, list) else False).sum())}


def _tokens(J: pd.DataFrame) -> dict:
    return {k: int(J[c].fillna(0).sum()) for k, c in (("in", "tokens_in"), ("cached", "tokens_cached"),
                                                       ("out", "tokens_out"), ("thought", "tokens_thought"))}


def _usd(J: pd.DataFrame) -> float:
    return float(sum(layer3.usd(m, *(int(g[c].fillna(0).sum()) for c in ("tokens_in", "tokens_cached", "tokens_out",
                                                                            "tokens_thought")))
                     for m, g in J.groupby(J["model"].fillna(""))))


def llm_stats(J: pd.DataFrame, r: dict, cache: Path) -> dict:
    u = r["new_usage"]
    model = layer3.settings()["model"]
    return {"cached": r["cached"], "new_calls": r["new_calls"], "failed_calls": r["failed_calls"],
            "passes": r["passes"], "tokens": _tokens(J), "usd": round(_usd(J), 4),
            "new_tokens": {"in": u["prompt"], "cached": u["cached"], "out": u["output"], "thought": u["thoughts"]},
            "new_usd": round(layer3.usd(model, u["prompt"], u["cached"], u["output"], u["thoughts"]), 4),
            "price_version": config.PRICE_VERSION,
            "models": sorted(set(J["model"].dropna())), "model_versions": sorted(set(J["model_version"].dropna())),
            "cache": _rel(cache)}


def write_week(monday: str) -> dict:
    rec = week_record(monday)
    path = weekly_path(monday)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(path, rec)
    for a in rec["alerts"]:
        log.warning("week of %s: %s", monday, a)
    return rec


def stale(day: str, m: dict) -> bool:
    """Whether the layer-2 output this run read is no longer layer 2's selected one by content (another kept set),
    or layer 2's selected run is itself stale against layer 1."""
    l2 = steps_layer2.current(day)
    if l2 is None:
        return True
    S = pd.read_parquet(l2[0] / "scores.parquet", columns=["GKGRECORDID", "kept"])
    kept = hashlib.sha256("\n".join(sorted(S.loc[S["kept"], "GKGRECORDID"])).encode()).hexdigest()
    return kept != m["layer2"]["kept_sha256"] or steps_layer2.stale(day, l2[1])


COLS = ["judge_status", "label", "category", "borderline_type", "text_source", "fetch_status", "text_ok",
        "text_chars", "model", "model_version", "tokens_in", "tokens_cached", "tokens_out", "tokens_thought"]
ALERT_MIN_ARTICLES = 50   # share alerts need at least this many articles in the week so far


def week_record(monday: str) -> dict:
    """The week so far, from its processed days: what was read and how, the labels, cost, versions, and alerts."""
    days = [(pd.Timestamp(monday) + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]
    per_day, parts, fps = {}, [], set()
    for d in days:
        cur = current(d)
        if cur is None:
            continue
        rd, m = cur
        J = pd.read_parquet(rd / "judgments.parquet", columns=COLS)
        per_day[d] = {"run_id": m["run_id"], "layer2_run_id": m["layer2"]["run_id"], "articles": len(J),
                      "input": (m.get("input") or {"mode": "all"})["mode"],
                      "relevant": m["counts"]["relevant"], "unjudged": m["counts"]["unjudged"],
                      "full_text": int((J["text_source"] == "full_text").sum()),
                      "new_calls": m["llm"]["new_calls"], "new_usd": m["llm"]["new_usd"],
                      "fingerprint": m["prompt"]["fingerprint"], "stale": stale(d, m)}
        fps.add(m["prompt"]["fingerprint"])
        parts.append(J)
    A = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLS)
    n = len(A)
    ok = A["judge_status"] == "ok"
    full = A["text_source"] == "full_text"
    terminal = int(A["judge_status"].isin(["blocked", "invalid"]).sum())
    unjudged = int((A["judge_status"] == "failed").sum())
    usd = _usd(A) if n else 0.0
    rec = {"week_start": monday, "updated_at": _now(), "code_version": config.CODE_VERSION,
           "days_processed": sorted(per_day), "complete": len(per_day) == 7, "articles": n,
           "full_text_share": float(full.mean()) if n else None,
           "fetch_status": {str(k): int(v) for k, v in A["fetch_status"].value_counts().items()},
           "text_not_ok_share": float((full & A["text_ok"].eq(False)).sum() / full.sum()) if full.any() else None,
           "median_text_chars": float(A.loc[full, "text_chars"].median()) if full.any() else None,
           "label_shares": layer3.shares(A.loc[ok, "label"]),
           "relevant_category_shares": layer3.shares(A.loc[ok & (A["label"] == "relevant"), "category"]),
           "borderline_type_shares": layer3.shares(A.loc[ok & (A["label"] == "borderline"), "borderline_type"]),
           "unjudged": unjudged, "blocked_or_invalid": terminal,
           "tokens": _tokens(A) if n else {}, "usd": round(usd, 4),
           "new_calls": sum(d["new_calls"] for d in per_day.values()),
           "new_usd": round(sum(d["new_usd"] for d in per_day.values()), 4),
           "models": sorted(set(A["model"].dropna())), "model_versions": sorted(set(A["model_version"].dropna())),
           "fingerprints": sorted(fps), "days": per_day}
    alerts = []
    if n >= ALERT_MIN_ARTICLES and rec["full_text_share"] < config.FETCH_OK_MIN_SHARE:
        alerts.append(f"full text for {rec['full_text_share']:.0%} of articles, below {config.FETCH_OK_MIN_SHARE:.0%}: "
                      "check the fetch statuses")
    if full.sum() >= ALERT_MIN_ARTICLES and rec["median_text_chars"] < 2 * config.MIN_TEXT_CHARS:
        alerts.append(f"median text length {rec['median_text_chars']:.0f} characters: the extractor may be broken")
    if n and unjudged / n > config.MAX_UNJUDGED_SHARE:
        alerts.append(f"{unjudged:,} articles ({unjudged / n:.1%}) published without a Gemini answer")
    if n and terminal / n > config.MAX_TERMINAL_SHARE:
        alerts.append(f"{terminal:,} answers ({terminal / n:.1%}) blocked or invalid")
    if usd > config.WEEK_BUDGET_USD:
        alerts.append(f"the week's answers cost ${usd:.2f} at list price, above ${config.WEEK_BUDGET_USD:.2f}")
    if len(rec["model_versions"]) > 1:
        alerts.append(f"answers from several model versions: {', '.join(rec['model_versions'])}")
    if len(fps) > 1:
        alerts.append(f"days of the week were judged with different prompts ({', '.join(sorted(fps))})")
    stale_days = [d for d, x in per_day.items() if x["stale"]]
    if stale_days:
        alerts.append(f"layer 2 changed since layer 3 processed {', '.join(stale_days)}: process them again")
    rec["alerts"] = alerts
    return rec
