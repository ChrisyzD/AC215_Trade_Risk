"""tuner: events -> profiles -> pairs -> label -> dataset -> train -> evaluate. Each step reads the previous step's
files under TUNER_WORK_DIR and writes its own; every model call is cached, so a step can be rerun at no cost."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trade_risk_tuning import chains, config, dataset, evaluate, events, llm, pairs, profiles, prompts, tune
from trade_risk_tuning.schema import Event, Judgment, Pair, Profile

log = logging.getLogger("tuner")


def W(name: str) -> Path:
    return config.WORK / name


def write_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r.model_dump() if hasattr(r, "model_dump") else r, ensure_ascii=False) + "\n")


def read_jsonl(path: Path, model=None) -> list:
    if not path.exists():
        raise SystemExit(f"{path} does not exist: run the step that writes it first")
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return [model.model_validate(r) for r in rows] if model else rows


def days_between(a: str, b: str) -> list[str]:
    d0, d1 = datetime.strptime(a, "%Y%m%d"), datetime.strptime(b, "%Y%m%d")
    return [(d0 + timedelta(days=i)).strftime("%Y%m%d") for i in range((d1 - d0).days + 1)]


def teacher() -> llm.Target:
    return llm.Target(model=config.TEACHER_MODEL, thinking=config.TEACHER_THINKING)


def student(which: str) -> tuple[llm.Target, str]:
    """(target, system instruction) of a model evaluated on the test pairs."""
    if which == "tuned":
        if not config.TUNED_ENDPOINT:
            raise SystemExit("set TUNER_ENDPOINT to the tuned model's endpoint (`tuner status` prints it)")
        return llm.Target(model=config.TUNED_ENDPOINT, location=config.SERVING_LOCATION,
                          base_url=config.SERVING_BASE_URL), prompts.STUDENT_SYSTEM
    if which == "base":
        return llm.Target(model=config.STUDENT_BASE), prompts.STUDENT_SYSTEM
    if which == "base_guideline":   # the untuned student given the whole guideline: what tuning has to beat
        return llm.Target(model=config.STUDENT_BASE), prompts.TEACHER_SYSTEM
    raise SystemExit(f"unknown model {which}")


# --- steps ----------------------------------------------------------------------------------------------------------

def cmd_events(a) -> None:
    evs = events.load(days_between(a.start, a.end))
    write_jsonl(W("events.jsonl"), evs)
    by_day: dict = {}
    for e in evs:
        by_day.setdefault(e.day, {"policy": 0, "disruption": 0})[e.category] += 1
    print(json.dumps({"events": len(evs), "by_day": by_day}, indent=1))


def cmd_profiles(a) -> None:
    evs = read_jsonl(W("events.jsonl"), Event)
    rng = random.Random(config.SEED)
    draws = [profiles.draw(i, evs, rng) for i in range(a.n)]
    target = llm.Target(model=config.WRITER_MODEL, temperature=0.9)
    items = [(llm.key(target, profiles.WRITER_SYSTEM, profiles.writer_prompt(d) + f" [{d['id']}]", "Written"),
              profiles.WRITER_SYSTEM, profiles.writer_prompt(d) + f" [{d['id']}]") for d in draws]
    if a.plan:
        print(json.dumps({"profiles": len(items), "model": target.model}, indent=1))
        return
    recs = llm.ask(target, items, profiles.Written, W("cache/writer.jsonl"))
    out = [profiles.build(d, recs[k]["answer"]) for d, (k, _, _) in zip(draws, items) if recs[k].get("answer")]
    out = [p for p in out if p.goods]
    write_jsonl(W("profiles.jsonl"), out)
    print(json.dumps({"profiles": len(out), "asked": len(items), **llm.cost(recs.values(), target.model)}, indent=1))


def cmd_pairs(a) -> None:
    evs = read_jsonl(W("events.jsonl"), Event)
    ps = read_jsonl(W("profiles.jsonl"), Profile)
    rng = random.Random(config.SEED)
    if a.max_events and len(evs) > a.max_events:   # a sample spread over every day, in order
        evs = sorted(rng.sample(evs, a.max_events), key=lambda e: (e.day, e.crawl_time))
    out = pairs.pick(evs, ps, rng)
    write_jsonl(W("pairs.jsonl"), out)
    from collections import Counter
    print(json.dumps({"events": len(evs), "profiles": len(ps), "pairs": len(out),
                      "by_reason": dict(Counter(p.reason for p in out))}, indent=1))


def cmd_chains(a) -> None:
    """Users one step away from training-day events (chains.py) and their pairs -> profiles_chain / pairs_chain."""
    evs = read_jsonl(W("events.jsonl"), Event)
    by_id = {e.id: e for e in evs}
    test_days = set(_manifest(a.like)["test_days"])
    pool = chains.eligible(evs, {e.day for e in evs} - test_days)
    rng = random.Random(config.SEED + 1)
    picked = rng.sample(pool, min(a.events, len(pool)))
    draws = chains.draws(picked, rng)
    target = llm.Target(model=config.WRITER_MODEL, temperature=0.9)
    items = [(llm.key(target, chains.SYSTEM, u, "ChainUser"), chains.SYSTEM, u)
             for u in (chains.prompt(d, by_id[d["event_id"]]) for d in draws)]
    if a.plan:
        print(json.dumps({"eligible_events": len(pool), "events": len(picked), "users": len(items),
                          "model": target.model}, indent=1))
        return
    recs = llm.ask(target, items, chains.ChainUser, W("cache/writer.jsonl"))
    users, prs = [], []
    for d, (k, _, _) in zip(draws, items):
        p = chains.build(d, recs[k]["answer"]) if recs[k].get("answer") else None
        if p:
            users.append(p)
            prs.append(chains.pair(p, d))
    write_jsonl(W("profiles_chain.jsonl"), users)
    write_jsonl(W("pairs_chain.jsonl"), prs)
    from collections import Counter
    print(json.dumps({"users": len(users), "asked": len(items), "by_chain": dict(Counter(p.reason for p in prs)),
                      **llm.cost([recs[k] for k, _, _ in items], target.model)}, indent=1))


def _optional(name: str, model) -> list:
    return read_jsonl(W(name), model) if W(name).exists() else []


def _loaded():
    """Events, users and pairs; the chain users and pairs are added when the chains step has run."""
    evs = {e.id: e for e in read_jsonl(W("events.jsonl"), Event)}
    ps = {p.id: p for p in read_jsonl(W("profiles.jsonl"), Profile) + _optional("profiles_chain.jsonl", Profile)}
    prs = [p for p in read_jsonl(W("pairs.jsonl"), Pair) + _optional("pairs_chain.jsonl", Pair)
           if p.event_id in evs and p.profile_id in ps]
    return evs, ps, prs


def _items(target: llm.Target, system: str, prs: list[Pair], evs: dict, ps: dict) -> list[tuple[str, str, str]]:
    out = []
    for p in prs:
        u = prompts.user_message(ps[p.profile_id], evs[p.event_id])
        out.append((llm.key(target, system, u, "Judgment"), system, u))
    return out


def cmd_label(a) -> None:
    evs, ps, prs = _loaded()
    if a.sample and a.sample < len(prs):   # a seeded random sample: pairs are stored event by event
        prs = random.Random(config.SEED).sample(prs, a.sample)
    if a.limit:
        prs = prs[: a.limit]
    t = teacher()
    items = _items(t, prompts.TEACHER_SYSTEM, prs, evs, ps)
    if a.plan:
        cached = llm.read_cache(W("cache/teacher.jsonl"))
        todo = sum(k not in cached for k, _, _ in items)
        per_in = len(prompts.TEACHER_SYSTEM) / 4 + 400   # ~4 characters per token; the pair adds about 400
        p_in, p_out = config.PRICES.get(t.model, (0, 0))
        print(json.dumps({"pairs": len(items), "to_call": todo, "model": t.model,
                          "usd_estimate": round(todo * (per_in * p_in + 400 * p_out) / 1e6, 2)}, indent=1))
        return
    recs = llm.ask(t, items, Judgment, W("cache/teacher.jsonl"))
    labels = {p.id: recs[k]["answer"] for p, (k, _, _) in zip(prs, items) if recs[k].get("answer")}
    write_jsonl(W("labels.jsonl"), [{"pair_id": k, **v} for k, v in labels.items()])
    from collections import Counter
    print(json.dumps({"labelled": len(labels), "of": len(items),
                      "outcomes": dict(Counter(recs[k]["outcome"] for k, _, _ in items)),
                      "by_relevance": dict(Counter(v["relevance"] for v in labels.values())),
                      **llm.cost([recs[k] for k, _, _ in items], t.model)}, indent=1))


def _labels() -> dict[str, dict]:
    return {r.pop("pair_id"): r for r in read_jsonl(W("labels.jsonl"))}


def cmd_dataset(a) -> None:
    evs, ps, prs = _loaded()
    # --like: the same test days and held-out users as an earlier dataset, so the two compare like for like
    like = _manifest(a.like) if a.like else None
    parts, held = dataset.split(prs, evs, list(ps.values()), a.test_days, a.held_out, a.val, config.SEED,
                                held_users=set(like["held_out_users"]) if like else None)
    ds_id = a.id or datetime.now(UTC).strftime("rel-%Y%m%dT%H%MZ")
    out = W(f"datasets/{ds_id}")
    repeat = {"indirect": a.repeat_indirect} if a.repeat_indirect > 1 else None
    stats = dataset.write(out, parts, ps, evs, _labels(), repeat)
    manifest = {"dataset_id": ds_id, "created_at": datetime.now(UTC).isoformat(),
                "guideline": prompts.GUIDELINE_VERSION, "teacher": config.TEACHER_MODEL,
                "teacher_thinking": config.TEACHER_THINKING, "seed": config.SEED, "test_days": held["test_days"],
                "held_out_users": held["held_out_users"], "splits": stats,
                "days": sorted({e.day for e in evs.values()}), "like": a.like,
                "repeat": repeat}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if a.upload:
        manifest["gcs"] = tune.upload(out, ds_id)
        (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps({k: manifest[k] for k in ("dataset_id", "splits", "test_days")} | {"gcs": manifest.get("gcs")},
                     indent=1))


def _manifest(ds_id: str) -> dict:
    return json.loads(W(f"datasets/{ds_id}/manifest.json").read_text())


def cmd_train(a) -> None:
    m = _manifest(a.dataset)
    if "gcs" not in m:
        raise SystemExit("upload the dataset first: tuner dataset --id ... --upload")
    job = tune.train(m["gcs"]["train"], m["gcs"]["val"], f"trade-risk-relevance-{a.dataset}", a.epochs, a.adapter,
                     a.lr, a.wait)
    print(json.dumps({"job": job.name, "state": str(job.state),
                      "endpoint": job.tuned_model.endpoint if job.tuned_model else None}, indent=1))


def cmd_status(a) -> None:
    print(json.dumps(tune.status(a.name), indent=1))


def cmd_evaluate(a) -> None:
    m = _manifest(a.dataset)
    evs, ps, _ = _loaded()
    rows = read_jsonl(W(f"datasets/{a.dataset}/test_pairs.jsonl"))
    if a.limit:
        rows = rows[: a.limit]
    prs = [Pair.model_validate({k: r[k] for k in ("id", "profile_id", "event_id", "reason")}) for r in rows]
    target, system = student(a.model)
    items = _items(target, system, prs, evs, ps)
    recs = llm.ask(target, items, Judgment, W(f"cache/eval-{a.model}.jsonl"), concurrency=a.concurrency)
    got = [(r["label"], recs[k].get("answer")) for r, (k, _, _) in zip(rows, items)]
    held = set(m["held_out_users"])
    report = {"dataset": a.dataset, "model": a.model, "target": target.model,
              "all": evaluate.metrics(got),
              "held_out_users": evaluate.metrics([g for g, r in zip(got, rows) if r["profile_id"] in held]),
              "calls": evaluate.calls([recs[k] for k, _, _ in items]),
              "cost": llm.cost([recs[k] for k, _, _ in items], target.model)}
    out = W(f"eval/{a.dataset}-{a.model}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


def cmd_export(a) -> None:
    """The last days' stories for the API, each with the card exactly as the student reads it, plus the student's
    instruction: the API renders only the user, so the two services cannot drift apart on the event's format."""
    import gzip
    evs = read_jsonl(W("events.jsonl"), Event)
    days = sorted({e.day for e in evs})[-a.days:]
    rows = [{"id": e.id, "day": e.day, "crawl_time": e.crawl_time, "title": e.title, "source": e.source, "url": e.url,
             "category": e.category, "label": e.label, "summary": e.summary, "sectors": e.sectors,
             "countries": sorted(e.countries()), "hs_codes": e.hs_codes, "stage": e.stage or e.disruption_status,
             "chokepoint": e.chokepoint if e.chokepoint not in (None, "none") else None,
             # what the API's matching reads (docs/matching/SPEC.md): who acts, on whom, with what, on which goods
             "dkey": e.dkey, "implementers": e.implementers, "affected": e.affected, "instrument": e.instrument,
             "direction": e.direction, "products": e.products, "effective_date": e.effective_date,
             "measure_name": e.measure_name, "disruption_type": e.disruption_type,
             "disruption_countries": e.disruption_countries, "place": e.place, "card": events.render(e)}
            for e in evs if e.day in days]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    head = {"student_system": prompts.STUDENT_SYSTEM, "guideline": prompts.GUIDELINE_VERSION, "days": days,
            "exported_at": datetime.now(UTC).isoformat()}
    with gzip.open(out, "wt") as fh:
        fh.write(json.dumps({"meta": head}) + "\n")
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps({"stories": len(rows), "days": days, "out": str(out)}, indent=1))


