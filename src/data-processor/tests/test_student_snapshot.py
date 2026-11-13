"""The Jev student's snapshot, offline: layer 2's synthetic week (test_layer2_eval) with v2_mean scored by the fake Jev."""

import argparse
import json

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("typesafe_sdk", reason="jev group not installed (uv sync --group jev)")

from test_layer1_eval import WEEK, data, fake_call  # noqa: E402, F401  (data is a fixture)
from test_layer2_eval import l2data, ns  # noqa: E402, F401  (l2data is a fixture)
from trade_risk_processor.jev_lab import questions  # noqa: E402
from trade_risk_processor.layer1_eval import frame, manifest  # noqa: E402
from trade_risk_processor.layer1_eval import jev as l1_jev  # noqa: E402
from trade_risk_processor.layer2_eval import cli, config, student  # noqa: E402
from trade_risk_processor.layer2_eval import data as l2  # noqa: E402


@pytest.fixture
def scored(l2data, tmp_path, monkeypatch):
    """v2_mean answered (fake Jev) on the whole pass set and frozen, as on the real training weeks. The fake Jev's
    probabilities sum to 1.05 and it keeps every row, so the data checks are widened here (test_check covers them)."""
    monkeypatch.setattr(student, "EXP", tmp_path / "exp_student")
    monkeypatch.setattr(student, "PROB_SUM", (0.0, 2.0))
    monkeypatch.setattr(student, "TRAIN_KEPT", (0.0, 1.0))
    cli.cmd_run(ns(set="v2_mean", yes=True, scope="full"))
    return l2data


def read(man: dict, name: str) -> pd.DataFrame:
    return pd.read_parquet(student.root() / man["snapshot_id"] / name)


def test_training_snapshot_holds_what_jev_saw_and_the_frozen_scores(scored):
    man = student.build({WEEK: "train"})
    A, T = read(man, "articles.parquet"), read(man, "teacher.parquet")
    P = l2.load_passset(WEEK)
    assert A["row_id"].tolist() == P["row_id"].tolist() and (A["split"] == "train").all()
    # the fields are Jev's input without the date, row by row
    v2 = questions.load("v2_mean")
    sts = l1_jev.states(frame.load(WEEK, l1_jev.COLUMNS).loc[P["row_id"]], v2.INPUTS)
    for (_, r), s in zip(A.iterrows(), sts):
        mine = {c: (list(r[c]) if c in ("locations", "organizations") else r[c]) for c in student.FIELDS}
        assert {k: v for k, v in mine.items() if v not in ("", [])} == {k: v for k, v in s.items() if k != "date"}
    # the teacher is the frozen v2_mean score, and its parts give it back
    fp = questions.fingerprint(v2)
    frozen = pd.read_parquet(config.scores_path("v2_mean", fp, WEEK, "full")).set_index("row_id")["score"]
    assert len(T) == len(P)
    assert np.allclose(T.set_index("row_id")["score"].reindex(frozen.index), frozen, atol=1e-12)
    assert np.allclose(T["score"], ((1 - T["p_none"]) + T["trade_effect"]) / 2)
    assert not (student.root() / man["snapshot_id"] / "labels.parquet").exists()     # no labels in a training week
    # frozen and registered, and building it again changes nothing
    m = json.loads(manifest.MANIFEST.read_text())
    for name, out in man["outputs"].items():
        assert m[f"layer2/student/{man['snapshot_id']}/{name}"]["sha256"] == out["sha256"]
    assert student.build({WEEK: "train"})["snapshot_id"] == man["snapshot_id"]


def test_evaluation_week_has_labels_and_retention(scored):
    man = student.build({WEEK: "val"})
    L, R, T = read(man, "labels.parquet"), read(man, "retention.parquet"), read(man, "teacher.parquet")
    assert set(L.columns) == set(student.LABEL_COLUMNS) and len(L) == len(l2.load_labels([WEEK]))
    assert R["row_id"].tolist() == l2.load_sample(WEEK)["row_id"].tolist()
    need = np.union1d(l2.rows_in_scope(WEEK, "labels"), l2.rows_in_scope(WEEK, "sample"))
    assert set(need) <= set(T["row_id"])
    assert man["pass_set"] == {WEEK: len(l2.load_passset(WEEK))}
    assert man["snapshot_id"] != student.build({WEEK: "train"})["snapshot_id"]


