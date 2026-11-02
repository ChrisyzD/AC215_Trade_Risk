"""Layer-1 evaluation, offline: synthetic batches and a fake Jev, so no data, API key or network is needed."""

import importlib
import inspect
import json
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("typesafe_sdk", reason="jev group not installed (uv sync --group jev)")

from trade_risk_processor.layer1_eval import (  # noqa: E402
    config, design, evaluate, frame, jev, label, manifest, methods, metrics, mine, report, rules, screen)

DEV = Path(__file__).resolve().parents[2] / "data-collector" / "dev"


@pytest.fixture(scope="module")
def dev():
    sys.path.insert(0, str(DEV))
    try:
        yield {m: importlib.import_module(m) for m in ("try_jev_vs_rules", "gold_tune", "try_jev_all", "week2_sample")}
    finally:
        sys.path.remove(str(DEV))


def test_rule_copies_match_dev(dev):
    vs, gt, ja, ws = dev["try_jev_vs_rules"], dev["gold_tune"], dev["try_jev_all"], dev["week2_sample"]
    assert rules.STRONG == vs.STRONG and rules.WEAK == vs.WEAK and rules.CQIAO_THEMES == ws.CQIAO_THEMES
    for ours, theirs in ((rules.STRICT_KW, vs.STRICT_KW), (rules.MARKET_RE, vs.MARKET_RE), (rules.LOOSE_KW, vs.LOOSE_KW),
                         (rules.EXTRA_KW, gt.EXTRA_KW), (rules.SUFFIX, ja.SUFFIX), (rules.PREFIX, ja.PREFIX),
                         (rules.NON_ALNUM, ja.NON_ALNUM)):
        assert (ours.pattern, ours.flags) == (theirs.pattern, theirs.flags)
    for fn, mod in (("has_theme", vs), ("v2themes", ws), ("clean_title", ja), ("dedupe_key", ja), ("looks_english", ja)):
        assert inspect.getsource(getattr(rules, fn)) == inspect.getsource(getattr(mod, fn)), fn


def tiny_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "title": ["US raises tariffs on steel imports", "Houthis attack tanker in Red Sea", "Local football results",
                  "Trade ministers meet in Geneva", "Weather today is sunny again", "国泰航空暂停航班"],
        "english": [True, True, True, True, True, False],
        "DocumentIdentifier": ["https://a.com/x", "https://b.com/houthi-tanker", "https://c.com/f", "https://d.com/t",
                               "https://e.com/w", "https://f.com/c"],
        "Themes": ["", "", "", "WB_698_TRADE;TAX_FNCACT", "", ""],
        "V2Themes": ["", "", "", "", "", "WB_167_PORTS,12"],
        "Locations": ["1#United States#US#US#38#-97#US", "", "", "", "", ""],
    })


def test_components_follow_the_week2_sample_formulas(dev):
    vs, gt, ws = dev["try_jev_vs_rules"], dev["gold_tune"], dev["week2_sample"]
    f = tiny_frame()
    t = f["title"]
    expect_ours = f["english"] & (vs.has_theme(f["Themes"], vs.STRONG | vs.WEAK) | t.str.contains(vs.LOOSE_KW)
                                  | t.str.contains(gt.EXTRA_KW))
    expect_haolin = (vs.has_theme(f["Themes"], vs.STRONG) | t.str.contains(vs.STRICT_KW)) \
        & f["Locations"].fillna("").str.contains(vs.MARKET_RE)
    expect_cqiao = ws.v2themes(f["V2Themes"]).map(lambda s: bool(s & ws.CQIAO_THEMES))
    C = rules.components(f)
    assert C["ours_rule"].tolist() == expect_ours.tolist() == [True, False, False, True, False, False]
    assert C["haolin"].tolist() == expect_haolin.tolist()
    assert C["cqiao"].tolist() == expect_cqiao.tolist() == [False] * 5 + [True]
    assert C["disruption_kw"].tolist() == [False, True, False, False, False, False]
    assert rules.coarse(f).tolist() == [True, True, False, True, False, True]


