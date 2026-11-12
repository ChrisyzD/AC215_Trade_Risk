"""Entry point: uv run layer3-eval <command>. See experiments/layer3/README.md.

    kept           freeze each week's layer-2 kept set in a random order (no network)
    fetch          fetch and freeze the texts of a week's first --n rows and its audited rows (network; no API cost)
    label-batches  write a labelling round's blind batches (rows --start..--stop of the week's order, --audit adds the
                   audited rows) into --workdir, and its private map
    label-record   record one batch's labeller: model, effort, tokens, tool uses, time (models.json)
    label-check    check every batch's output so far, and copy the round's workdir to the data dir
    label-ingest   check every batch, then freeze the round's labels
    plan           Gemini calls and cost a variant's run would need on a week's labelled rows (no calls)
    run            ask Gemini (paid: shows the plan, needs --yes); the test week only with --final
    eval           a variant's judgments against the reference labels: rates with intervals, fields, cost
    compare        two variants on the same rows: paired differences
    status         what is frozen so far

A variant is "prompt[,model=M][,thinking=T][,card][,repeat]", e.g. v1, v1,model=gemini-3.8-flash,thinking=LOW,
v1,card (the GKG card instead of the text: what the text adds), v1,repeat (a second independent run: the noise floor).
"""

import argparse
import json
import shutil
from pathlib import Path

from trade_risk_processor.layer1_eval import manifest
from trade_risk_processor.layer3_eval import config, data, label, report, run


def cmd_kept(a) -> None:
    for week in a.weeks or config.WEEKS:
        path = config.kept_path(week)
        manifest.guard(path)
        K, info = data.build_kept(week)
        path.parent.mkdir(parents=True, exist_ok=True)
        K.to_parquet(path, index=False)
        print(json.dumps(manifest.register(path, **info), indent=1))


def cmd_fetch(a) -> None:
    path = config.texts_path(a.week)
    manifest.guard(path)
    T, info = data.fetch_texts(a.week, a.n)
    path.parent.mkdir(parents=True, exist_ok=True)
    T.to_parquet(path, index=False)
    print(json.dumps(manifest.register(path, **info), indent=1))


def labelled_rows(week: str) -> set[int]:
    """Rows of the week that a frozen labelling round already holds."""
    import pandas as pd
    done = set()
    for p in sorted((config.root() / "labels").glob("*.parquet")):
        manifest.require(p)
        L = pd.read_parquet(p, columns=["week", "row_id"])
        done |= set(L.loc[L["week"].astype(str) == week, "row_id"].astype(int))
    return done


def cmd_label_batches(a) -> None:
    K = data.load_kept(a.week)
    rows = K[(K["order"] >= a.start) & (K["order"] < a.stop)]
    if a.audit:
        rows = K[K.index.isin(rows.index) | K["audit_id"].notna()]
    done = labelled_rows(a.week)
    if done & set(rows["row_id"]):
        print(f"{len(done & set(rows['row_id']))} of these rows are labelled in an earlier round; left out")
        rows = rows[~rows["row_id"].isin(done)]
    fetched = data.fetched_rows(K, config.N_FETCH)
    missing = sorted(set(rows["row_id"]) - set(fetched["row_id"]))
    if missing:
        raise SystemExit(f"{len(missing)} rows have no frozen texts (order >= {config.N_FETCH}); fetch them first")
    M = label.make_batches(a.week, rows.sort_values("order")["row_id"], Path(a.workdir), config.map_path(a.round),
                           a.round, a.batch, a.repeat_share)
    print(json.dumps({"round": a.round, "week": a.week, "rows": len(rows), "batches": sorted(M["batch"].unique()),
                      "repeats": int(M["repeat"].sum()), "workdir": a.workdir,
                      "map": str(config.map_path(a.round))}, indent=1))
    print("\nTask for each batch's subagent (replace {batch}):\n")
    print(label.TASK.format(workdir=a.workdir, batch="{batch}"))