def test_a_missing_answer_or_the_test_week_is_refused(scored, monkeypatch):
    with pytest.raises(SystemExit, match="sealed test week"):
        student.build({config.TEST_WEEK: "val"})
    with pytest.raises(SystemExit, match="final student is chosen"):
        student.build(final=True)
    real = student.jev.cached

    def drop_one(fp, week, keys):
        answers, tokens = real(fp, week, keys)
        answers.pop(next(iter(answers)))
        return answers, tokens
    monkeypatch.setattr(student.jev, "cached", drop_one)
    with pytest.raises(SystemExit, match="no cached"):
        student.build({WEEK: "train"})


def test_cli_prints_the_snapshot(scored, capsys, monkeypatch):
    monkeypatch.setattr(student, "SPLITS", {WEEK: "train"})
    cli.cmd_student_snapshot(argparse.Namespace(final=False, gcs=None))
    out = capsys.readouterr().out
    assert '"snapshot_id": "s' in out and "articles.parquet" in out


def test_student_eval_pairs_the_student_with_v2_mean(scored):
    fp = questions.fingerprint(questions.load("v2_mean"))
    S = pd.read_parquet(config.scores_path("v2_mean", fp, WEEK, "full"))
    pred = S.assign(week=WEEK)[["week", "row_id", "score"]]
    res = student.evaluate_predictions(pred, [WEEK], "the-teacher-itself", shares=(0.5,), n_boot=50)
    x = res["at_share"]["0.5"]
    assert x["recall_diff"] == 0 and x["recall_diff_ci95"] == [0.0, 0.0]          # same scores: no difference
    assert x["student"]["recall"] == x["v2_mean"]["recall"]
    with pytest.raises(SystemExit, match="have no score"):
        student.evaluate_predictions(pred.iloc[1:], [WEEK], "missing", shares=(0.5,), n_boot=10)


def test_the_test_week_scores_one_chosen_student_once(scored):
    with pytest.raises(SystemExit, match="choose the final student"):
        student.check_final("any")
    student.EXP.mkdir(parents=True, exist_ok=True)
    student.final_candidate().write_text(json.dumps({"run_id": "minilm-1"}))
    with pytest.raises(SystemExit, match="final candidate is minilm-1"):
        student.check_final("tfidf-1")
    student.check_final("minilm-1")
    student.log_final("minilm-1", {"at_share": {"0.12": {"student": {"recall": 0.9}, "v2_mean": {"recall": 0.95},
                                                         "recall_diff_ci95": [-0.1, 0.0]}}})
    with pytest.raises(SystemExit, match="scored once"):
        student.check_final("minilm-1")


def test_check_reads_the_data_the_student_expects():
    T = pd.DataFrame({"week": ["a"] * 10 + ["b"] * 4, "score": [0.9] + [0.1] * 9 + [0.5] * 4,
                      "p_policy": 0.2, "p_disruption": 0.3, "p_none": 0.5})
    L = pd.DataFrame({"week": ["b", "b"]})
    R = pd.DataFrame({"week": ["b"]})
    ok = student.check({"teacher": T, "labels": L, "retention": R}, {"a": "train", "b": "val"})
    assert ok["kept_at_0.605_a"] == 0.1 and ok["labels_b"] == 2 and ok["retention_b"] == 1
    with pytest.raises(SystemExit, match="sum to"):
        student.check({"teacher": T.assign(p_none=0.6), "labels": L, "retention": R}, {"a": "train"})
    with pytest.raises(SystemExit, match="a keeps 0.500"):
        student.check({"teacher": T.assign(score=[0.9] * 5 + [0.1] * 9)}, {"a": "train"})
    with pytest.raises(SystemExit, match="b has 0 labels"):
        student.check({"teacher": T, "retention": R}, {"b": "val"})


