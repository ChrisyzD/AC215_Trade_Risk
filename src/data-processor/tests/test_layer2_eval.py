"""Layer-2 evaluation, offline: the layer-1 test's synthetic week and fake Jev, labels on every design row, and fake
question sets registered in sys.modules."""

import argparse
import json
import sys
import types

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("typesafe_sdk", reason="jev group not installed (uv sync --group jev)")
from typesafe_sdk import Choice, Noul  # noqa: E402

from test_layer1_eval import WEEK, data, fake_call, freeze_week  # noqa: E402, F401  (data is a fixture)
from trade_risk_processor.jev_lab import client, questions  # noqa: E402
from trade_risk_processor.layer1_eval import config as l1  # noqa: E402
from trade_risk_processor.layer1_eval import frame, manifest, metrics as m1  # noqa: E402
from trade_risk_processor.layer1_eval import label as l1_label  # noqa: E402
from trade_risk_processor.layer2_eval import cli, config, evaluate, jev, metrics, report  # noqa: E402
from trade_risk_processor.layer2_eval import data as l2  # noqa: E402

QUESTIONS = {"kind": Choice(instructions="k", criteria={"policy": "p", "disruption": "d", "none": "n"}),
             "affects_goods": Noul(instructions="g")}


def fake_set(monkeypatch, name: str, score, inputs=("title", "source", "url_words")):
    mod = types.ModuleType(f"trade_risk_processor.jev_lab.questions.{name}")
    mod.NAME, mod.AUTHOR, mod.DESCRIPTION, mod.INPUTS, mod.QUESTIONS = name, "test", f"fake set {name}", inputs, QUESTIONS
    mod.score, mod.tags = score, lambda a: {"category": a["kind"]["choice"]}
    monkeypatch.setitem(sys.modules, mod.__name__, mod)
    return questions.load(name)


def label_of(title: str) -> tuple[str, str, str]:
    t = title.lower()
    if "tariff" in t or "sanction" in t:
        return "relevant", "policy", "none"
    if "port" in t:
        return "relevant", "disruption", "none"
    if "town fair 7" in t:
        return "borderline", "none", "other"
    return "none", "none", "none"


@pytest.fixture
def l2data(data, monkeypatch):
    """A frozen synthetic week with v2_scope answers (layer 1's fixture), every design row labelled, layer 2's pass
    set and retention sample frozen, and the fake question sets."""
    monkeypatch.setattr(config, "EXP", l1.EXP)
    monkeypatch.setattr(report, "RESULTS", l1.EXP / "results")
    monkeypatch.setattr(config, "TUNE_WEEKS", (WEEK,))
    D, S = freeze_week(n_dropped=10)
    T = D.merge(S[["row_id", "score"]], on="row_id")
    T["week"], T["region"] = WEEK, T["stratum"]
    T["bin"] = l1_label.bin_of(T["score"])
    T["lstratum"] = T["region"] + "|" + T["bin"]
    T["label_pi"], T["pilot"] = 1.0, False
    T["n_h"] = T.groupby("lstratum")["row_id"].transform("size")
    T["design_rows_h"], T["final_weight"] = T["n_h"], T["weight"]
    T["label_id"] = [f"L{i:05d}" for i in range(len(T))]
    titles = frame.load_rows(WEEK, ["title"], T["row_id"])["title"].to_numpy()
    T["llm_label"], T["llm_category"], T["llm_borderline_type"] = zip(*(label_of(t) for t in titles))
    for c in ("llm_headline_usable", "llm_confidence", "llm_note", "llm_model", "llm_batch", "llm_blind_id",
              "llm_fallback", "llm_usd"):
        T[c] = None
    p = l1.labels_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    T[l1_label.COLS + [c for c in T.columns if c.startswith("llm_")]].to_parquet(p, index=False)
    manifest.register(p, rows=len(T))
    cli.cmd_passset(argparse.Namespace(week=WEEK))
    cli.cmd_sample(argparse.Namespace(week=WEEK, n_coarse_hit=5, n_coarse_miss=3, seed=1))
    sets = {"fake_set": fake_set(monkeypatch, "fake_set",
                                 lambda a: max(1 - a["kind"]["probabilities"].get("none", 0.0), a["affects_goods"]["noul"])),
            "fake_rescored": fake_set(monkeypatch, "fake_rescored",                     # same questions, scored
                                      lambda a: a["kind"]["probabilities"].get("none", 0.0))}   # the wrong way round
    monkeypatch.setattr(cli, "CALL", fake_call)
    return {"D": D, "S": S, "T": T, "sets": sets}