def cmd_check_batches(a) -> None:
    """A check round: a random --n of the week's sample rows, and every sample row where one of --against disagrees
    with the reference on relevant or not; labelled again, blind, by another labeller."""
    import numpy as np
    import pandas as pd
    from trade_risk_processor.layer3_eval import metrics
    if not config.is_check(a.round):
        raise SystemExit("a check round's name starts with check_")
    L = run.labelled(a.week)
    S = L[L["srs"]].reset_index(drop=True)
    rng = np.random.default_rng([config.SEED, int(a.week), a.n])
    pick = set(S["row_id"].to_numpy()[np.sort(rng.choice(len(S), size=a.n, replace=False))])
    ref = np.isin(metrics.klass(S["label"], S["category"]), ("policy", "disruption"))
    dis = np.zeros(len(S), bool)
    for spec in a.against:
        J = run.judgments(week=a.week, **parse_variant(spec)).set_index("row_id").loc[S["row_id"]]
        if (J["judge_status"] == "failed").any():
            raise SystemExit(f"{spec} has not answered every sample row")
        got = np.isin(metrics.klass(J["label"], J["category"], J["judge_status"]), ("policy", "disruption"))
        dis |= got != ref
    R = pd.DataFrame({"row_id": S["row_id"], "in_random": S["row_id"].isin(pick), "in_disagreement": dis})
    R = R[R["in_random"] | R["in_disagreement"]].reset_index(drop=True)
    path = config.check_rows_path(a.round)
    if path.exists():
        raise SystemExit(f"{path} exists: this check round was made already")
    M = label.make_batches(a.week, R["row_id"], Path(a.workdir), config.map_path(a.round), a.round, a.batch, 0.0)
    R.assign(week=a.week, against=" | ".join(a.against)).to_parquet(path, index=False)
    print(json.dumps({"round": a.round, "rows": len(R), "random": int(R["in_random"].sum()),
                      "disagreement": int(R["in_disagreement"].sum()),
                      "both": int((R["in_random"] & R["in_disagreement"]).sum()),
                      "batches": sorted(M["batch"].unique()), "workdir": a.workdir}, indent=1))


def cmd_check_report(a) -> None:
    print(report.write_check(report.check(a.round, [parse_variant(s) for s in a.variants])))


def cmd_label_record(a) -> None:
    path = Path(a.workdir) / "models.json"
    models = json.loads(path.read_text()) if path.exists() else {}
    models[a.batch] = {"model": a.model, "effort": a.effort, "tokens": a.tokens, "tool_uses": a.tool_uses,
                       "duration_ms": a.duration_ms}
    path.write_text(json.dumps(dict(sorted(models.items())), indent=1) + "\n")
    print(json.dumps(models[a.batch]))


def _backup(rnd: str, workdir: Path) -> Path:
    dst = config.backup_dir(rnd)
    shutil.copytree(workdir, dst, dirs_exist_ok=True)
    return dst


def cmd_label_check(a) -> None:
    import pandas as pd
    M = pd.read_parquet(config.map_path(a.round))
    recs, models, bad = label.answers(M, Path(a.workdir))
    done = sorted(set(M["batch"]) - set(bad))
    print(json.dumps({"batches": int(M["batch"].nunique()), "done": done,
                      "problems": {b: p[:5] for b, p in sorted(bad.items())}}, indent=1))
    print(f"copied to {_backup(a.round, Path(a.workdir))}")


