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
    """v2_mean answered (fake Jev) on the whole pass set and frozen, as on the real training weeks."""
    monkeypatch.setattr(student, "EXP", tmp_path / "exp_student")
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
    cli.cmd_student_snapshot(argparse.Namespace(final=False))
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