def ns(**kw) -> argparse.Namespace:
    base = {"week": None, "final": False, "scope": "sample", "limit": None, "yes": False, "concurrency": 4, "n_boot": 50}
    return argparse.Namespace(**(base | kw))


def test_passset_and_sample(l2data):
    from trade_risk_processor.layer1_eval.methods import mine_vocab_x
    P = l2.load_passset(WEEK)
    F = frame.load(WEEK, mine_vocab_x.COLUMNS)
    assert len(P) == int(mine_vocab_x.layer1(F).sum()) > 0
    D = l2data["D"]
    assert set(P.loc[P["region"] == "coarse", "row_id"]) <= set(D.loc[D["stratum"] == "coarse", "row_id"])
    S = l2.load_sample(WEEK)
    hit = S[S["region"] == "coarse"]
    assert len(hit) == min(5, int((P["region"] == "coarse").sum())) and (hit["source"] == "srs").all()
    miss = S[S["region"] == "dropped"]
    assert (miss["source"] == "design").all()                          # the design's dropped rows that pass layer 1
    assert set(miss["row_id"]) == set(D.loc[D["stratum"] == "dropped", "row_id"]) & set(P["row_id"])
    info = json.loads(manifest.MANIFEST.read_text())[str(config.sample_path(WEEK).relative_to(l1.data_dir()))]
    n, N = info["per_region"]["coarse"]["n"], info["per_region"]["coarse"]["N"]
    se = np.sqrt((N / len(P)) ** 2 * 0.25 * 0.75 / n * (1 - n / N)) if n else 0
    assert info["se_share_at_p0.25"] == pytest.approx(se, abs=1e-5) or len(miss)   # exact when only coarse has rows
    with pytest.raises(SystemExit):
        cli.cmd_passset(argparse.Namespace(week=WEEK))                 # frozen files are never rewritten


def test_plan_counts_seed_caches(l2data, capsys):
    v2 = questions.load("v2_scope")
    L = l2.load_labels([WEEK])
    pv = jev.preview(v2, [WEEK], "sample", L)
    assert pv["to_call"] == 0 and pv["weeks"][WEEK]["cached"] == pv["weeks"][WEEK]["rows"] > 0   # layer 1's cache
    pv = jev.preview(l2data["sets"]["fake_set"], [WEEK], "sample", L)
    assert pv["to_call"] == pv["weeks"][WEEK]["rows"] > 0 and pv["weeks"][WEEK]["cached"] == 0   # nothing yet
    assert pv["tokens"] == pv["to_call"] * config.TOKENS_PER_CALL_DEFAULT and pv["usd"] > 0
    assert jev.preview(l2data["sets"]["fake_set"], [WEEK], "sample", L, limit=2)["to_call"] == 2