def cmd_label_ingest(a) -> None:
    import pandas as pd
    path = config.labels_path(a.round)
    manifest.guard(path)
    M = pd.read_parquet(config.map_path(a.round))
    recs, models, bad = label.answers(M, Path(a.workdir))
    if bad:
        for b, p in sorted(bad.items()):
            print(f"{b}: " + "; ".join(p[:5]))
        raise SystemExit(f"{len(bad)} batches need to be labelled again")
    _backup(a.round, Path(a.workdir))
    L = label.table(M, recs, models)
    path.parent.mkdir(parents=True, exist_ok=True)
    L.to_parquet(path, index=False)
    tokens = sum(m["tokens"] or 0 for m in models.values())
    info = {"kind": "l3_labels", "round": a.round, "week": str(M["week"].iloc[0]), "rows": len(L),
            "labelled": len(M), "repeats": int(M["repeat"].sum()), "consistency": label.consistency(M, recs),
            "labellers": sorted({f"{m['model']} ({m['effort']})" for m in models.values()}),
            "tokens": tokens, "tokens_per_article": round(tokens / len(M)) if len(M) else None,
            "labels": {str(k): int(v) for k, v in (L["label"] + "/" + L["category"]).value_counts().items()},
            "guideline_sha256": manifest.sha256(Path(a.workdir) / "guideline.md")}
    print(json.dumps(manifest.register(path, **info), indent=1))


def parse_variant(spec: str) -> dict:
    """"v1,model=gemini-3.8-flash,thinking=LOW,card,repeat" -> run's keyword arguments."""
    head, *rest = spec.split(",")
    v = {"prompt": head, "model": None, "thinking": None, "card": False, "repeat": False}
    for x in rest:
        k, _, val = x.partition("=")
        if k in ("model", "thinking") and val:
            v[k] = val
        elif k in ("card", "repeat") and not val:
            v[k] = True
        else:
            raise SystemExit(f"bad variant part {x!r} in {spec!r}")
    return v


def _week(a) -> str:
    week = config.TEST_WEEK if a.final else a.week
    if week == config.TEST_WEEK and not a.final:
        raise SystemExit(f"{week} is the sealed test week: use --final")
    return week


def cmd_plan(a) -> None:
    v = parse_variant(a.variant)
    print(json.dumps(run.plan(week=_week(a), limit=a.limit, **v), indent=1))


def cmd_run(a) -> None:
    v = parse_variant(a.variant)
    week = _week(a)
    if a.final:
        done = run.finals()
        name = report.variant_name(v)
        planned = {d["variant"] for d in done if not d.get("post_hoc")}
        if name not in planned and len(planned) >= config.FINAL_MAX and not a.post_hoc:
            raise SystemExit(f"{config.FINAL_MAX} variants have reached the test week already: {done}. A run after "
                             "the test results were seen needs --post-hoc, and is recorded as such")
    elif a.post_hoc:
        raise SystemExit("--post-hoc applies only with --final")
    p = run.plan(week=week, limit=a.limit, **v)
    if not run.confirmed(p, a.yes):
        raise SystemExit("not confirmed: nothing was called")
    out = run.run(week=week, limit=a.limit, final=a.final, **v)
    if a.final:
        run.log_final({"variant": report.variant_name(v), "week": week, "at": out["at"],
                       "fingerprint": out["variant"]["fingerprint"], "new_calls": out["new_calls"]}
                      | ({"post_hoc": True} if a.post_hoc else {}))
    print(json.dumps(out, indent=1))


def cmd_eval(a) -> None:
    v = parse_variant(a.variant)
    res = report.evaluate(week=_week(a), **v)
    print(report.write(res))


def cmd_compare(a) -> None:
    res = report.compare(parse_variant(a.a), parse_variant(a.b), _week(a))
    print(report.write_compare(res))


def cmd_status(a) -> None:
    out = {}
    for week in config.WEEKS:
        w = {}
        if config.kept_path(week).exists():
            K = data.load_kept(week)
            w["kept"] = {"rows": len(K), "audit_rows": int(K["audit_id"].notna().sum())}
        if config.texts_path(week).exists():
            T = data.load_texts(week)
            w["texts"] = {"attempts": len(T), "urls": int(T["url"].nunique())}
        out[week] = w
    out["label_rounds"] = sorted(p.stem for p in (config.root() / "labels").glob("*.parquet"))
    print(json.dumps(out, indent=1))