@pytest.fixture
def data(tmp_path, monkeypatch):
    """LAYER1_DATA_DIR, manifest and results all in tmp; two synthetic clean batches."""
    monkeypatch.setenv("LAYER1_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(config, "EXP", tmp_path / "exp")
    monkeypatch.setattr(manifest, "MANIFEST", tmp_path / "exp" / "manifest.json")
    monkeypatch.setattr(report, "RESULTS", tmp_path / "exp" / "results")
    clean = tmp_path / "clean"
    clean.mkdir()
    rng = np.random.default_rng(0)
    titles = (["US raises tariffs on steel", "Port strike halts shipping", "Sanctions waiver for oil deal"]
              + [f"Local news item number {i} about the town fair" for i in range(60)])
    for b, ts in enumerate(("20260105000000", "20260105001500")):
        n = 40
        pick = rng.choice(len(titles), n)
        df = pd.DataFrame({
            "GKGRECORDID": [f"{ts}-{i}" for i in range(n)],
            "SourceCommonName": "site.com",
            "DocumentIdentifier": [f"https://site.com/{b}/{i}" for i in range(n)],
            "Themes": ["WB_698_TRADE" if p == 0 else "" for p in pick],
            "V2Themes": "", "Locations": "", "Organizations": "",
            "V2Locations": ["1#China#CH#CH##35#105#CH#10" if p % 2 else "" for p in pick],
            "title": [titles[p] + (" - Site Name" if i % 3 == 0 else "") for i, p in enumerate(pick)],
            "crawl_time": pd.Timestamp(ts, tz="UTC") + pd.to_timedelta(rng.integers(0, 900, n), unit="s"),
        })
        df.loc[0, "title"] = "   "                                      # empty titles are dropped
        df.loc[1, "title"] = "Tariff &amp; trade talks"                    # html entities are unescaped
        df["crawl_time"] = df["crawl_time"].astype("datetime64[us, UTC]")
        df.to_parquet(clean / f"{ts}.parquet", index=False)
    return clean


WEEK = "20260105"   # not a tune or test week, so no gold is loaded


def test_frame_dedupe_matches_week2_sample(data):
    out = config.frame_path(WEEK)
    info = frame.build(WEEK, data, out, allow_missing=True)
    F = frame.load(WEEK, ["title", "dkey", "n_copies", "crawl_time", "english"])
    # reference: dev/week2_sample.py's lines on the same batches
    parts = [pd.read_parquet(f, columns=["title", "crawl_time"]) for f in sorted(data.glob("*.parquet"))]
    R = pd.concat(parts, ignore_index=True)
    R["title"] = R["title"].map(rules.clean_title)
    R = R[R["title"] != ""]
    R["key"] = R["title"].map(rules.dedupe_key)
    R = R.sort_values("crawl_time", kind="stable")
    n_copies = R.groupby("key").size()
    R = R.drop_duplicates("key")
    assert info["rows"] == len(F) == len(R)
    assert F["title"].tolist() == R["title"].tolist()                  # same rows, in crawl order = row_id order
    assert (F["n_copies"].to_numpy() == n_copies.loc[F["dkey"]].to_numpy()).all()
    assert "Tariff & trade talks" in set(F["title"])
    assert F.index.tolist() == list(range(len(F)))


def fake_answers(st: dict, qs: dict) -> dict:
    hit = any(w in (st.get("title") or "").lower() for w in ("tariff", "port", "sanction", "town fair 7"))
    p = 0.9 if hit else 0.05
    out = {}
    for name, q in qs.items():
        crit = list(q.criteria) if getattr(q, "type", None) == "choice" else []   # a Noul's criteria are true/false
        if crit:
            probs = {c: (1 - p) / max(len(crit) - 1, 1) for c in crit}
            if "none" in probs:
                probs["none"] = 1 - p
                probs[next(c for c in crit if c != "none")] = p
            best = max(probs, key=probs.get)
            out[name] = {"choice": best, "confidence": probs[best], "probabilities": probs}
        else:
            out[name] = {"noul": p}
    return out


async def fake_call(st, qs):
    return fake_answers(st, qs), 50


def freeze_week(n_dropped: int = 10):
    out = config.frame_path(WEEK)
    manifest.register(out, **frame.build(WEEK, config.data_dir().parent / "clean", out, allow_missing=True))
    D, info = design.draw(frame.load(WEEK, rules.COMPONENT_COLUMNS), n_dropped, seed=1)
    config.design_path(WEEK).parent.mkdir(parents=True, exist_ok=True)
    D.to_parquet(config.design_path(WEEK), index=False)
    manifest.register(config.design_path(WEEK), **info)
    sts = jev.design_states(WEEK, D)
    r = jev.ask(sts, config.jev_cache(WEEK, jev.FINGERPRINT), call=fake_call)
    S = jev.scores(WEEK, r["answers"], sts, D)
    config.scores_path(WEEK).parent.mkdir(parents=True, exist_ok=True)
    S.to_parquet(config.scores_path(WEEK), index=False)
    manifest.register(config.scores_path(WEEK), rows=len(S))
    return D, S


def test_end_to_end_with_fake_jev(data):
    D, S = freeze_week()
    assert set(D["stratum"]) == {"coarse", "dropped"} and S["score"].notna().all()
    with pytest.raises(SystemExit):                                    # frozen files are never rewritten
        manifest.guard(config.design_path(WEEK))
    ev = evaluate.Evaluator([WEEK], (0.3, 0.55), n_boot=200, require_labels=False)
    mod = methods.load("coarse")
    outs = ev.run(mod)
    r, missed = ev.score(outs, "jev>=0.3")
    F = frame.load(WEEK, rules.COMPONENT_COLUMNS)
    assert r["pass"][WEEK] == int(rules.coarse(F).sum())               # pass counts are exact
    # HT by hand: coarse keeps every coarse-stratum positive, misses every dropped one
    P = ev.refs["jev>=0.3"].P
    kept_w = P.loc[P["stratum"] == "coarse", "weight"].sum()
    assert r["recall"] == pytest.approx(kept_w / P["weight"].sum())
    assert len(missed) == int((P["stratum"] == "dropped").sum())
    with pytest.raises(SystemExit):                                    # label metrics need frozen labels
        evaluate.Evaluator([WEEK], (0.3,), n_boot=10)
    cmp = ev.compare(ev.run(methods.load("ours_rule")), outs, "jev>=0.3")
    assert cmp["recall_diff"] >= 0 and cmp["recall_diff_ci95"][0] <= cmp["recall_diff"] + 1e-9


def test_score_method_curve(data):
    freeze_week()
    ev = evaluate.Evaluator([WEEK], (0.3,), n_boot=100, require_labels=False)
    F = frame.load(WEEK, ["title"])
    outs = {WEEK: F["title"].str.len().astype(float)}                 # any score: longer titles first
    r = ev.curve(outs, "jev>=0.3")
    c = r["curve"]
    assert c["recall"].is_monotonic_increasing and c["pass"].is_monotonic_increasing
    a99 = r["at_recall"]["0.99"]
    assert a99["pass"] <= len(F) and a99["pass_ci95"][0] <= a99["pass_ci95"][1]


def test_bootstrap_matches_the_naive_stratified_bootstrap():
    rng = np.random.default_rng(3)
    D = pd.DataFrame({"week": "w", "row_id": range(3000),
                      "stratum": ["coarse"] * 1000 + ["dropped"] * 2000,
                      "weight": [1.0] * 1000 + [20.0] * 2000,
                      "score": np.r_[rng.random(1000), rng.random(2000) * 0.4]})
    kept_all = np.r_[rng.random(1000) < 0.97, rng.random(2000) < 0.2]
    pos = metrics.Positives(D, D["score"] >= 0.3, n_boot=2000, seed=1)
    k = kept_all[D["score"].to_numpy() >= 0.3]
    fast = pos.boot_recall(k)
    naive = []
    for _ in range(2000):
        idx = np.r_[rng.integers(0, 1000, 1000), 1000 + rng.integers(0, 2000, 2000)]
        d, kk = D.iloc[idx], kept_all[idx]
        p = d["score"].to_numpy() >= 0.3
        naive.append((d["weight"].to_numpy() * p * kk).sum() / (d["weight"].to_numpy() * p).sum())
    assert np.mean(fast) == pytest.approx(np.mean(naive), abs=0.01)
    assert np.std(fast) == pytest.approx(np.std(naive), rel=0.15)
    assert pos.recall(k) == pytest.approx(np.mean(fast), abs=0.01)


def test_small_helpers():
    assert metrics.cp_upper_zero(300) == pytest.approx(1 - 0.05 ** (1 / 300))      # ~ 3/n
    assert metrics.cp_upper_zero(300) == pytest.approx(3 / 300, rel=0.01)
    s, w = np.array([0.9, 0.8, 0.8, 0.1]), np.array([1.0, 1.0, 1.0, 1.0])
    assert metrics.threshold_for(s, w, 0.75) == 0.8 and metrics.threshold_for(s, w, 1.0) == 0.1
    assert metrics.pass_count([np.sort(np.array([0.1, 0.5, 0.8]))], 0.5) == 2
    assert evaluate.Evaluator.is_score({"w": pd.Series([0.1, 0.2])})
    assert not evaluate.Evaluator.is_score({"w": pd.Series([True, False])})
    score = {"w": pd.Series([0.1, 0.5, np.nan])}
    assert evaluate.Evaluator.keep(types.SimpleNamespace(), score) is None             # no THRESHOLD: not selectable
    assert evaluate.Evaluator.keep(types.SimpleNamespace(THRESHOLD=0.3), score)["w"].tolist() == [False, True, False]


def test_test_week_is_sealed():
    from trade_risk_processor.layer1_eval import cli
    assert config.TEST_WEEK not in cli._weeks(final=False) and cli._weeks(final=True) == [config.TEST_WEEK]
    assert set(methods.available()) >= {"coarse", "ours_rule", "cqiao", "disruption_kw", "haolin"}
    for name in methods.available():
        assert methods.load(name).NAME == name and isinstance(methods.load(name).DERIVED_FROM, tuple)
    bad = types.ModuleType("trade_risk_processor.layer1_eval.methods.from_test")
    bad.NAME, bad.DESCRIPTION, bad.COLUMNS, bad.DERIVED_FROM = "from_test", "d", ("title",), (config.TEST_WEEK,)
    bad.layer1 = lambda f: f["title"] != ""
    sys.modules[bad.__name__] = bad
    try:
        with pytest.raises(SystemExit):                                # nothing may be derived from the test week
            methods.load("from_test")
    finally:
        del sys.modules[bad.__name__]


def test_clopper_pearson():
    assert metrics.cp_interval(0, 10) == pytest.approx((0.0, 1 - 0.025 ** 0.1), abs=1e-6)
    lo, hi = metrics.cp_interval(5, 10)
    assert (lo, hi) == pytest.approx((0.187086, 0.812914), abs=1e-5)                 # textbook values
    assert metrics.cp_interval(10, 10)[1] == 1.0 and metrics.cp_interval(1, 250)[0] > 0


def test_label_instructions():
    assert "borderline" in label.INSTRUCTIONS and "Do not write or run code" in label.INSTRUCTIONS
    assert "err on the side of yes" in screen.SCREEN_INSTRUCTIONS and "Do not write" in screen.SCREEN_INSTRUCTIONS
    for word in ("Jev", "layer", "stratum", "recall", "Trade Risk", "sample"):      # no project background
        assert word not in label.INSTRUCTIONS and word not in screen.SCREEN_INSTRUCTIONS
    assert [sum(a.values()) * 2 for a in (label.ALLOC, label.ALLOC_V2, label.ALLOC_V3)] == [3460, 4960, 18460]
    assert label.ALLOC_V4[("dropped", ">=0.55")] is label.ALL and label._size(label.ALLOC_V4, ("dropped", ">=0.55"), 7) == 7


def fake_labeller(headline: str) -> dict:
    t = headline.lower()
    lab = "relevant" if ("tariff" in t or "port" in t) else "borderline" if "oil" in t else "none"
    return {"label": lab, "category": "policy" if "tariff" in t else "disruption" if lab != "none" else "none",
            "borderline_type": "other" if lab == "borderline" else "none", "headline_usable": True,
            "confidence": "high", "note": "n"}


def test_labels_end_to_end(data, tmp_path):
    freeze_week(n_dropped=60)
    Dw = evaluate.load_week(WEEK)
    S1, _ = label.draw(Dw, seed=3)
    S, info = label.extend(S1, Dw, seed=4, version=2)
    assert set(S1["label_id"]) <= set(S["label_id"]) and S["label_id"].is_unique
    S3, _ = label.extend(S, Dw, seed=5, version=3)                     # a later round keeps every earlier title
    assert set(S["row_id"]) <= set(S3["row_id"]) and S3["label_id"].is_unique
    for _, g in S.groupby(["week", "lstratum"]):                      # each stratum stands for its design articles
        d = Dw[(Dw["stratum"] == g["region"].iloc[0]) & (label.bin_of(Dw["score"]) == g["bin"].iloc[0])]
        assert g["final_weight"].sum() == pytest.approx(d["weight"].sum())
    work = tmp_path / "work"
    M = label.make_batches(S, work, seed=5)
    assert (~M["repeat"]).sum() == len(S) and M["blind_id"].is_unique
    assert (work / "guideline.md").exists() and (work / "instructions.md").exists()
    batch = json.loads((work / "in" / "m001.json").read_text())
    assert set(batch) == {"headlines"} and set(batch["headlines"][0]) == {"id", "headline"}   # ids + titles only
    for f in sorted((work / "in").glob("*.json")):                    # the "labeller"
        hs = json.loads(f.read_text())["headlines"]
        lines = [json.dumps({"id": h["id"], **fake_labeller(h["headline"])}) for h in hs]
        (work / "out" / f"{f.stem}.jsonl").write_text("\n".join(lines) + "\n")
    recs, models = {}, {}
    for b, g in M.groupby("batch"):
        rs, problems = label.check_batch(work / "out" / f"{b}.jsonl", g["blind_id"].tolist())
        assert problems == [], problems
        recs.update({r["id"]: r for r in rs})
        models[b] = "claude-opus-5-5"
    bad = work / "out" / "bad.jsonl"
    bad.write_text(json.dumps({"id": "x", **fake_labeller("tariff"), "category": "none"}) + "\n")
    assert label.check_batch(bad, ["x"])[1]                            # relevant with category none is caught
    T = label.table(S, M, recs, models)
    assert T["llm_label"].notna().all() and set(T["llm_batch"].str[0]) == {"m"}
    assert label.carry(S, T).equals(S.merge(T[["label_id", *[c for c in T if c.startswith("llm_")]]], on="label_id"))
    with pytest.raises(SystemExit):                                    # every sampled title needs a label
        label.carry(S, T.iloc[1:])
    assert set(label.make_batches(S.head(3), tmp_path / "w2", seed=5, tag="v3")["batch"].str[:3]) == {"v3m", "v3r"}
    c = label.consistency(M, recs)
    assert c["label_agree"] == 1.0 and c["n"] == min(label.N_REPEAT, len(S))
    config.labels_path().parent.mkdir(parents=True, exist_ok=True)
    T.to_parquet(config.labels_path(), index=False)
    manifest.register(config.labels_path(), rows=len(T))
    ev = evaluate.Evaluator([WEEK], (), n_boot=200)
    assert list(ev.refs) == list(evaluate.LABEL_REFS)
    coarse = methods.load("coarse")
    outs = ev.run(coarse)
    res, _ = ev.score(outs, evaluate.MAIN)
    assert 0 <= res["recall_cp_lower"] <= res["recall"] <= 1
    assert res["recall_cp_lower_by_week"][WEEK] == pytest.approx(res["recall_cp_lower"])      # one week
    assert sum(s["n"] for s in res["strata"]) == int(ev.L["english"].sum())
    for s in res["strata"]:                                            # coarse keeps its own stratum whole
        if s["stratum"].startswith("coarse"):
            assert s["sample_rejected"] == 0 and s["missed_articles_cp95"] == [0.0, 0.0]
    for s in res["strata"]:
        lo, hi = s["relevant_rate_cp95"]
        assert lo <= s["positives"] / s["n"] <= hi
    P = ev.refs[evaluate.MAIN].P
    assert P["english"].all() and (P["llm_label"] == "relevant").all()
    P55 = ev.refs[evaluate.JEV55].P
    assert set(P55["label_id"]) <= set(P["label_id"]) and (P55["score"] >= 0.55).all()
    keep_all = {WEEK: pd.Series(True, index=outs[WEEK].index)}
    assert ev.score(keep_all, evaluate.MAIN)[0]["recall"] == pytest.approx(1.0)
    # selection: keeping everything is >= coarse on every replicate; in-sample weeks do not count for condition 1
    ev.runtime["all"] = {WEEK: 1.0}
    out_of_sample = ev.selection(types.SimpleNamespace(NAME="all", DERIVED_FROM=()), keep_all)
    assert out_of_sample["condition_1"] and out_of_sample["condition_2"] and out_of_sample["eligible"]
    assert out_of_sample["pass_share_all_weeks"] == 1.0
    in_sample = ev.selection(types.SimpleNamespace(NAME="all", DERIVED_FROM=(WEEK,)), keep_all)
    assert in_sample["weeks"][WEEK]["ok"] and in_sample["weeks"][WEEK]["in_sample"] and not in_sample["condition_1"]
    ev.runtime["all"] = {WEEK: evaluate.RUNTIME_MAX_S + 1}
    assert not ev.selection(types.SimpleNamespace(NAME="all", DERIVED_FROM=()), keep_all)["eligible"]
    sel = ev.selection(coarse, outs)
    assert sel["diff_vs_coarse"] == 0 and sel["diff_vs_coarse_ci95"] == [0.0, 0.0] and sel["condition_2"]
    # diagnostics: dropped relevant/borderline at any Jev score, split by the required dimensions
    diag, T = ev.diagnostics(outs)
    lab = ev.L["llm_label"] != "none"
    assert diag["dropped_sample"] == int((lab & ~ev._on(ev.L, outs)).sum())
    if diag["dropped_sample"]:
        assert {"llm_category", "llm_borderline_type", "tag_sector", "countries"} <= set(diag["by"])
        assert sum(r["share"] for r in diag["by"]["llm_category"]) == pytest.approx(1.0)
    kaj = ev.kept_after_jev(keep_all)[WEEK]
    assert kaj["kept"] == round(ev.D.loc[ev.D["score"] >= 0.55, "weight"].sum())
    res = report.write_method("coarse", coarse, ev, outs, final=False)
    md = (report.RESULTS / "coarse.md").read_text()
    assert "Selection checklist" in md and "Main metric" in md and res["fingerprint"] == methods.fingerprint(coarse)
    report.write_leaderboard()
    assert "| coarse |" in (config.EXP / "LEADERBOARD.md").read_text()
    # final: each method once, at most three methods, and only after the tune-week evaluation
    from trade_risk_processor.layer1_eval import cli
    cli._check_final("coarse")
    report.log_final(res)
    with pytest.raises(SystemExit):
        cli._check_final("coarse")
    with pytest.raises(SystemExit):
        cli._check_final("ours_rule")                                  # never evaluated on the tune weeks
    for m in ("m2", "m3"):
        report.log_final(res | {"method": m})
    with pytest.raises(SystemExit):
        cli._check_final("another")


def test_jev_free_design(data, tmp_path, monkeypatch):
    """Phase 1 samples, blind screen, phase 2 sample, labels and scoring, without any Jev answer."""
    monkeypatch.setattr(screen, "N_HIT", 5)
    monkeypatch.setattr(screen, "N_MISS", 30)
    monkeypatch.setattr(screen, "N_NO", 4)
    monkeypatch.setattr(screen, "SCREEN_BATCH", 7)
    out = config.frame_path(WEEK)
    manifest.register(out, **frame.build(WEEK, data, out, allow_missing=True))
    f = frame.load(WEEK, rules.COMPONENT_COLUMNS)
    hit = rules.coarse(f)
    P1, info = screen.phase1(f, WEEK, seed=1)
    for region, n_all in (("coarse", int(hit.sum())), ("dropped", int((~hit).sum()))):
        g = P1[P1["region"] == region]
        assert g["row_id"].is_unique and (g["pi1"] == len(g) / n_all).all()
        assert hit.loc[g["row_id"]].all() if region == "coarse" else not hit.loc[g["row_id"]].any()
    config.week_file(WEEK, "x").parent.mkdir(parents=True)
    P1.to_parquet(config.week_file(WEEK, "phase1.parquet"), index=False)
    manifest.register(config.week_file(WEEK, "phase1.parquet"), **info)
    assert config.screen_design(WEEK)
    work = tmp_path / "screen"
    M = screen.screen_batches(P1, work, seed=2)
    assert len(M) == int((P1["region"] == "dropped").sum()) and M["blind_id"].is_unique
    assert M.groupby("batch").size().max() == screen.SCREEN_BATCH
    batch = json.loads((work / "in" / "s001.json").read_text())
    assert set(batch["headlines"][0]) == {"id", "headline"} and (work / "guideline.md").exists()
    for fp in sorted((work / "in").glob("*.json")):                    # the "screener"
        hs = json.loads(fp.read_text())["headlines"]
        yes = lambda h: any(w in h.lower() for w in ("tariff", "port", "sanction"))     # noqa: E731
        (work / "out" / f"{fp.stem}.jsonl").write_text("".join(
            json.dumps({"id": h["id"], "maybe_trade": "yes" if yes(h["headline"]) else "no"}) + "\n" for h in hs))
    recs = {}
    for b, g in M.groupby("batch"):
        rs, problems = screen.check_screen(work / "out" / f"{b}.jsonl", g["blind_id"].tolist())
        assert problems == []
        recs.update({r["id"]: r for r in rs})
    (work / "out" / "bad.jsonl").write_text(json.dumps({"id": "x", "maybe_trade": "maybe"}) + "\n")
    assert screen.check_screen(work / "out" / "bad.jsonl", ["x"])[1]
    Sc = screen.screen_table(M, recs, {b: "claude-opus-5-5" for b in M["batch"]})
    Sc.to_parquet(config.week_file(WEEK, "screen.parquet"), index=False)
    manifest.register(config.week_file(WEEK, "screen.parquet"), rows=len(Sc))
    S, _ = screen.phase2(P1, Sc, seed=3)
    n_no = int((Sc["screen"] == "no").sum())
    assert set(S["lstratum"]) <= {"coarse|all", "dropped|screen-yes", "dropped|screen-no"}
    assert (S["lstratum"] == "dropped|screen-no").sum() == min(screen.N_NO, n_no)
    assert set(Sc.loc[Sc["screen"] == "yes", "row_id"]) <= set(S["row_id"])
    # weight = 1 / (pi1 x pi2): each region's weights add up to its articles in the frame
    assert S.loc[S["region"] == "coarse", "final_weight"].sum() == pytest.approx(int(hit.sum()))
    assert S.loc[S["region"] == "dropped", "final_weight"].sum() == pytest.approx(int((~hit).sum()))
    lw = tmp_path / "label"
    LM = label.make_batches(S, lw, seed=4)
    for fp in sorted((lw / "in").glob("*.json")):
        hs = json.loads(fp.read_text())["headlines"]
        (lw / "out" / f"{fp.stem}.jsonl").write_text(
            "\n".join(json.dumps({"id": h["id"], **fake_labeller(h["headline"])}) for h in hs) + "\n")
    lrecs = {}
    for b, g in LM.groupby("batch"):
        lrecs.update({r["id"]: r for r in label.check_batch(lw / "out" / f"{b}.jsonl", g["blind_id"].tolist())[0]})
    T = label.carry(S, label.table(S, LM, lrecs, {b: "claude-opus-5-5" for b in LM["batch"]}))
    T.to_parquet(config.week_file(WEEK, "labels.parquet"), index=False)
    manifest.register(config.week_file(WEEK, "labels.parquet"), rows=len(T))
    ev = evaluate.Evaluator([WEEK], (0.3,), n_boot=100)
    assert not ev.jev and list(ev.refs) == [evaluate.MAIN, evaluate.NON_EN]       # no Jev references
    coarse = methods.load("coarse")
    outs = ev.run(coarse)
    r, _ = ev.score(outs, evaluate.MAIN)
    P = ev.refs[evaluate.MAIN].P
    kept_w = P.loc[P["stratum"] == "coarse|all", "weight"].sum()
    assert r["recall"] == pytest.approx(kept_w / P["weight"].sum())    # coarse misses every coarse-miss positive
    assert 0 <= r["recall_cp_lower"] <= r["recall"]
    assert ev.kept_after_jev(outs) is None and "tag_sector" not in ev.diagnostics(outs)[0]["by"]
    ev.runtime["coarse"] = {WEEK: 1.0}
    res = report.write_method("coarse", coarse, ev, outs, final=False)
    md = (report.RESULTS / "coarse.md").read_text()
    assert res["selection"]["diff_vs_coarse"] == 0 and "no Jev answers" in md and evaluate.WIDE not in res["by_reference"]
    # a mining week's outputs: labelled rows with every frame field, and the summary page
    M = mine.table(WEEK)
    assert len(M) == len(T) and set(frame.columns(WEEK)) <= set(M.columns) and (M["label_id"] == T["label_id"]).all()
    assert (M["title"] == frame.load_rows(WEEK, ["title"], T["row_id"])["title"].to_numpy()).all()
    page = mine.summary([WEEK])
    rel = T[(T["region"] == "dropped") & (T["llm_label"] == "relevant")]
    assert f"## Relevant titles in coarse-miss ({len(rel)})" in page and page.count(f"| {WEEK} |") == 3 + len(rel)


def test_mining_week_sizes(monkeypatch):
    monkeypatch.setattr(config, "MINE_WEEKS", (WEEK,))
    monkeypatch.setattr(screen, "MINE_N_HIT_LABEL", {WEEK: 1500})
    assert screen.sizes(WEEK) == (3000, 60000, 0, 1500)
    assert screen.sizes(config.TEST_WEEK) == (3000, 30000, 1000, None)


def test_mining_phase2(monkeypatch):
    """A mining week labels every screen yes, none of the no's, and a random sample of its coarse-hit phase-1 rows."""
    monkeypatch.setattr(config, "MINE_WEEKS", (WEEK,))
    monkeypatch.setattr(screen, "MINE_N_HIT_LABEL", {WEEK: 6})
    P1 = pd.DataFrame({"week": WEEK, "row_id": range(30), "region": ["coarse"] * 10 + ["dropped"] * 20,
                       "pi1": [0.5] * 10 + [0.1] * 20})
    Sc = pd.DataFrame({"week": WEEK, "row_id": range(10, 30), "screen": ["yes"] * 4 + ["no"] * 16})
    S, info = screen.phase2(P1, Sc, seed=1)
    assert S["lstratum"].value_counts().to_dict() == {"coarse|all": 6, "dropped|screen-yes": 4}
    assert info["strata"][f"{WEEK}|dropped|screen-no"]["sampled"] == 0
    hit = S[S["lstratum"] == "coarse|all"]
    assert np.allclose(hit["final_weight"], 1 / (0.5 * 0.6))
    assert np.allclose(S.loc[S["lstratum"] == "dropped|screen-yes", "final_weight"], 10.0)


def test_label_file_versions(monkeypatch):
    monkeypatch.setattr(config, "WEEK_LABEL_ROUND", {WEEK: (2, "")})
    assert config.label_file(WEEK, "labels.parquet") == config.week_file(WEEK, "labels_v2.parquet")
    assert config.label_file(WEEK, "batches") == config.week_file(WEEK, "batches_v2")
    assert config.label_file(config.TEST_WEEK, "labels.parquet") == config.week_file(config.TEST_WEEK, "labels.parquet")


def test_screen_check(monkeypatch):
    """The screen's check on tune-week labels: every relevant title, a random sample of none, weighted yes rates."""
    monkeypatch.setattr(screen, "N_CHECK_NONE", 10)
    lab = ["relevant"] * 4 + ["none"] * 20 + ["borderline"] * 2
    region = ["coarse", "coarse"] + ["dropped"] * 24
    T = pd.DataFrame({"week": WEEK, "row_id": range(26), "region": region, "lstratum": [r + "|x" for r in region],
                      "llm_label": lab, "final_weight": [1.0, 1.0] + [10.0] * 24})
    C = screen.check_sample(T, seed=1)
    assert len(C) == 14 and (C["check_pi"] == [1.0] * 4 + [0.5] * 10).all()
    assert set(C["row_id"]) >= {0, 1, 2, 3} and not set(C["row_id"]) & {24, 25}
    none_ids = sorted(C.loc[C["check_pi"] < 1, "row_id"])
    yes = {0, 1, 2, *none_ids[:2]}                                      # relevant row 3 (coarse-miss) screened no
    Sc = C.assign(screen=["yes" if r in yes else "no" for r in C["row_id"]])
    r = screen.check_summary(Sc, T)
    assert (r["relevant"]["yes"], r["relevant"]["n"]) == (3, 4)
    assert r["relevant"]["by_region"]["dropped"]["rate"] == 0.5 and r["relevant"]["coarse_miss_weighted_rate"] == 0.5
    assert (r["none"]["yes"], r["none"]["n"]) == (2, 10) and r["all_checked"]["rate"] == pytest.approx(5 / 14)
    # coarse-miss articles 24 x 10 = 240: yes 10 (relevant) + 2 x 10 / 0.5 (none); borderline 20 more at most
    m = r["coarse_miss_yes_rate"]
    assert m["if_borderline_no"] == pytest.approx(50 / 240) and m["if_borderline_yes"] == pytest.approx(70 / 240)
    assert r["expected_yes_in_sample"] == [round(screen.N_MISS * 50 / 240), round(screen.N_MISS * 70 / 240)]


def test_mine_rules():
    """Rules written from the mining week: positive patterns catch what coarse misses, exclusions drop stock notes and
    never a title a positive rule or coarse keeps for a trade reason; every mine_* method loads with the right weeks."""
    from trade_risk_processor.layer1_eval import mine_rules
    f = pd.DataFrame({
        "title": ["Drone attacks hit two ships in the sea, one crew member missing",
                  "Union authorizes strike at memory chip plant over bonus dispute",
                  "Acme Corp (NYSE:ACM) Shares Bought by Example Wealth Management",
                  "Yankees trade pitcher to Red Sox before the deadline",
                  "Government raises tariffs on imported steel"],
        "english": True, "DocumentIdentifier": ["https://x.com/a", "https://x.com/b", "https://x.com/c", "https://x.com/d",
                                                "https://x.com/e"],
        "Themes": "", "V2Themes": ["MARITIME_INCIDENT,10;MARITIME_INCIDENT,40", "", "", "", ""], "Locations": "",
        "SourceCommonName": ["a.com", "b.com", "themarketsdaily.com", "d.com", "e.com"]}, index=pd.Index([1, 2, 3, 4, 5], name="row_id"))
    P = mine_rules.positive(f)
    assert P.loc[1, "ship_attack"] and P.loc[2, "labour_strike"] and not P.loc[3].any() and not P.loc[4].any()
    assert mine_rules.theme(f, "MARITIME_INCIDENT", 2).tolist() == [True, False, False, False, False]
    assert mine_rules.exclusions(f).tolist() == [False, False, True, True, False]
    k = mine_rules.keep(f, themes={"MARITIME_INCIDENT": 1})
    assert k.tolist() == [True, True, False, False, True] and k.index.equals(f.index)
    assert methods.load("mine_rules_x").layer1(f).tolist() == [True, True, False, False, True]
    assert methods.load("mine_x").layer1(f).tolist() == [False, True, False, False, True]   # row 2: "strike at" is coarse
    for name in methods.available():
        if name.startswith("mine_"):
            m = methods.load(name)
            assert "20261005" in m.DERIVED_FROM and config.TEST_WEEK not in m.DERIVED_FROM and mine_rules in m.SOURCES
    # the shared module's text is part of the fingerprint
    assert methods.fingerprint(methods.load("mine_rules_x")) != methods.fingerprint(methods.load("mine_rules_mi_x"))


def test_mine_vocab():
    """Vocabulary pair rules: a goods word with a government word, an asset with a shock, a union with a strike; the
    ambiguous words (a car crash) stay out; the methods drop the exclusions."""
    from trade_risk_processor.layer1_eval import mine_vocab
    f = pd.DataFrame({
        "title": ["Ministry imposes quota on sugar exports", "Drone attack shuts refinery", "Workers at the port walk out on strike",
                  "Two killed in car crash on highway", "Acme Corp (NYSE:ACM) Shares Bought by Example Wealth Management"],
        "english": True, "DocumentIdentifier": [f"https://x.com/{i}" for i in range(5)], "Themes": "", "V2Themes": "",
        "Locations": "", "SourceCommonName": "x.com"}, index=pd.Index(range(10, 15), name="row_id"))
    P = mine_vocab.positive(f)
    assert P.loc[10, "goods_x_gov"] and P.loc[11, "assets_x_shock"] and P.loc[12, "labour_x_action"] and not P.loc[13].any()
    assert set(mine_vocab.positive(f, ["instruments"]).columns) == {"instruments"}
    assert methods.load("mine_vocab_x").layer1(f).tolist() == [True, True, True, False, False]
    lean = methods.load("mine_vocab_lean_x")
    assert set(mine_vocab.NO_OWN_FIND) < set(mine_vocab.RULES) and lean.layer1(f).index.equals(f.index)
    for name in ("mine_vocab_x", "mine_vocab_lean_x"):
        m = methods.load(name)
        assert set(mine_vocab.DERIVED_FROM) <= set(m.DERIVED_FROM) and config.TEST_WEEK not in m.DERIVED_FROM
        assert mine_vocab in m.SOURCES and mine_rules_module() in m.SOURCES


def mine_rules_module():
    from trade_risk_processor.layer1_eval import mine_rules
    return mine_rules


def test_screen_subsample(monkeypatch):
    """A random subset of a frozen screen map's batches: the kept coarse-miss rows carry pi1 scaled by the share kept,
    coarse-hit rows are unchanged, and the screen-round files get _v<n> names."""
    P1 = pd.DataFrame({"week": WEEK, "row_id": range(50), "region": ["coarse"] * 10 + ["dropped"] * 40,
                       "pi1": [0.5] * 10 + [0.2] * 40})
    M = pd.DataFrame({"blind_id": [f"b{i}" for i in range(40)], "week": WEEK, "row_id": range(10, 50),
                      "batch": [f"s{i // 10 + 1:03d}" for i in range(40)]})
    P2, M2, info = screen.subsample(P1, M, 2, seed=3)
    assert M2["batch"].nunique() == 2 and len(M2) == 20 and info["share"] == 0.5
    assert (P2["region"] == "coarse").sum() == 10 and np.allclose(P2.loc[P2["region"] == "coarse", "pi1"], 0.5)
    d = P2[P2["region"] == "dropped"]
    assert set(d["row_id"]) == set(M2["row_id"]) and np.allclose(d["pi1"], 0.1)
    assert screen.subsample(P1, M, 2, seed=3)[2]["kept"] == info["kept"]
    monkeypatch.setattr(config, "WEEK_SCREEN_ROUND", {WEEK: (2, 2, "")})
    assert config.screen_file(WEEK, "screen.parquet") == config.week_file(WEEK, "screen_v2.parquet")
    assert config.screen_file(config.TEST_WEEK, "phase1.parquet") == config.week_file(config.TEST_WEEK, "phase1.parquet")
    Sc = screen.screen_table(M2, {b: {"maybe_trade": "yes"} for b in M2["blind_id"]}, {"s001": "m"}, "high")
    assert (Sc["screen_effort"] == "high").all()


def test_mine_vocab2():
    """Round 3 adds rules to mine_vocab without changing it: a freight-link accident, a commodity price move."""
    from trade_risk_processor.layer1_eval import mine_vocab, mine_vocab2
    f = pd.DataFrame({"title": ["Nineteen hurt after train and bus crash at the tunnel entrance", "Memory chip costs soar",
                                "Local band plays at the town hall"],
                      "english": True, "DocumentIdentifier": [f"https://x.com/{i}" for i in range(3)], "Themes": "",
                      "V2Themes": "", "Locations": "", "SourceCommonName": "x.com"}, index=pd.Index(range(3), name="row_id"))
    P = mine_vocab2.positive(f)
    assert set(mine_vocab.RULES) < set(P.columns) and P.loc[0, "link_accident"] and P.loc[1, "commodity_price"]
    assert methods.load("mine_vocab2_x").layer1(f).tolist() == [True, True, False]
    assert methods.load("mine_vocab_x").layer1(f).tolist() == [False, False, False]


def test_reselect():
    """Stored results are re-checked against the current threshold; an in-sample week alone does not meet condition 1."""
    weeks = {"20260921": {"recall": 0.943, "in_sample": True}, "20260928": {"recall": 0.941, "in_sample": False}}
    sel = {"keep_rule": True, "runtime_ok": True, "condition_2": True, "weeks": weeks, "condition_1": False,
           "eligible": False}
    new = evaluate.reselect(sel)
    assert evaluate.RECALL_MIN == 0.94 and new["recall_min"] == 0.94
    assert all(v["ok"] for v in new["weeks"].values()) and new["condition_1"] and new["eligible"]
    low = {**weeks, "20260928": {"recall": 0.935, "in_sample": False}}
    assert not evaluate.reselect(sel | {"weeks": low})["condition_1"]
    assert not evaluate.reselect(sel | {"condition_2": False})["eligible"]
    assert evaluate.reselect({"keep_rule": False, "why_not": "x"}) == {"keep_rule": False, "why_not": "x"}


def test_slim():
    """Slim coarse: one theme table on Themes for any language, LOOSE_KW and DISRUPTION_KW kept, EXTRA_KW dropped."""
    from trade_risk_processor.layer1_eval import slim
    f = pd.DataFrame({"title": ["Handelspolitik: neue Regeln", "Council hails oil deal signed on Monday",
                                "Exports fall in the quarter", "Floods hit the valley", "Local band plays at the town hall",
                                "Exports fall in the quarter"],
                      "english": [False, True, True, True, True, True],
                      "DocumentIdentifier": [f"https://x.com/{i}" for i in range(6)],
                      "Themes": ["WB_776_TRADE_POLICY", "", "", "", "", ""], "V2Themes": "", "Locations": "",
                      "SourceCommonName": ["x.com"] * 5 + ["marketbeat.com"]}, index=pd.Index(range(6), name="row_id"))
    assert rules.coarse(f).tolist() == [False, True, True, True, False, True]      # EXTRA_KW passes row 1
    assert slim.keep(f).tolist() == [True, False, True, True, False, False]
    assert methods.load("slim_x").layer1(f).tolist() == [True, False, True, True, False, False]
    assert methods.load("slim_nothemes_x").layer1(f).tolist() == [False, False, True, True, False, False]
    assert len(slim.THEMES) == 24 and "V2Themes" not in slim.COLUMNS
    assert methods.fingerprint(methods.load("slim_x")) != methods.fingerprint(methods.load("slim_nothemes_x"))


def test_mine_vocab_merged_coarse():
    """mine_vocab keeps coarse's parts in merged form: LOOSE_KW and EXTRA_KW term by term in the instrument list (title
    only), STRONG, WEAK and CQIAO_THEMES as one table on Themes; on English titles that passes what coarse passed."""
    from trade_risk_processor.layer1_eval import mine_vocab
    assert "(?i)" + mine_vocab.alt(mine_vocab.LOOSE_TERMS) == rules.LOOSE_KW.pattern
    assert "(?i)" + mine_vocab.alt(mine_vocab.EXTRA_TERMS) == rules.EXTRA_KW.pattern
    assert mine_vocab.INSTRUMENTS == [*mine_vocab.INSTRUMENT_TERMS, *mine_vocab.LOOSE_TERMS, *mine_vocab.EXTRA_TERMS]
    assert mine_vocab.THEMES == rules.STRONG | rules.WEAK | rules.CQIAO_THEMES and len(mine_vocab.THEMES) == 24
    f = pd.DataFrame({
        "title": ["Exports fall in the quarter", "Local band plays at the town hall", "Council hails oil deal signed",
                  "Port authority names new chief", "Ausfuhren: neue Zölle auf Stahl"],
        "english": [True, True, True, True, False],
        "DocumentIdentifier": ["https://x.com/a", "https://x.com/news/tariffs-hit-exports", "https://x.com/c",
                               "https://x.com/d", "https://x.com/e"],
        "Themes": ["", "", "", "WB_167_PORTS", "WB_776_TRADE_POLICY"], "V2Themes": ["", "", "", "WB_167_PORTS,5", ""],
        "Locations": "", "SourceCommonName": "x.com"}, index=pd.Index(range(5), name="row_id"))
    P = mine_vocab.positive(f, ["instruments"])["instruments"]
    assert P.tolist() == [True, False, True, False, False]           # LOOSE_KW / EXTRA_KW read the title, not the URL
    assert mine_vocab.base(f).tolist() == [False, False, False, True, True]
    new = methods.load("mine_vocab_x").layer1(f)
    old = (rules.coarse(f) | mine_vocab.positive(f).any(axis=1)) & ~mine_rules_module().exclusions(f)
    assert new[f["english"]].equals(old[f["english"]]) and new.loc[4] and not old.loc[4]
    assert set(mine_vocab.COLUMNS) == {"title", "DocumentIdentifier", "Themes", "SourceCommonName"}