def test_run_needs_confirmation_then_freezes_and_reuses(l2data, monkeypatch, capsys):
    fs = l2data["sets"]["fake_set"]
    fp = questions.fingerprint(fs)
    monkeypatch.setattr("builtins.input", lambda prompt="": "no")
    with pytest.raises(SystemExit, match="nothing called"):
        cli.cmd_run(ns(set="fake_set"))
    assert not config.cache_path("fake_set", fp, WEEK).exists()
    monkeypatch.setattr("builtins.input", lambda prompt="": (_ for _ in ()).throw(EOFError()))
    with pytest.raises(SystemExit, match="nothing called"):
        cli.cmd_run(ns(set="fake_set"))
    size_before = l1.jev_cache(WEEK, questions.fingerprint(questions.load("v2_scope"))).stat().st_size
    cli.cmd_run(ns(set="fake_set", yes=True))
    assert config.cache_path("fake_set", fp, WEEK).exists()
    for scope in ("labels", "sample"):
        assert config.scores_path("fake_set", fp, WEEK, scope).exists()
        manifest.require(config.scores_path("fake_set", fp, WEEK, scope))
    # a second run calls nothing, and a set with the same questions reads the first set's cache
    L = l2.load_labels([WEEK])
    assert jev.preview(fs, [WEEK], "sample", L)["to_call"] == 0
    assert jev.preview(l2data["sets"]["fake_rescored"], [WEEK], "sample", L)["to_call"] == 0
    cli.cmd_run(ns(set="fake_rescored"))                               # no prompt needed: to_call == 0
    assert config.scores_path("fake_rescored", fp, WEEK, "labels").exists()
    # layer 1's frozen cache was only read
    assert l1.jev_cache(WEEK, questions.fingerprint(questions.load("v2_scope"))).stat().st_size == size_before
    # the pilot limit calls but freezes nothing
    other = fake_set(monkeypatch, "fake_other", lambda a: a["affects_goods"]["noul"], inputs=("title",))
    cli.cmd_run(ns(set="fake_other", yes=True, limit=2))
    assert config.cache_path("fake_other", questions.fingerprint(other), WEEK).exists()
    assert not config.scores_path("fake_other", questions.fingerprint(other), WEEK, "labels").exists()


def test_eval_math_and_pairing(l2data):
    cli.cmd_run(ns(set="fake_set", yes=True))
    cli.cmd_run(ns(set="fake_rescored", yes=True))
    cli.cmd_run(ns(set="v2_scope", yes=True))
    ev = evaluate.Evaluator([WEEK], n_boot=50)
    fs, fr = l2data["sets"]["fake_set"], l2data["sets"]["fake_rescored"]
    res = ev.result(fs)
    # the fake answers score 0.9 for tariff / port / sanction / town fair 7 titles and 0.05 otherwise
    T = l2data["T"]
    P = l2.load_passset(WEEK)
    Tp = T[T["row_id"].isin(P["row_id"])]
    en = frame.load_rows(WEEK, ["english"], Tp["row_id"])["english"].to_numpy().astype(bool)
    rel = (Tp["llm_label"] == "relevant").to_numpy() & en
    at5 = res["at_threshold"]["0.5"]
    assert at5["recall"] == pytest.approx(1.0) and all(v == pytest.approx(1.0) for v in at5["recall_by_category"].values())
    assert res["at_threshold"]["0.9"]["recall"] <= 1.0
    # end-to-end with everything kept equals layer 1's recall over every relevant English article
    rel_all = (T["llm_label"] == "relevant").to_numpy() & frame.load_rows(WEEK, ["english"], T["row_id"])["english"].to_numpy().astype(bool)
    l1_recall = Tp.loc[rel, "final_weight"].sum() / T.loc[rel_all, "final_weight"].sum()
    assert res["e2e_check"]["e2e_recall_at_minus_inf"] == pytest.approx(l1_recall)
    assert res["e2e_check"]["l1_recall_pooled"] == pytest.approx(l1_recall)
    # borderline: the town-fair-7 titles score 0.9, so at 0.5 every borderline pass row is kept
    bord = (Tp["llm_label"] == "borderline").to_numpy() & en
    assert at5["borderline_kept"] == pytest.approx(Tp.loc[bord, "final_weight"].sum())
    kept_w = Tp.loc[en & (Tp["score"] >= -1), "final_weight"]                 # every English pass row has score 0.9 or 0.05
    assert 0 <= at5["borderline_share"] <= 1
    # retention from the sample: at 0.5 the kept share is the post-stratified share of 0.9-scorers
    S = l2.load_sample(WEEK)
    sc = pd.read_parquet(config.scores_path("fake_set", questions.fingerprint(fs), WEEK, "sample")).set_index("row_id")["score"]
    kept = sum(g["N_h"].iloc[0] * (sc.reindex(g["row_id"]) >= 0.5).mean() for _, g in S.groupby("region") if len(g))
    assert at5["kept"][WEEK] == pytest.approx(kept) and at5["kept_share"] == pytest.approx(kept / len(P))
    c = res["curve"]
    assert c["recall"].is_monotonic_decreasing and c["kept_share"].is_monotonic_decreasing
    for r, x in res["at_recall"].items():
        assert x["recall"] >= float(r) - 1e-9
    # pairing: a set against itself is exactly zero; fake_rescored ranks relevant titles last, so it differs
    same = ev.compare(fs, fs, thresholds=(0.5,))
    assert same["at_recall"]["0.95"]["kept_share_diff"] == 0 and same["at_recall"]["0.95"]["kept_share_diff_ci95"] == [0, 0]
    assert same["at_threshold"]["0.5"]["recall_diff_ci95"] == [0, 0]
    diff = ev.compare(fs, fr, thresholds=(0.5,))
    d = diff["at_threshold"]["0.5"]
    assert d["recall_diff"] == pytest.approx(d["recall_b"] - d["recall_a"]) and d["recall_diff"] < 0
    assert all(v["diff"] <= 0 for v in d["recall_diff_by_category"].values())
    # v2_scope reads layer 1's frozen scores: same numbers as the layer-1 fixture
    rv = ev.result(questions.load("v2_scope"))
    assert rv["cost"]["tokens_per_article"] == pytest.approx(50)              # fake_call returns 50 tokens
    assert rv["retention_scope"][WEEK] == "sample"
    # results are written and the md renders
    out = report.write_result(res)
    assert (report.RESULTS / "fake_set.json").exists() and (report.RESULTS / "fake_set_curve.csv").exists()
    assert "Retention at recall targets" in (report.RESULTS / "fake_set.md").read_text()
    (report.RESULTS / "x.md").write_text(report.compare_md(diff))
    (config.EXP / "b.md").write_text(report.baseline_report(out))


