"""Layer 2 with its I/O: one UTC day of layer 1's output -> Jev's answer, score and keep decision for every article.

Each run of a day is immutable (runs.py): processed/layer2/<YYYYMMDD>/runs/<run_id>/ gets scores.parquet (one row per
article layer 1 passed that day, kept or not: GKGRECORDID, dkey, scored, score, kept, the category probabilities,
trade_effect, the tags, the call's tokens and model) and manifest.json (the layer-1 run it read, with hashes; the
question set, its fingerprints and the model; the threshold and its version; counts; Jev calls and cost);
<YYYYMMDD>/CURRENT.json selects the run downstream reads. Downstream takes the kept articles from that layer-1 run's
articles.parquet. Layer 1 is read through its CURRENT.json, and only when its week is consistent
(steps.week_problems). Running a day again on the same layer-1 articles, questions, model and threshold keeps the
selected run instead of writing an identical one.

Jev's answers are cached per question-set fingerprint and model, then per calendar week, one file per day
(processed/layer2/jev/<fingerprint>-<model>/<monday>/<day>.jsonl), and looked up across the week: a day processed again
after layer 1 reran it pays only for articles the week has not seen. Each line records the question set, fingerprint
and model it was answered under, and only lines matching the current ones are reused, so changing the questions,
inputs or model asks again instead of reusing old answers. Files of the earlier layout (jev/<monday>/<day>.jsonl)
record no fingerprint: they are left on disk, logged, and never reused. Failed calls are not cached and are asked
again, up to JEV_PASSES passes. A run where some article still has no score is not published, and the selected run
stays as it was, unless allow_unscored: then those articles are kept, marked scored=false, and counted in the
manifest.

Each processed day rewrites its week's record, processed/layer2/weekly/<monday>.json: what was kept, the score
distribution, cost and alerts, for monitoring. An article's decision depends only on its own fields, the pinned Jev
model and the threshold version in config.
"""

import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor import config, layer1, layer2, runs, steps, student
from trade_risk_processor.jev_lab import client
from trade_risk_processor.steps import _now, _sha256, _write_json

log = logging.getLogger(__name__)


def day_dir(day: str) -> Path:
    return config.OUT2_DIR / day


def cache_root(identity: dict) -> Path:
    """The cache of one question-set fingerprint and model: processed/layer2/jev/<fingerprint>-<model>/."""
    return config.OUT2_DIR / "jev" / f"{identity['fingerprint']}-{identity['model']}"


def week_dir(monday: str, identity: dict | None = None) -> Path:
    return cache_root(identity or layer2.cache_identity()) / monday


def legacy_files(monday: str) -> list[Path]:
    """The week's cache files of the layout before cache identities (jev/<monday>/<day>.jsonl): their lines record no
    fingerprint, so which questions they answered cannot be shown, and they are never reused."""
    return sorted((config.OUT2_DIR / "jev" / monday).glob("*.jsonl"))


def _warn_legacy(monday: str) -> list[Path]:
    old = legacy_files(monday)
    if old:
        log.warning("%d Jev cache files of week %s in the old layout (%s) record no question-set fingerprint and are "
                    "not reused; their articles are asked again", len(old), monday,
                    old[0].parent.relative_to(config.DATA_DIR))
    return old


def weekly_path(monday: str) -> Path:
    return config.OUT2_DIR / "weekly" / f"{monday}.json"


def scorer(transport=None) -> dict:
    """Who scores, what a cached score must have been written under, and the keep threshold: Jev with the pinned
    questions and config.THRESHOLD, or the student with its model's run and its own threshold (config.LAYER2_SCORER)."""
    if config.LAYER2_SCORER == "student":
        m = student.model(transport)
        ident = student.identity(m)
        return {"name": "student", "identity": ident,
                "question_set": {"name": student.QUESTION_SET, "fingerprint": ident["fingerprint"],
                                 "score_source": layer2.score_source(), "model": ident["model"],
                                 "registry_version": m["version"], "kind": m["kind"], "url": config.STUDENT_URL},
                "threshold": {"value": m["threshold"], "version": m["run_id"], "budget": config.BUDGET}}
    ident = layer2.cache_identity()
    return {"name": "jev", "identity": ident,
            "question_set": {"name": config.LAYER2_SET, "fingerprint": ident["fingerprint"],
                             "score_source": layer2.score_source(), "model": ident["model"]},
            "threshold": {"value": config.THRESHOLD, "version": config.THRESHOLD_VERSION, "budget": config.BUDGET}}


