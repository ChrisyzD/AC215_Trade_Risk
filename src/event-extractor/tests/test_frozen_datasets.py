"""The frozen research datasets, with the local data folder (skipped without it). Read only: every check reads the
pinned runs and writes only under tmp_path.

- frozen policy mentions (1,803) and disruption-v1 (1,371; 495 / 546 / 330 by partition) at their pinned runs;
- every disruption article accounted for: eligible = ok + no_events + the 4 known failures, per model;
- policy and disruption read the same layer-3 runs, and every frozen policy article has the same text and chunks in
  the event input the disruption extractor read;
- the code reproduces the disruption runs from the cache alone (no request), and the unified table from them.
"""

import json
import os
from pathlib import Path

import pandas as pd
import pytest

from trade_risk_event_extractor import config, extractrun, inputs, pins, runs, unified

LOCAL = Path(os.environ.get("EXTRACTOR_LOCAL_DATA") or config.REPO_ROOT / "data" / "dev")
E = LOCAL / "events"
PINS = E / "extraction_campaigns/disruption-v1/pins.json"
pytestmark = pytest.mark.skipif(not PINS.exists(), reason="no local data")

DAYS = ("20261012", "20261026", "20261109", "20261116")
PARTITION = {"20261012": "train", "20261026": "validation", "20261109": "validation", "20261116": "test"}
POLICY = ("identity_v2/mentions", "20261130T205933629918Z-0a6a99",
          "02d5b785cdce8979fba4d3a2d7093e8c15c8cfe9252b5bda89155eea792ca77f")
DISRUPTION = ("disruption_mentions", "20261203T022754607734Z-15eef3",
              "3a2913853402226927bc7d4b028c2cbfcb4335c29bcd1be4d1e64d0e85bb3911")
UNIFIED = ("event_mentions", "20261203T022755060257Z-e8034c",
           "d34d44e93012e9f9e274c7c744172bde00ab9558f87f9bfb214ff8cf54e89760")
PINS_SHA = "e426415fca0e54a854dd0baa0a14edcd6a091657f3b1931b3193084a29bc6b09"
MENTIONS = {"20261012": 495, "20261026": 282, "20261109": 264, "20261116": 330}
FAILED = {"dcbaba8d24c77d49": "invalid_output", "7fb88c3cea87c1a5": "api_error",
          "dacd48cdb24213f0": "invalid_output", "12ac62113225d880": "api_error"}
GEMINI, DEEPSEEK = config.LLM["model"], config.FALLBACK_MODELS["deepseek"]["model"]
POLICY_INPUTS = {"20261012": E / "policy_input/20261012", **{d: E / "expansion_v1/policy_input" / d for d in DAYS[1:]}}


def _pinned(folder: str, run_id: str, sha: str) -> tuple[Path, dict]:
    d = runs.run_dir(E / folder, run_id)
    assert runs.sha256(d / runs.MANIFEST) == sha, folder
    m = json.loads((d / runs.MANIFEST).read_text())
    assert runs.valid(d, m) and runs.current(E / folder)[1]["run_id"] == run_id, folder
    return d, m


@pytest.fixture(scope="module")
def formal():
    assert runs.sha256(PINS) == PINS_SHA                          # the pins the annotation session froze on
    return pins.read(PINS, data_dir=LOCAL)                        # repo-root-relative dirs (disruption-v1's pins)


def test_frozen_policy_mentions():
    d, _ = _pinned(*POLICY)
    F = pd.read_parquet(d / "mentions.parquet")
    assert len(F) == 1803 and F["mention_id"].is_unique and F["mention_id"].str.contains(":m").all()
    assert F.groupby("day").size().to_dict() == {"20261012": 617, "20261026": 397, "20261109": 266, "20261116": 523}
    assert F[["day", "partition"]].drop_duplicates().set_index("day")["partition"].to_dict() == PARTITION


def test_every_disruption_article_is_accounted_for(formal):
    tot = {}
    for day in DAYS:
        d, m = formal[day]
        R = pd.read_parquet(d / "article_results.parquet")
        M = pd.read_parquet(d / "event_mentions.parquet")
        r = E / "l3_event" / day
        data = extractrun.load(r / "dataset", r / "fulltext")
        assert data["dataset"][1]["run_id"] == m["dataset_run"]["run_id"] and data["text"][1]["run_id"] == m[
            "text_run"]["run_id"]
        eligible, _ = extractrun.select(data, "tiers", None, ("D_core", "E_adjacent"))
        assert sorted(R["article_id"]) == sorted(eligible) and len(M) == MENTIONS[day] and M["event_mention_id"].is_unique
        assert (R.set_index("article_id")["n_mentions"].sum() == len(M))
        assert m["settings"]["prompt_version"] == "extract-disruption-v1"
        for r in R.itertuples():
            tot.setdefault(r.model, {}).setdefault(r.status, 0)
            tot[r.model][r.status] += 1
        bad = R[~R["status"].isin(["ok", "no_events"])].set_index("article_id")["status"].to_dict()
        assert bad == {a: s for a, s in FAILED.items() if a in bad}
    assert sum(sum(v.values()) for v in tot.values()) == 1065
    assert tot == {GEMINI: {"ok": 553, "no_events": 145, "invalid_output": 1, "api_error": 2},
                   DEEPSEEK: {"ok": 299, "no_events": 64, "invalid_output": 1}}      # the 2 unanswered: model asked
    assert sum(MENTIONS.values()) == 1371 and MENTIONS["20261012"] == 495 and MENTIONS["20261116"] == 330
    assert MENTIONS["20261026"] + MENTIONS["20261109"] == 546