def test_scores_nan_never_kept(l2data):
    def bad(a):
        if a["kind"]["choice"] == "none":
            raise ValueError("no score")
        return a["affects_goods"]["noul"]
    sts = [{"title": "US raises tariffs"}, {"title": "weather"}]
    answers = {client.key(s): {"kind": {"choice": c, "probabilities": {c: 1.0}}, "affects_goods": {"noul": 0.9}}
               for s, c in zip(sts, ("policy", "none"))}
    mod = types.SimpleNamespace(score=bad, tags=lambda a: {"category": a["kind"]["choice"]})
    S, failed = jev.scores(mod, answers, {k: 10 for k in answers}, sts, [1, 2])
    assert failed == 1 and S["score"].isna().sum() == 1 and S.loc[0, "tag_category"] == "policy"
    assert metrics.kept_at(S["score"].to_numpy(), 0.0).tolist() == [True, False]


def test_week_and_final_guards(l2data, monkeypatch):
    with pytest.raises(SystemExit, match="sealed test week"):
        cli._weeks(ns(week=[config.TEST_WEEK]))
    assert cli._weeks(ns(final=True)) == [config.TEST_WEEK]
    with pytest.raises(SystemExit):
        cli._weeks(ns(week=[WEEK], final=True))
    assert cli._weeks(ns()) == [WEEK]
    with pytest.raises(SystemExit, match="tune weeks first"):
        cli._check_final("fake_set")
    report.RESULTS.mkdir(parents=True, exist_ok=True)
    (report.RESULTS / "fake_set.json").write_text("{}")
    cli._check_final("fake_set")
    log = config.EXP / "final_runs.jsonl"
    log.write_text("".join(json.dumps({"set": s}) + "\n" for s in ("a", "b", "c")))
    with pytest.raises(SystemExit, match="no more can enter"):
        cli._check_final("fake_set")
    log.write_text(json.dumps({"set": "fake_set"}) + "\n")
    with pytest.raises(SystemExit, match="already scored"):
        cli._check_final("fake_set")