def ask_student(f: pd.DataFrame, monday: str, cache: Path, identity: dict, transport=None) -> dict:
    """Scores for every article: the week's cache first, then one call per student.BATCH articles for the rest. The
    same record shape as ask(), so the table and the manifest are built the same way."""
    keys = [client.key(s) for s in layer2.states(f)]
    have = cached(monday, set(keys), identity)
    todo = {k: r for k, r in zip(keys, f.itertuples()) if k not in have}
    r = {"cached": len(set(keys) & have.keys()), "new_calls": 0, "failed_calls": 0, "new_tokens": 0, "passes": 0}
    if todo:
        scores, r["new_calls"] = student.score([student.article(x) for x in todo.values()], transport)
        r["passes"] = 1
        cache.parent.mkdir(parents=True, exist_ok=True)
        with cache.open("a", encoding="utf-8") as fh:
            for k, sc in zip(todo, scores):
                fh.write(json.dumps({"key": k, "answers": student.answers(sc), "tokens": 0, **identity}) + "\n")
        have = cached(monday, set(keys), identity)
    return r | {"records": have}


def run(first_day: str, last_day: str, allow_unscored: bool = False, call=None) -> list[dict]:
    """Every day from first_day to last_day, in order; stops at a day left unprocessed."""
    return [run_day(d, allow_unscored, call) for d in pd.date_range(first_day, last_day, freq="D").strftime("%Y%m%d")]


def current(day: str) -> tuple[Path, dict] | None:
    """Layer 2's selected run of the day (its folder and manifest), or None."""
    return runs.current(day_dir(day))


def articles(day: str) -> tuple[pd.DataFrame, dict]:
    """Layer 1's selected articles of the day (layer2.COLUMNS) and what identifies them: the run, its manifest's and
    file's hashes. Refuses a day whose week layer 1 left inconsistent."""
    cur = steps.current(day)
    if cur is None:
        hint = " (its output is in the layout before runs)" if runs.legacy(steps.day_dir(day)) else ""
        raise SystemExit(f"layer 1 has not processed {day}{hint}: run `processor layer1` for it first")
    d, m1 = cur
    sha = _sha256(d / "articles.parquet")
    if sha != m1["outputs"]["articles.parquet"]["sha256"]:
        raise SystemExit(f"{day}: layer 1's articles.parquet differs from its manifest; process layer 1's week again")
    problems = steps.week_problems(day)
    if problems:
        raise SystemExit(f"{day}: layer 1's week is inconsistent ({'; '.join(problems)}); process layer 1 again from "
                         f"Monday: processor layer1 {layer1.week_start(day)}000000 {steps.day_batches(day)[-1]}")
    f = pd.read_parquet(d / "articles.parquet", columns=list(layer2.COLUMNS))
    return f, {"day": day, "run_id": m1["run_id"], "path": str(d.relative_to(config.DATA_DIR)),
               "manifest_sha256": _sha256(d / runs.MANIFEST), "articles_sha256": sha, "articles": len(f)}


def cached(monday: str, keys: set[str], identity: dict | None = None) -> dict:
    """Cache records (answers, tokens, model, question_set, fingerprint) of these keys, from every day file of the
    week, written under this identity (the current one by default). Lines of another fingerprint or model, or with
    none recorded, are skipped and counted in a warning."""
    identity = identity or layer2.cache_identity()
    out, skipped = {}, 0
    for p in sorted(week_dir(monday, identity).glob("*.jsonl")):
        with p.open() as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec["key"] not in keys:
                    continue
                if client.compatible(rec, identity):
                    out[rec["key"]] = rec
                elif "answers" in rec:
                    skipped += 1
    if skipped:
        log.warning("week %s: %d cached Jev answers do not record fingerprint %s and model %s; not reused", monday,
                    skipped, identity["fingerprint"], identity["model"])
    return out


