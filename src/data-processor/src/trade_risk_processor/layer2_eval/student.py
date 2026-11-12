"""The Jev student's data (experiments/student/README.md): the frozen layer-2 weeks flattened into one snapshot that
src/model-training reads without this package.

A snapshot lives in <data dir>/layer2/student/<snapshot_id>/:
    articles.parquet   every layer-1 pass row of its weeks: week, row_id, split, region, english, url, and the fields
                       Jev was shown (v2_scope.INPUTS minus date): title, source, url_words, locations, organizations
    teacher.parquet    Jev's v2_mean answer where one is cached: score, p_policy, p_disruption, p_none, trade_effect,
                       the category tag, tokens. Every pass row of a training week; on an evaluation week the labelled
                       pass rows and the retention sample, which is what layer2_eval scored v2_mean on
    labels.parquet     the relevance labels of the evaluation weeks (data.load_labels)
    retention.parquet  the evaluation weeks' retention samples (row_id, region, n_h, N_h)
    manifest.json      the splits, the fingerprints, the pass-set sizes, every input with its sha256, every output
                       with its rows and sha256

The student is not shown the date: its training weeks are in September and October and it scores later articles, so
a date could only teach it something false. The teacher's scores are checked against layer2_eval's frozen v2_mean
scores, so the snapshot holds exactly the layer-2 baseline. The sealed test week never enters a training snapshot;
`final=True` builds one holding that week alone, and only once a final candidate has been chosen.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor import layer2
from trade_risk_processor.jev_lab import client, questions
from trade_risk_processor.layer1_eval import config as l1
from trade_risk_processor.layer1_eval import frame, manifest
from trade_risk_processor.layer1_eval import jev as l1_jev
from trade_risk_processor.layer2_eval import config, data, jev

SET = "v2_mean"
FIELDS = ("title", "source", "url_words", "locations", "organizations")
SPLITS = {"20260921": "train", "20260928": "train", "20261005": "val"}
FINAL_SPLITS = {config.TEST_WEEK: "test"}
EXP = l1.SERVICE / "experiments" / "student"
TEACHER = ("score", "p_policy", "p_disruption", "p_none", "trade_effect")
LABEL_COLUMNS = ["week", "row_id", "label_id", "stratum", "weight", "llm_label", "llm_category",
                 "llm_borderline_type", "english", "l1"]


def root() -> Path:
    return config.root() / "student"


def final_candidate() -> Path:
    """Written when the final student is chosen on the validation week; the test snapshot needs it first."""
    return EXP / "final_candidate.json"


def _sha256_text(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def _entry(path: Path) -> dict:
    """What the manifest says about a frozen input; a working cache (not frozen) is hashed now."""
    m = json.loads(manifest.MANIFEST.read_text()) if manifest.MANIFEST.exists() else {}
    rel = str(path.relative_to(l1.data_dir()))
    if rel in m:
        return {"path": rel, "sha256": m[rel]["sha256"], "frozen": True}
    return {"path": rel, "sha256": manifest.sha256(path), "frozen": False}


def week_tables(week: str, split: str) -> dict:
    """One week's rows of each table, the inputs they came from and the week's counts."""
    mod = questions.load(SET)
    fp = questions.fingerprint(mod)
    P = data.load_passset(week)
    ids = P["row_id"].to_numpy()
    f = frame.load(week, [*l1_jev.COLUMNS, "english"]).loc[ids]
    sts = l1_jev.states(f, mod.INPUTS)                       # exactly what Jev was asked (layer 1 and 2 build it so)
    keys = [client.key(s) for s in sts]
    answers, tokens = jev.cached(fp, week, set(keys))

    A = pd.DataFrame({"week": week, "row_id": ids, "split": split, "region": P["region"].to_numpy(),
                      "english": f["english"].to_numpy(bool), "url": f["DocumentIdentifier"].fillna("").to_numpy()})
    for c in ("title", "source", "url_words"):
        A[c] = [s.get(c) or "" for s in sts]
    for c in ("locations", "organizations"):
        A[c] = [list(s.get(c) or []) for s in sts]

    rows = []
    for rid, k in zip(ids, keys):
        a = answers.get(k)
        if a is not None:
            x = layer2.fields(a)
            rows.append({"week": week, "row_id": int(rid), **{c: x[c] for c in TEACHER},
                         "category": x["category"], "tokens": tokens.get(k)})
    T = pd.DataFrame(rows, columns=["week", "row_id", *TEACHER, "category", "tokens"])

    need = ids if split == "train" else np.union1d(data.rows_in_scope(week, "labels"),
                                                   data.rows_in_scope(week, "sample"))
    missing = np.setdiff1d(need, T["row_id"].to_numpy())
    if len(missing):
        raise SystemExit(f"{week}: {len(missing)} of the {len(need)} rows a {split} week needs have no cached "
                         f"{SET} answer; the student is trained and scored on cached answers only")
    _check_teacher(week, fp, T)

    out = {"articles": A, "teacher": T, "inputs": [_entry(l1.frame_path(week)), _entry(config.passset_path(week))]
           + [_entry(p) for p in config.seed_caches(fp, week)],
           "counts": {"split": split, "pass_set": len(P), "teacher_rows": len(T)}}
    if split != "train":
        L = data.load_labels([week])
        out["labels"] = L[LABEL_COLUMNS].copy()
        S = data.load_sample(week)
        out["retention"] = S.assign(week=week)[["week", "row_id", "region", "n_h", "N_h"]]
        out["inputs"] += [_entry(config.sample_path(week))]
        out["counts"] |= {"labels": len(L), "labelled_l1_pass": int(L["l1"].sum()), "retention_sample": len(S)}
    return out


def _check_teacher(week: str, fp: str, T: pd.DataFrame) -> None:
    """The teacher must be the frozen layer-2 baseline: equal to every frozen v2_mean score file of the week."""
    got = T.set_index("row_id")["score"]
    checked = 0
    for scope in config.SCOPES:
        p = config.scores_path(SET, fp, week, scope)
        if not p.exists():
            continue
        manifest.require(p)
        S = pd.read_parquet(p, columns=["row_id", "score"]).set_index("row_id")["score"]
        mine = got.reindex(S.index)
        if mine.isna().any() or not np.allclose(mine.to_numpy(), S.to_numpy(), rtol=0, atol=1e-12):
            raise SystemExit(f"{week}: the teacher's scores differ from the frozen {p.name}")
        checked += len(S)
    if not checked:
        raise SystemExit(f"{week}: no frozen {SET} scores to check the teacher against")


def external(ev, scores: dict, name: str, scope: str = "sample"):
    """A score per row from outside layer2_eval (the student's predictions: week -> Series by row_id) as the
    SetScores every statistic of evaluate.Evaluator takes. Every labelled pass row and every retention row must have
    a score: layer2_eval would silently count a missing one as dropped."""
    from trade_risk_processor.layer2_eval.evaluate import SetScores
    R = ev.P.P
    s_lab = np.full(len(R), np.nan)
    ss = SetScores(name, "-", "-", s_lab)
    for w in ev.weeks:
        ext = scores[w]
        rows = ev.wk[w] & R["l1"].to_numpy(bool)
        got = ext.reindex(R.loc[rows, "row_id"].to_numpy())
        _, ids = ev.retention(w, scope)
        ret = ext.reindex(ids)
        if got.isna().any() or ret.isna().any():
            raise SystemExit(f"{name}: {int(got.isna().sum())} labelled pass rows and {int(ret.isna().sum())} "
                             f"retention rows of {w} have no score")
        s_lab[np.flatnonzero(rows)] = got.to_numpy()
        ss.ret[w] = (scope, ret.to_numpy())
    return ss


AT_SHARE_KEYS = ("threshold", "kept_share", "recall", "recall_ci95_at_share", "recall_by_category",
                 "recall_by_category_ci95_at_share", "kept_share_by_label", "borderline_share", "recall_cp_lower")


def evaluate_predictions(pred: pd.DataFrame, weeks, name: str, shares=(0.12, 0.15, 0.20), n_boot: int = 1000) -> dict:
    """The student against v2_mean on the same labels, retention rows and bootstrap draws: each at the retention
    budgets with intervals, and the paired recall difference student - v2_mean (as Evaluator.compare's at_share)."""
    from trade_risk_processor.layer2_eval import metrics
    from trade_risk_processor.layer2_eval.evaluate import CATEGORIES, Evaluator
    weeks = [str(w) for w in weeks]
    ev = Evaluator(weeks, n_boot)
    pred = pred.assign(week=pred["week"].astype(str))
    b = external(ev, {w: pred[pred["week"] == w].set_index("row_id")["score"] for w in weeks}, name)
    a = ev.load_set(questions.load(SET), {w: "sample" for w in weeks})
    P, m = ev.P, ev.m
    out = {"student": name, "baseline": SET, "weeks": weeks, "retention_scope": "sample", "n_boot": n_boot,
           "labels": ev.labels_summary(), "at_share": {}}
    for s in shares:
        xa, xb = ev.at_share(a, s), ev.at_share(b, s)
        da, db = ev.boot_share_thresholds(a, s), ev.boot_share_thresholds(b, s)
        ra = metrics.boot_ratio_at(P, m["rel"], m["rel"], a.s_lab, da)
        rb = metrics.boot_ratio_at(P, m["rel"], m["rel"], b.s_lab, db)
        out["at_share"][str(s)] = {
            "student": {k: xb[k] for k in AT_SHARE_KEYS}, SET: {k: xa[k] for k in AT_SHARE_KEYS},
            "recall_diff": xb["recall"] - xa["recall"], "recall_diff_ci95": metrics.ci(rb - ra),
            "recall_diff_by_category": {
                c: {"diff": xb["recall_by_category"][c] - xa["recall_by_category"][c],
                    "ci95": metrics.ci(metrics.boot_ratio_at(P, ev.cat[c], ev.cat[c], b.s_lab, db)
                                       - metrics.boot_ratio_at(P, ev.cat[c], ev.cat[c], a.s_lab, da))}
                for c in CATEGORIES}}
    out["at_recall_0.95"] = {"student": ev.at_target(b, 0.95)["kept_share"], SET: ev.at_target(a, 0.95)["kept_share"]}
    return out


def final_log() -> list[dict]:
    p = EXP / "final_runs.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def check_final(name: str) -> None:
    """The test week scores one student, once: the final candidate chosen on the validation week."""
    if final_log():
        raise SystemExit(f"a student was already scored on the test week ({final_log()[0]['student']}); "
                         "it is scored once")
    if not final_candidate().exists():
        raise SystemExit(f"choose the final student on the validation week first ({final_candidate()})")
    chosen = json.loads(final_candidate().read_text())["run_id"]
    if chosen != name:
        raise SystemExit(f"the final candidate is {chosen}, not {name}")


def log_final(name: str, res: dict) -> None:
    x = res["at_share"]["0.12"]
    line = {"student": name, "week": config.TEST_WEEK, "git_commit": manifest.git_sha(),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "recall_12": x["student"]["recall"], "v2_mean_recall_12": x[SET]["recall"],
            "recall_diff_ci95": x["recall_diff_ci95"]}
    EXP.mkdir(parents=True, exist_ok=True)
    with (EXP / "final_runs.jsonl").open("a") as f:
        f.write(json.dumps(line) + "\n")


def build(splits: dict | None = None, final: bool = False) -> dict:
    """Freeze a snapshot of the weeks in `splits` (default: the training snapshot). Building the same snapshot again
    changes nothing and returns its manifest."""
    if final:
        if not final_candidate().exists():
            raise SystemExit(f"the test snapshot is built only after the final student is chosen ({final_candidate()} "
                             "is missing)")
        splits = FINAL_SPLITS
    splits = dict(splits or SPLITS)
    if config.TEST_WEEK in splits and not final:
        raise SystemExit(f"{config.TEST_WEEK} is the sealed test week: only the final snapshot holds it")
    mod = questions.load(SET)
    parts = {w: week_tables(w, s) for w, s in splits.items()}
    spec = {"splits": splits, "fields": list(FIELDS), "set": SET, "fingerprint": questions.fingerprint(mod),
            "score_source": jev.score_source(mod), "l1_fingerprint": config.L1_FINGERPRINT,
            "inputs": [e for p in parts.values() for e in p["inputs"]]}
    sid = ("t" if final else "s") + _sha256_text(spec)[:10]
    d = root() / sid
    done = d / "manifest.json"
    if done.exists() and str(done.relative_to(l1.data_dir())) in json.loads(manifest.MANIFEST.read_text()):
        return json.loads(done.read_text())
    tables = {name: pd.concat([p[name] for p in parts.values() if name in p], ignore_index=True)
              for name in ("articles", "teacher", "labels", "retention") if any(name in p for p in parts.values())}
    outputs = {}
    for name, df in tables.items():
        path = d / f"{name}.parquet"
        manifest.guard(path)
        d.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path, index=False)
        entry = manifest.register(path, kind=f"student_{name}", snapshot=sid, rows=len(df))
        outputs[path.name] = {"rows": len(df), "sha256": entry["sha256"]}
    man = {"snapshot_id": sid, **spec, "pass_set": {w: p["counts"]["pass_set"] for w, p in parts.items()},
           "counts": {w: p["counts"] for w, p in parts.items()}, "outputs": outputs,
           "git_commit": manifest.git_sha(), "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    manifest.guard(done)
    done.write_text(json.dumps(man, indent=1) + "\n")
    manifest.register(done, kind="student_manifest", snapshot=sid)
    return man