def test_retention_full_scope_is_exact(l2data):
    P = l2.load_passset(WEEK)
    S = P.assign(n_h=P.groupby("region")["row_id"].transform("size")).assign(N_h=lambda d: d["n_h"])
    R = metrics.Retention(S[["row_id", "region", "n_h", "N_h"]], len(P), n_boot=20, seed=1)
    s = np.arange(len(P)) % 2 == 0
    assert R.kept(s.astype(float), 0.5) == int(s.sum()) and R.se_share(s.astype(float), 0.5) == 0
    assert np.ptp(R.boot_kept(s.astype(float), 0.5)) == 0                   # nothing to resample


def test_model_pin_fingerprint_and_cache_lines(l2data):
    v2 = questions.load("v2_scope")
    assert questions.fingerprint(v2) == questions.fingerprint(v2, client.LEGACY_MODEL) == "5dcdcfe96ff5"   # frozen caches
    assert questions.fingerprint(v2, "jev-0.0.0") != questions.fingerprint(v2)
    cli.cmd_run(ns(set="fake_set", yes=True))
    fp = questions.fingerprint(l2data["sets"]["fake_set"])
    lines = [json.loads(x) for x in config.cache_path("fake_set", fp, WEEK).read_text().splitlines() if x.strip()]
    assert lines and all(x["model"] == "fake" for x in lines)              # every new line records who answered


def test_themes_input(l2data, monkeypatch):
    from trade_risk_processor.jev_lab import inputs
    from trade_risk_processor.layer1_eval import jev as l1_jev
    assert inputs.themes("A;TAX_FNCACT_X;B;A;;TAX_WORLDLANGUAGES_Y;C") == ["A", "B", "C"]
    assert inputs.themes(None) == [] and inputs.themes(";".join(f"T{i}" for i in range(30)), n=20) == [f"T{i}" for i in range(20)]
    F = frame.load(WEEK, l1_jev.COLUMNS).head(3)
    F = F.assign(Themes=["ECON_TRADE;TAX_FNCACT_MAN", None, "MARITIME"])
    plain = l1_jev.states(F, ("title", "source", "url_words"))
    with_t = l1_jev.states(F, ("title", "source", "url_words", "themes"))
    assert all("themes" not in s for s in plain)                             # a set without themes: state unchanged
    assert with_t[0]["themes"] == ["ECON_TRADE"] and "themes" not in with_t[1] and with_t[2]["themes"] == ["MARITIME"]
    assert [client.key(s) for s in plain] == [client.key(s) for s in l1_jev.states(F.assign(Themes=None), ("title", "source", "url_words"))]
    ts = fake_set(monkeypatch, "fake_themes", lambda a: a["affects_goods"]["noul"], inputs=("title", "themes"))
    assert "themes" in ts.INPUTS and questions.fingerprint(ts) != questions.fingerprint(l2data["sets"]["fake_set"])


def test_at_share_confusion_and_rows(l2data):
    cli.cmd_run(ns(set="fake_set", yes=True))
    cli.cmd_run(ns(set="fake_rescored", yes=True))
    ev = evaluate.Evaluator([WEEK], n_boot=30)
    fs, fr = l2data["sets"]["fake_set"], l2data["sets"]["fake_rescored"]
    res = ev.result(fs)
    ss = ev.load_set(fs)
    for s, x in res["at_share"].items():
        assert x["kept_share"] <= float(s) + 1e-9                           # within the budget
        assert x["target_share"] == float(s)
        # smallest such threshold: any lower candidate keeps more than the budget
        C, parts = ev._share_parts(ss)
        lower = C[C < x["threshold"]]
        if len(lower):
            assert ev.point(ss, float(lower[-1]))["kept_share"] > float(s)
        assert len(x["recall_ci95_at_share"]) == 2
    assert res["at_share"]["0.2"]["recall"] >= res["at_share"]["0.15"]["recall"] - 1e-12
    conf = res["confusion"]
    assert conf["tag"] == "category" and ss.tags is not None
    en_l1 = ev.m["en_l1"]
    assert conf["weighted"].to_numpy().sum() == pytest.approx(ev.P.w[en_l1].sum())
    assert int(conf["sampled"].to_numpy().sum()) == int(en_l1.sum())
    assert all(lab.startswith(("relevant/", "borderline/", "none")) for lab in conf["weighted"].index)
    out = report.write_result(res)
    assert "Jev `category` against the label" in (report.RESULTS / "fake_set.md").read_text()
    assert "Recall at retention budgets" in (report.RESULTS / "fake_set.md").read_text()
    assert json.loads((report.RESULTS / "fake_set.json").read_text())["confusion"]["tag"] == "category"
    same = ev.compare(fs, fs)
    for s, x in same["at_share"].items():
        assert x["recall_diff"] == 0 and x["recall_diff_ci95"] == [0, 0]
    assert len(same["rows"]) == 0
    diff = ev.compare(fs, fr, thresholds=(0.5,))
    assert set(diff["rows"]["kind"]) <= {"lost_in_b", "gained_in_b"} and len(diff["rows"]) > 0
    report.write_compare(diff, "x")
    assert (report.RESULTS / "x_rows.csv").exists() and "At matched retention" in (report.RESULTS / "x.md").read_text()
    (config.EXP / "b.md").write_text(report.baseline_report(out))
    assert "Layer 2 baseline: fake_set" in (config.EXP / "b.md").read_text()