def ask(sts: list[dict], monday: str, cache: Path, call=None, identity: dict | None = None) -> dict:
    """Answers for every state: the week's cache first, then Jev, in passes over what is still missing. A chunk whose
    every call fails ends its pass (no credits, a bad key or an outage would fail the rest too); the next pass, after
    the wait, starts over, so an outage costs at most JEV_PASSES chunks of failed calls."""
    identity = identity or layer2.cache_identity()
    keys = [client.key(s) for s in sts]
    have = cached(monday, set(keys), identity)
    r = {"cached": len(set(keys) & have.keys()), "new_calls": 0, "failed_calls": 0, "new_tokens": 0, "passes": 0}
    for p in range(config.JEV_PASSES):
        todo = list({k: s for s, k in zip(sts, keys) if k not in have}.values())
        if not todo:
            break
        if p:
            time.sleep(config.JEV_RETRY_WAIT_S * 2 ** (p - 1))
        r["passes"] += 1
        for i in range(0, len(todo), config.JEV_CHUNK):
            c = client.ask(todo[i:i + config.JEV_CHUNK], layer2.SET.QUESTIONS, cache, config.JEV_CONCURRENCY, call,
                           identity)
            r["new_calls"] += c["new_calls"]
            r["failed_calls"] += c["errors"]
            r["new_tokens"] += c["tokens"]
            if c["new_calls"] and c["errors"] == c["new_calls"]:
                log.error("pass %d: every call of a chunk of %d failed; %d articles not sent in this pass", p + 1,
                          c["new_calls"], max(len(todo) - i - config.JEV_CHUNK, 0))
                break
        have = cached(monday, set(keys), identity)
    return r | {"records": have}


def plan(first_day: str, last_day: str, transport=None) -> dict:
    """Calls and cost a run of these days would need, from the cache as it is; nothing is scored. With the student
    the count is of articles (one call scores up to student.BATCH of them) and the cost is 0."""
    sc = scorer(transport)
    identity = sc["identity"]
    days, legacy = {}, set()
    for day in pd.date_range(first_day, last_day, freq="D").strftime("%Y%m%d"):
        f, _ = articles(day)
        keys = {client.key(s) for s in layer2.states(f)}
        monday = layer1.week_start(day)
        have = cached(monday, keys, identity)
        legacy.update(_warn_legacy(monday))
        days[day] = {"articles": len(f), "cached": len(have), "to_call": len(keys) - len(have)}
    n = sum(d["to_call"] for d in days.values())
    per_call = 0 if sc["name"] == "student" else config.TOKENS_PER_CALL
    return {"days": days, "to_call": n, "scorer": sc["name"], "tokens_per_call": per_call,
            "tokens": n * per_call, "usd": round(n * per_call * config.COST_PER_TOKEN, 2),
            "cache": str(cache_root(identity).relative_to(config.DATA_DIR)), "legacy_cache_files": len(legacy)}