def test_unified_tables_are_the_frozen_policy_and_the_formal_disruption_mentions(formal):
    fd, _ = _pinned(*POLICY)
    dd, dm = _pinned(*DISRUPTION)
    ud, um = _pinned(*UNIFIED)
    D = pd.read_parquet(dd / "event_mentions.parquet")
    U = pd.read_parquet(ud / "event_mentions.parquet")
    formal_ids = set().union(*(set(pd.read_parquet(formal[d][0] / "event_mentions.parquet")["event_mention_id"])
                               for d in DAYS))
    assert len(D) == 1371 and set(D["mention_id"]) == formal_ids
    assert U.groupby("event_type").size().to_dict() == {"policy": 1803, "disruption": 1371}
    assert set(U.loc[U["event_type"] == "policy", "mention_id"]) == set(
        pd.read_parquet(fd / "mentions.parquet")["mention_id"])
    assert um["policy_frozen"]["run_id"] == POLICY[1] and dm["limitations"]["mixed_model_extraction"]["event_types"] == [
        "disruption"] and um["counts"]["by_type_and_model"][f"disruption / {DEEPSEEK}"] == 577
    assert {s["run_id"] for s in dm["sources"]} == {formal[d][1]["run_id"] for d in DAYS}


def test_mixed_reference_exports_name_only_frozen_mentions():
    """The v3 reference exports mix both scopes: their policy ids are held to the frozen policy table (test_unified),
    their disruption ids to the formal disruption-v1 mentions here."""
    dd, _ = _pinned(*DISRUPTION)
    D = set(pd.read_parquet(dd / "event_mentions.parquet")["mention_id"])
    files = [p for p in sorted((E / "identity_v2/reference/v3").glob("**/*.parquet"))
             if p.name in ("assignments.parquet", "pairs.parquet", "constraints.parquet")]
    if not files:
        pytest.skip("no v3 reference exports")
    other = set().union(*({i for i in unified._ids_in(p) if not unified._is_policy_id(i)} for p in files))
    assert other and other <= D


def test_policy_and_disruption_read_the_same_layer3_output(formal):
    """Same layer-3 run (id and manifest hash) per day, and the same text and chunks for every frozen policy article."""
    fd, _ = _pinned(*POLICY)
    F = pd.read_parquet(fd / "mentions.parquet", columns=["article_id", "day", "extraction"]).drop_duplicates("article_id")
    for day in DAYS:
        pi = runs.current(POLICY_INPUTS[day])[1]["layer3"]
        ei = runs.current(E / "event_input" / day)[1]
        assert ei["layer3"]["run_id"] == pi["run_id"] and ei["layer3"]["manifest_sha256"] == pi["manifest_sha256"], day
        assert ei["builder"]["source_sha256"] == inputs.SOURCE_SHA         # `day` keeps these input runs
        td = runs.current(E / "l3_event" / day / "fulltext")[0]
        T = pd.read_parquet(td / "text_articles.parquet", columns=["article_id", "text_sha256"]).set_index("article_id")
        C = pd.read_parquet(td / "chunks.parquet", columns=["chunk_id", "article_id", "char_start", "char_end"])
        mine = F[F["day"] == day]
        for src, g in mine.groupby("extraction"):              # the text run each policy source extraction read
            ext = next(p for p in E.glob(f"**/runs/{_source_run(fd, src)}/manifest.json") if "/cache/" not in str(p))
            tr = json.loads(ext.read_text())["text_run"]
            sd = next(p.parent for p in E.glob(f"**/runs/{tr['run_id']}/manifest.json"))
            S = pd.read_parquet(sd / "text_articles.parquet", columns=["article_id", "text_sha256"]).set_index("article_id")
            ids = list(g["article_id"])
            assert set(ids) <= set(T.index), (day, src)
            assert (S.loc[ids, "text_sha256"] == T.loc[ids, "text_sha256"]).all(), (day, src)
            SC = pd.read_parquet(sd / "chunks.parquet", columns=["chunk_id", "article_id", "char_start", "char_end"])
            key = ["chunk_id", "article_id", "char_start", "char_end"]
            a = SC[SC["article_id"].isin(ids)].sort_values(key).reset_index(drop=True)
            b = C[C["article_id"].isin(ids)].sort_values(key).reset_index(drop=True)
            pd.testing.assert_frame_equal(a, b, check_dtype=False)


def _source_run(frozen_dir: Path, key: str) -> str:
    return json.loads((frozen_dir / runs.MANIFEST).read_text())["extractions"][key]["run_id"]


def test_the_disruption_dataset_is_reproduced_from_the_cache_alone(formal, tmp_path):
    out = []
    for day in DAYS:
        d, m = formal[day]
        r = E / "l3_event" / day
        again = extractrun.run("tiers", tiers=("D_core", "E_adjacent"), scope="disruption", allow_large=True,
                               accept=("deepseek",), allow_uncached=True, dataset_dir=r / "dataset",
                               text_dir=r / "fulltext", out_dir=tmp_path / day, cache_dir=E / "llm_cache")
        assert not again["live"] and again["settings"] == m["settings"] and again["selection"] == m["selection"], day
        assert again["outputs"] == m["outputs"], day                      # byte-identical tables
        out.append(runs.run_dir(tmp_path / day, again["run_id"]))
    unified.publish(out, tmp_path / "unified")
    a = pd.read_parquet(runs.current(tmp_path / "unified")[0] / "event_mentions.parquet")
    b = pd.read_parquet(_pinned(*DISRUPTION)[0] / "event_mentions.parquet")
    assert (a["extraction_run"] != b["extraction_run"]).all()             # only the (new) source run ids differ
    pd.testing.assert_frame_equal(a.drop(columns="extraction_run"), b.drop(columns="extraction_run"))