def test_pin_check(l2data, monkeypatch):
    out = config.pincheck_path(questions.fingerprint(questions.load("v2_scope")), WEEK, 5)
    assert out not in config.seed_caches(questions.fingerprint(questions.load("v2_scope")), WEEK)
    monkeypatch.setattr("builtins.input", lambda prompt="": "no")
    pc = dict(week=WEEK, n=4, n_band=3, band=(0.0, 1.0), seed=5, yes=False, concurrency=2)
    with pytest.raises(SystemExit, match="nothing called"):
        cli.cmd_pin_check(argparse.Namespace(**pc))
    assert not out.exists()
    cli.cmd_pin_check(argparse.Namespace(**(pc | {"yes": True})))
    res = json.loads((config.EXP / f"pin_check_{WEEK}_s5.json").read_text())
    assert res["all"]["n"] == 7 and res["random"]["n"] == 4 and res["band"]["n"] == 3
    assert res["models_answered"] == ["fake"] and res["all"]["v2_scope_agree_at_0.55"] == 1.0   # the fake is deterministic
    assert res["all"]["v2_mean_abs_diff_median_p95_max"] == [0.0, 0.0, 0.0]
    assert out.exists() and out not in config.seed_caches(questions.fingerprint(questions.load("v2_scope")), WEEK)
    with pytest.raises(SystemExit, match="another --seed"):
        cli.cmd_pin_check(argparse.Namespace(**(pc | {"yes": True})))


def test_failed_calls_are_reported_and_stop_the_run(tmp_path, monkeypatch, capsys):
    """A run whose calls all fail (e.g. HTTP 402, no credits) says why and stops after the first chunk."""
    from trade_risk_processor.layer1_eval import jev as l1_jev

    sent = []

    async def broke(st, qs):
        sent.append(st)
        raise RuntimeError("402 Your organization has no available credits")

    monkeypatch.setattr(l1_jev, "CHUNK", 3)
    sts = [{"title": f"t{i}"} for i in range(10)]
    r = l1_jev.ask(sts, tmp_path / "c.jsonl", concurrency=2, call=broke)
    err = capsys.readouterr().err
    assert len(sent) == 3 and r["new_calls"] == 3 and r["errors"] == 3
    assert "3 calls failed with RuntimeError: 402" in err and "stopping, 7 states not sent" in err
    assert (tmp_path / "c.jsonl").read_text() == ""


def test_compare_pairs_retention_on_common_scope(l2data):
    """A set scored on the full pass set compared with one scored on the sample: both are read on the sample rows."""
    for name, scope in (("fake_set", "full"), ("fake_rescored", "sample")):
        cli.cmd_run(ns(set=name, scope=scope, yes=True))
    ev = evaluate.Evaluator([WEEK], n_boot=20)
    a = ev.load_set(l2data["sets"]["fake_set"])
    assert a.ret[WEEK][0] == "full"
    c = ev.compare(l2data["sets"]["fake_set"], l2data["sets"]["fake_rescored"])
    assert c["retention_scope"] == {"a": {WEEK: "sample"}, "b": {WEEK: "sample"}}
    full_on_sample = ev.load_set(l2data["sets"]["fake_set"], {WEEK: "sample"}).ret[WEEK][1]
    S = pd.read_parquet(config.scores_path("fake_set", questions.fingerprint(l2data["sets"]["fake_set"]), WEEK, "full"))
    ids = ev.retention(WEEK, "sample")[1]
    assert np.allclose(full_on_sample, S.set_index("row_id")["score"].reindex(ids).to_numpy())
    same = ev.compare(l2data["sets"]["fake_set"], l2data["sets"]["fake_set"])
    assert same["retention_scope"]["a"] == {WEEK: "full"}