def cmd_review(a) -> None:
    """A sample of labelled pairs as CSV, for people to check the teacher: one row per pair, blank columns to fill."""
    evs, ps, prs = _loaded()
    labels = _labels()
    rng = random.Random(config.SEED)
    rows = [p for p in prs if p.id in labels]
    rows = rng.sample(rows, min(a.n, len(rows)))
    out = W("review.csv")
    with out.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["pair_id", "reason", "user", "event", "teacher_relevance", "teacher_urgency", "teacher_why",
                    "human_relevance", "human_urgency", "human_why_ok", "note"])
        for p in rows:
            j = labels[p.id]
            w.writerow([p.id, p.reason, prompts.render_profile(ps[p.profile_id]), events.render(evs[p.event_id]),
                        j["relevance"], j["urgency"], j["why"], "", "", "", ""])
    print(f"{len(rows)} pairs written to {out}")


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for noisy in ("httpx", "httpx2", "google_genai", "google.auth"):   # one line per request otherwise
        logging.getLogger(noisy).setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="tuner", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("events", help="layer 3's relevant and borderline stories of the days -> events.jsonl")
    s.add_argument("start", help="YYYYMMDD")
    s.add_argument("end", help="YYYYMMDD")
    s.set_defaults(fn=cmd_events)
    s = sub.add_parser("profiles", help="synthetic users grounded in the events -> profiles.jsonl")
    s.add_argument("--n", type=int, default=300)
    s.add_argument("--plan", action="store_true")
    s.set_defaults(fn=cmd_profiles)
    s = sub.add_parser("pairs", help="(user, event) pairs to label -> pairs.jsonl")
    s.add_argument("--max-events", type=int, default=1500)
    s.set_defaults(fn=cmd_pairs)
    s = sub.add_parser("label", help="the teacher's judgment of every pair -> labels.jsonl")
    s.add_argument("--plan", action="store_true")
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--sample", type=int, default=0, help="label a seeded random sample of this many pairs")
    s.set_defaults(fn=cmd_label)
    s = sub.add_parser("dataset", help="train / val / test JSONL in the tuning format")
    s.add_argument("--id")
    s.add_argument("--test-days", type=int, default=2)
    s.add_argument("--held-out", type=float, default=0.15)
    s.add_argument("--val", type=float, default=0.1)
    s.add_argument("--upload", action="store_true")
    s.add_argument("--like", help="reuse this dataset's held-out users (and so its test pairs)")
    s.add_argument("--repeat-indirect", type=int, default=1, help="write indirect train examples this many times")
    s.set_defaults(fn=cmd_dataset)
    s = sub.add_parser("chains", help="users one step away from training-day events -> profiles_chain, pairs_chain")
    s.add_argument("--like", required=True, help="the dataset whose test days are left out")
    s.add_argument("--events", type=int, default=500)
    s.add_argument("--plan", action="store_true")
    s.set_defaults(fn=cmd_chains)
    s = sub.add_parser("train", help="a supervised tuning job on Vertex AI")
    s.add_argument("--dataset", required=True)
    s.add_argument("--epochs", type=int, default=3)
    s.add_argument("--adapter", default="ADAPTER_SIZE_FOUR")
    s.add_argument("--lr", type=float, default=1.0)
    s.add_argument("--wait", action="store_true")
    s.set_defaults(fn=cmd_train)
    s = sub.add_parser("status", help="tuning jobs, their state and endpoints")
    s.add_argument("--name")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("evaluate", help="a model's answers on the test pairs against the teacher's")
    s.add_argument("--dataset", required=True)
    s.add_argument("--model", choices=["base", "base_guideline", "tuned"], required=True)
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--concurrency", type=int, default=config.CONCURRENCY)
    s.set_defaults(fn=cmd_evaluate)
    s = sub.add_parser("export", help="the last days' stories, as cards, for the API's /v2/stories")
    s.add_argument("--days", type=int, default=2)
    s.add_argument("--out", default=str(config.REPO / "src" / "api-service" / "seed" / "stories.jsonl.gz"))
    s.set_defaults(fn=cmd_export)
    s = sub.add_parser("review", help="a sample of labelled pairs as CSV, for a human check")
    s.add_argument("--n", type=int, default=100)
    s.set_defaults(fn=cmd_review)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