def run_day(day: str, allow_unscored: bool = False, call=None, transport=None) -> dict:
    """Process one day into a new run and select it; or, when the selected run was made on the same layer-1 articles
    and settings and scored every article, keep it. A failed run leaves the selected one as it was. `call` is a fake
    Jev and `transport` a fake student API, for tests."""
    monday = layer1.week_start(day)
    sc = scorer(transport)               # once per day: the cache, the answers and the manifest all name the same one
    identity, question_set, threshold = sc["identity"], sc["question_set"], sc["threshold"]
    f, src = articles(day)
    # What the output depends on. The layer-1 run is named by its content, so a new layer-1 run with the same articles
    # does not make this one stale
    input_fp = runs.fingerprint({"layer1_articles_sha256": src["articles_sha256"], "question_set": question_set,
                                 "threshold": threshold, "allow_unscored": allow_unscored})
    cur = current(day)
    if (cur and cur[1].get("input_fingerprint") == input_fp and cur[1]["counts"]["unscored"] == 0
            and runs.valid(*cur)):
        log.info("%s: same layer-1 articles and settings as run %s; it stays selected", day, cur[1]["run_id"])
        write_week(monday)
        return cur[1]

    _warn_legacy(monday)
    if runs.legacy(day_dir(day)):
        log.warning("%s: output of the layout before runs (%s/manifest.json) is not used and is left on disk", day,
                    day_dir(day).relative_to(config.DATA_DIR))
    cache = week_dir(monday, identity) / f"{day}.jsonl"
    r = (ask_student(f, monday, cache, identity, transport) if sc["name"] == "student"
         else ask(layer2.states(f), monday, cache, call, identity))
    S = layer2.table(f, r["records"], threshold["value"], allow_unscored)
    if sc["name"] == "student":
        S["model"] = S["model"].fillna(identity["model"]).astype("string")
    unscored = int((~S["scored"]).sum())
    if unscored and not allow_unscored:
        kept = f"; run {cur[1]['run_id']} stays selected" if cur else ""
        raise SystemExit(f"{day}: {unscored:,} of {len(S):,} articles have no Jev score after {r['passes']} passes "
                         f"({r['failed_calls']:,} failed calls); no run is published{kept}. Run it again later "
                         "(answers so far are cached), or pass --allow-unscored to keep those articles unscored")
    run_id = runs.new_run_id()
    tmp = runs.begin(day_dir(day), run_id)
    try:
        S.to_parquet(tmp / "scores.parquet", index=False)
        tokens = int(S["tokens"].sum())
        manifest = {
            "day": day,
            "week_start": monday,
            "run_id": run_id,
            "created_at": _now(),
            "code_version": config.CODE_VERSION,
            "layer1": src,
            "scorer": sc["name"],
            "question_set": question_set,
            "threshold": threshold,
            "allow_unscored": allow_unscored,
            "input_fingerprint": input_fp,
            "counts": {"articles": len(S), "scored": len(S) - unscored, "unscored": unscored,
                       "kept": int(S["kept"].sum()), "kept_unscored": int((S["kept"] & ~S["scored"]).sum())},
            "jev": {"cached": r["cached"], "new_calls": r["new_calls"], "failed_calls": r["failed_calls"],
                    "passes": r["passes"], "new_tokens": r["new_tokens"],
                    "new_usd": round(r["new_tokens"] * config.COST_PER_TOKEN, 4), "tokens": tokens,
                    "usd": round(tokens * config.COST_PER_TOKEN, 4),
                    "cache": str(cache.relative_to(config.DATA_DIR))},
            "outputs": {"scores.parquet": {"rows": len(S), "sha256": _sha256(tmp / "scores.parquet")}},
        }
        runs.publish(day_dir(day), tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    c = manifest["counts"]
    log.info("%s: run %s on layer-1 run %s, %d articles, %d new Jev calls (%d failed), %d kept (%.1f%%)%s", day,
             run_id, src["run_id"], c["articles"], r["new_calls"], r["failed_calls"], c["kept"],
             100 * c["kept"] / max(c["articles"], 1), f", {unscored} unscored and kept" if unscored else "")
    write_week(monday)
    return manifest


def write_week(monday: str) -> dict:
    rec = week_record(monday)
    path = weekly_path(monday)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(path, rec)
    for a in rec["alerts"]:
        log.warning("week of %s: %s", monday, a)
    return rec


def stale(day: str, m: dict) -> bool:
    """Whether the layer-1 output this run read is no longer layer 1's selected one: other articles (by content, not
    by run or timestamp), or a layer-1 week left inconsistent. Layer 3 refuses a day whose layer-2 run is stale."""
    l1 = steps.current(day)
    if l1 is None or _sha256(l1[0] / "articles.parquet") != m["layer1"]["articles_sha256"]:
        return True
    return bool(steps.week_problems(day))


_stale = stale


def week_record(monday: str) -> dict:
    """The week so far, from its processed days: what was kept (the share to monitor), the score distribution and the
    threshold the week alone would have needed for the budget, categories, cost, and alerts."""
    days = [(pd.Timestamp(monday) + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]
    per_day, parts = {}, []
    for d in days:
        cur = current(d)
        if cur is None:
            continue
        rd, m = cur
        S = pd.read_parquet(rd / "scores.parquet", columns=["scored", "score", "kept", "category", "tokens", "model"])
        per_day[d] = {"run_id": m["run_id"], "layer1_run_id": m["layer1"]["run_id"],
                      "articles": len(S), "kept": int(S["kept"].sum()),
                      "kept_share": float(S["kept"].mean()) if len(S) else None,
                      "unscored": int((~S["scored"]).sum()), "threshold_version": m["threshold"]["version"],
                      "new_calls": m["jev"]["new_calls"], "new_usd": m["jev"]["new_usd"],
                      "stale": stale(d, m)}
        parts.append(S)
    A = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(
        {"scored": pd.Series(dtype=bool), "score": pd.Series(dtype=float), "kept": pd.Series(dtype=bool),
         "category": pd.Series(dtype="string"), "tokens": pd.Series(dtype="Int64"), "model": pd.Series(dtype="string")})
    sc = A.loc[A["scored"], "score"].to_numpy(dtype=float)
    n, kept, unscored = len(A), int(A["kept"].sum()), int((~A["scored"]).sum())
    tokens = int(A["tokens"].sum())
    models = sorted(set(A["model"].dropna()))
    rec = {"week_start": monday, "updated_at": _now(), "code_version": config.CODE_VERSION,
           "days_processed": sorted(per_day), "complete": len(per_day) == 7,
           "threshold": {"value": config.THRESHOLD, "version": config.THRESHOLD_VERSION, "budget": config.BUDGET},
           "articles": n, "kept": kept, "kept_share": kept / n if n else None, "unscored": unscored,
           "score_quantiles": {str(q): round(float(np.quantile(sc, q)), 4) for q in (0.5, 0.75, 0.88, 0.9, 0.95)}
           if len(sc) else {},
           "threshold_for_budget": round(layer2.threshold_for_share(sc, config.BUDGET), 4) if len(sc) else None,
           "category_shares": {str(k): float(v) for k, v in
                               A.loc[A["scored"], "category"].value_counts(normalize=True).items()},
           "tokens": tokens, "usd": round(tokens * config.COST_PER_TOKEN, 4),
           "new_calls": sum(d["new_calls"] for d in per_day.values()),
           "new_usd": round(sum(d["new_usd"] for d in per_day.values()), 4),
           "models": models, "days": per_day}
    alerts = []
    lo, hi = config.KEPT_SHARE_BAND
    if rec["complete"] and n and not lo <= rec["kept_share"] <= hi:
        alerts.append(f"kept {rec['kept_share']:.1%} of the week, outside {lo:.0%}-{hi:.0%}; the threshold the week "
                      f"alone needed for {config.BUDGET:.0%} was {rec['threshold_for_budget']:.3f}")
    if n and unscored / n > config.MAX_UNSCORED_SHARE:
        alerts.append(f"{unscored:,} articles ({unscored / n:.1%}) kept without a Jev score")
    odd = [m for m in models if m != client.MODEL and not m.startswith("jev-student/")]
    if odd:
        alerts.append(f"answers from {', '.join(odd)}, not the pinned {client.MODEL} or the student")
    if len({m.startswith("jev-student/") for m in models}) > 1:
        alerts.append("days of the week were scored by Jev and by the student")
    stale_days = [d for d, x in per_day.items() if x["stale"]]
    if stale_days:
        alerts.append(f"layer 1 changed since layer 2 processed {', '.join(stale_days)}: process them again")
    if len({x["threshold_version"] for x in per_day.values()}) > 1:
        alerts.append("days of the week were decided with different threshold versions")
    rec["alerts"] = alerts
    return rec