def test_working_points(l2data):
    cli.cmd_run(ns(set="fake_set", yes=True))
    cli.cmd_run(ns(set="fake_rescored", yes=True))
    ev = evaluate.Evaluator([WEEK], n_boot=30)
    fs, fr = l2data["sets"]["fake_set"], l2data["sets"]["fake_rescored"]
    wp = ev.working_points(fs, (0.15, 0.3), vs=fr)
    c = ev.compare(fr, fs, targets=(), shares=(0.15, 0.3))
    for s, x in wp["at_share"].items():
        y = ev.at_share(ev.load_set(fs), float(s))
        assert x["threshold"] == y["threshold"] and x["recall"] == y["recall"] and x["kept_share"] <= float(s) + 1e-9
        assert x["kept_per_week_mean"] == pytest.approx(x["kept"][WEEK])
        assert x["vs"]["recall_diff"] == c["at_share"][s]["recall_diff"]
        assert x["vs"]["recall_diff_ci95"] == c["at_share"][s]["recall_diff_ci95"]
    assert wp["cost"]["usd_per_week"][WEEK] == pytest.approx(
        wp["cost"]["tokens_per_article"] * jev.COST_PER_TOKEN * ev.N[WEEK])
    cli.cmd_working_point(ns(set="fake_set", budget=[0.15], vs="fake_rescored", include_test=False))
    with pytest.raises(SystemExit, match="not scored on the test week"):
        cli.cmd_working_point(ns(set="fake_set", budget=[0.15], vs=None, include_test=True))
    md = (report.RESULTS / "working_point_fake_set.md").read_text()
    assert "| 15.0% |" in md and "recall − fake_rescored" in md


def test_subset_check(l2data, monkeypatch):
    sub = types.ModuleType("trade_risk_processor.jev_lab.questions.fake_sub")
    sub.NAME, sub.AUTHOR, sub.DESCRIPTION = "fake_sub", "test", "fake_set without affects_goods"
    sub.INPUTS, sub.QUESTIONS = ("title", "source", "url_words"), {"kind": QUESTIONS["kind"]}
    sub.score = lambda a: 1 - a["kind"]["probabilities"].get("none", 0.0)
    monkeypatch.setitem(sys.modules, sub.__name__, sub)
    cli.cmd_run(ns(set="fake_set", yes=True))
    sc = dict(set="fake_sub", ref="fake_set", week=None, final=False, n_relevant=2, n_band=1, n_random=1,
              band=(0.0, 1.0), thresholds=[0.5], score_questions=["kind"], seed=3, yes=False, concurrency=2)
    monkeypatch.setattr("builtins.input", lambda prompt="": "no")
    with pytest.raises(SystemExit, match="nothing called"):
        cli.cmd_subset_check(argparse.Namespace(**sc))
    check = config.root() / "jev" / "check"
    assert not check.exists()
    cli.cmd_subset_check(argparse.Namespace(**(sc | {"yes": True})))
    res = json.loads((config.EXP / "subset_check_fake_sub_vs_fake_set_s3.json").read_text())
    assert res["relevant"]["n"] == 2                       # the synthetic pass set is all relevant: no band or random
    assert res["all"]["n"] == sum(res[g]["n"] for g in ("relevant", "band", "random"))
    q = res["all"]["questions"]["kind"]
    assert q["fake_sub"]["agree"] == 1.0 and q["repeat"]["agree"] == 1.0          # the fake is deterministic
    assert res["all"]["score_diff"]["fake_sub"]["abs_max"] == 0.0 and res["all"]["flips"]["fake_sub"]["any"] == 0.0
    fp = questions.fingerprint(l2data["sets"]["fake_set"])
    assert all(p.parent != check for p in config.seed_caches(fp, WEEK))           # side files are never caches
    assert len(list(check.glob("*.jsonl"))) == 2
    with pytest.raises(SystemExit, match="subset"):
        cli.cmd_subset_check(argparse.Namespace(**(sc | {"set": "fake_rescored", "ref": "fake_sub", "yes": True})))