def main() -> None:
    p = argparse.ArgumentParser(description="Evaluate layer 3 (Gemini on the full text) on frozen weeks.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("kept", help="freeze the layer-2 kept sets in a random order")
    s.add_argument("--weeks", nargs="*")
    s.set_defaults(fn=cmd_kept)
    s = sub.add_parser("fetch", help="fetch and freeze one week's texts (first --n rows of the order + audit rows)")
    s.add_argument("--week", required=True, choices=config.WEEKS)
    s.add_argument("--n", type=int, default=config.N_FETCH)
    s.set_defaults(fn=cmd_fetch)
    s = sub.add_parser("label-batches", help="write a labelling round's blind batches")
    s.add_argument("--week", required=True, choices=config.WEEKS)
    s.add_argument("--round", required=True)
    s.add_argument("--workdir", required=True)
    s.add_argument("--start", type=int, required=True, help="first position in the week's order (inclusive)")
    s.add_argument("--stop", type=int, required=True, help="last position (exclusive)")
    s.add_argument("--audit", action="store_true", help="also the week's human-audited rows")
    s.add_argument("--batch", type=int, default=label.BATCH)
    s.add_argument("--repeat-share", type=float, default=label.REPEAT_SHARE)
    s.set_defaults(fn=cmd_label_batches)
    s = sub.add_parser("check-batches", help="a check round: rows labelled again by another labeller")
    s.add_argument("--week", default=config.DEV_WEEK, choices=config.WEEKS)
    s.add_argument("--round", required=True)
    s.add_argument("--workdir", required=True)
    s.add_argument("--n", type=int, default=100, help="random sample rows")
    s.add_argument("--against", nargs="+", required=True, help="variants whose disagreements are added")
    s.add_argument("--batch", type=int, default=30)
    s.set_defaults(fn=cmd_check_batches)
    s = sub.add_parser("check-report", help="a check round against the reference and the variants")
    s.add_argument("round")
    s.add_argument("--variants", nargs="+", required=True)
    s.set_defaults(fn=cmd_check_report)
    s = sub.add_parser("label-record", help="record one batch's labeller and its token use")
    for k in ("workdir", "batch", "model", "effort"):
        s.add_argument(f"--{k}", required=True)
    s.add_argument("--tokens", type=int)
    s.add_argument("--tool-uses", type=int)
    s.add_argument("--duration-ms", type=int)
    s.set_defaults(fn=cmd_label_record)
    for name, fn, hlp in (("label-check", cmd_label_check, "check the outputs so far and back them up"),
                          ("label-ingest", cmd_label_ingest, "check every batch and freeze the round's labels")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("--round", required=True)
        s.add_argument("--workdir", required=True)
        s.set_defaults(fn=fn)
    for name, fn, hlp in (("plan", cmd_plan, "calls and cost of a variant's run (no calls)"),
                          ("run", cmd_run, "ask Gemini (paid; needs --yes after the plan)"),
                          ("eval", cmd_eval, "a variant against the reference labels")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("variant")
        s.add_argument("--week", default=config.DEV_WEEK, choices=config.WEEKS)
        s.add_argument("--final", action="store_true", help="the sealed test week (limited to FINAL_MAX variants)")
        if name != "eval":
            s.add_argument("--limit", type=int, help="at most this many new calls (a pilot)")
        if name == "run":
            s.add_argument("--yes", action="store_true", help="run without asking")
            s.add_argument("--post-hoc", action="store_true",
                           help="with --final: a variant beyond FINAL_MAX, run after the test results were seen; "
                                "logged as post_hoc and reported for information only")
        s.set_defaults(fn=fn)
    s = sub.add_parser("compare", help="two variants on the same rows: paired differences")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--week", default=config.DEV_WEEK, choices=config.WEEKS)
    s.add_argument("--final", action="store_true")
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("status", help="what is frozen")
    s.set_defaults(fn=cmd_status)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