def copy_files(files, src_root, dest_root):
    for f in files:
        rel = f.relative_to(src_root)
        (dest_root / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest_root / rel).write_bytes(f.read_bytes())


def test_the_needed_files_alone_build_the_same_snapshot(scored, tmp_path, monkeypatch):
    splits = {WEEK: "val"}
    files = student.needed_files(splits)
    here = student.build(splits, out_dir=tmp_path / "a")
    only = tmp_path / "only"
    copy_files(files, config.root().parent, only)
    monkeypatch.setenv("LAYER1_DATA_DIR", str(only))
    there = student.build(splits, out_dir=tmp_path / "b")
    assert there["snapshot_id"] == here["snapshot_id"] and there["outputs"] == here["outputs"]
    assert (only / "labels").exists() and not (only / "design").exists()      # labels read, the l1 design not


def test_the_cloud_build_publishes_then_reproduces(scored, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(student, "SPLITS", {WEEK: "val"})
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    plan = student.inputs_plan(str(bucket))
    assert plan["total_bytes"] == sum(f["bytes"] for f in plan["files"]) and any(f["frozen"] for f in plan["files"])
    up = student.upload_inputs(str(bucket))
    assert up["uploaded"] and not up["already_there"]
    assert student.upload_inputs(str(bucket))["already_there"] == up["uploaded"]          # idempotent
    local = student.build({WEEK: "val"})                                                    # registered in the repo
    # in the cloud the data dir starts empty and the repo manifest is the image's copy
    monkeypatch.setenv("LAYER1_DATA_DIR", str(tmp_path / "cloud1"))
    res = student.build_in_cloud(str(bucket), tmp_path / "w1")
    assert res["status"] == "published" and res["snapshot_id"] == local["snapshot_id"]
    there = bucket / "snapshots" / local["snapshot_id"]
    assert {p.name for p in there.iterdir()} == {*local["outputs"], "manifest.json"}
    assert {n: o["sha256"] for n, o in local["outputs"].items()} == {
        n: o["sha256"] for n, o in json.loads((there / "manifest.json").read_text())["outputs"].items()}
    monkeypatch.setenv("LAYER1_DATA_DIR", str(tmp_path / "cloud2"))
    a = argparse.Namespace(final=False, gcs=str(bucket), work=str(tmp_path / "w2"),
                           uri_out=str(tmp_path / "out" / "uri"), stats_out=str(tmp_path / "out" / "stats"))
    cli.cmd_student_snapshot(a)
    assert (tmp_path / "out" / "uri").read_text() == str(there)
    assert json.loads((tmp_path / "out" / "stats").read_text())["status"] == "reproduced"
    # other bytes under the same id, or a changed input, stop the step
    m = json.loads((there / "manifest.json").read_text())
    m["outputs"]["teacher.parquet"]["sha256"] = "0" * 64
    (there / "manifest.json").write_text(json.dumps(m))
    monkeypatch.setenv("LAYER1_DATA_DIR", str(tmp_path / "cloud3"))
    with pytest.raises(SystemExit, match="not reproducible"):
        student.build_in_cloud(str(bucket), tmp_path / "w3")
    frame_obj = bucket / "frozen" / "layer1" / "frames" / f"week_{WEEK}.parquet"
    b = bytearray(frame_obj.read_bytes())
    b[len(b) // 2] ^= 1
    frame_obj.write_bytes(bytes(b))
    monkeypatch.setenv("LAYER1_DATA_DIR", str(tmp_path / "cloud4"))
    with pytest.raises(SystemExit, match="differs from the frozen file"):
        student.build_in_cloud(str(bucket), tmp_path / "w4")
    with pytest.raises(SystemExit, match="training snapshot only"):
        cli.cmd_student_snapshot(argparse.Namespace(final=True, gcs=str(bucket), work=None, uri_out=None,
                                                    stats_out=None))