def test_stand_in_gate_and_final_report(l2data, monkeypatch):
    def sub_score(a):
        return 1 - a["kind"]["probabilities"].get("none", 0.0)
    full = fake_set(monkeypatch, "fake_full", sub_score)                # fake_set's questions, the subset's score
    sub = types.ModuleType("trade_risk_processor.jev_lab.questions.fake_sub")
    sub.NAME, sub.AUTHOR, sub.DESCRIPTION = "fake_sub", "test", "fake_full without affects_goods"
    sub.INPUTS, sub.QUESTIONS, sub.score = full.INPUTS, {"kind": QUESTIONS["kind"]}, sub_score
    monkeypatch.setitem(sys.modules, sub.__name__, sub)
    for name in ("fake_full", "fake_rescored"):
        cli.cmd_run(ns(set=name, yes=True))
        cli.cmd_eval(ns(set=name))
    with pytest.raises(SystemExit, match="tune weeks first"):
        cli._check_final("fake_sub")
    sc = dict(set="fake_sub", ref="fake_full", week=None, final=False, n_relevant=2, n_band=1, n_random=1,
              band=(0.0, 1.0), thresholds=[0.5], score_questions=["kind"], seed=3, yes=True, concurrency=2)
    cli.cmd_subset_check(argparse.Namespace(**sc))
    res = json.loads((config.EXP / "subset_check_fake_sub_vs_fake_full_s3.json").read_text())
    assert res["verdict"]["consistent"] and res["verdict"]["checks"] == {"no_shift": True, "flips": True, "agree_kind": True}
    assert cli._stand_in(questions.load("fake_sub")) == "fake_full"
    cli._check_final("fake_sub")
    monkeypatch.setattr(sub, "INPUTS", ("title",))                     # questions changed since the check: no stand-in
    assert cli._stand_in(questions.load("fake_sub")) is None
    monkeypatch.setattr(sub, "INPUTS", full.INPUTS)
    monkeypatch.setattr(config, "TEST_WEEK", WEEK)                     # the synthetic week plays the test week too
    fr_args = argparse.Namespace(set="fake_sub", vs="fake_rescored", n_boot=30)
    with pytest.raises(SystemExit, match="on the test week first"):
        cli.cmd_final_report(fr_args)
    cli.cmd_run(ns(set="fake_sub", final=True, yes=True))
    for name in ("fake_sub", "fake_rescored"):
        cli.cmd_eval(ns(set=name, final=True))
    cli.cmd_final_report(fr_args)
    fr = json.loads((report.RESULTS / "final_report_fake_sub_vs_fake_rescored.json").read_text())
    assert fr["tune_thresholds"]["fake_sub"]["from"] == "fake_full" and fr["budget"] == config.FINAL_BUDGET
    # tune week = test week and the same answers: the carried-over threshold is the test week's own for the budget
    for name, key in (("fake_rescored", "at_a"), ("fake_sub", "at_b")):
        assert fr["fixed_threshold"][key]["threshold"] == fr["at_budget"][name]["threshold"]
        assert fr["fixed_threshold"][key]["recall"] == fr["at_budget"][name]["recall"]
    acc = fr["acceptance"]
    assert acc["passed"] == (acc["ci95"][1] >= 0)
    assert acc["diff"] == pytest.approx(acc["recall"]["fake_sub"] - acc["recall"]["fake_rescored"])
    md = (report.RESULTS / "final_report_fake_sub_vs_fake_rescored.md").read_text()
    assert "## 1. Fixed threshold" in md and "**Acceptance:" in md and "fake_full's on the tune weeks" in md
