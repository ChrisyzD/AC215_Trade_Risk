"""The layer-3 evaluation's labelling tools without frozen data: the labellers' copy of the guideline is blind, the
batches carry no ids or scores, every answer is checked, labels flatten like Gemini's answers, and repeat
consistency."""

import json

import pandas as pd
import pytest

from trade_risk_processor import layer3
from trade_risk_processor.layer3_eval import label

POLICY = {"implementers": ["US"], "affected": ["CN"], "instrument": "import_barrier", "direction": "restrictive",
          "stage": "passed", "evidence": "decision", "products": "steel", "hs_codes": ["7208"],
          "effective_date": "2026-11", "measure_name": None, "more_measures": False}


def rec(i, label_="relevant", category="policy", **kw):
    r = {"id": i, "label": label_, "category": category, "borderline_type": None, "text_ok": True,
         "confidence": "high", "sectors": ["metals"], "note": "why", "policy": None, "disruption": None}
    if (label_, category) == ("relevant", "policy"):
        r["policy"] = dict(POLICY)
    if label_ == "none":
        r["sectors"] = []
    return r | kw


def test_the_labellers_guideline_is_blind():
    g = label.guideline_text()
    assert g.startswith("# Labelling guideline") and "## 1. label and category" in g and "`trade_agreement`" in g
    lower = g.lower()
    assert not any(w in lower for w in ("gemini", "jev", "layer", "prompt", "claude", "model"))   # oil pipelines stay
    assert "labeller: " not in g and "How this maps" not in g


def test_batches_are_blind(tmp_path, monkeypatch):
    fake = {i: {"title": f"t{i}", "source": "s", "seen": "2026-09-21", "url_words": "u", "text": "body"}
            for i in range(45)}
    monkeypatch.setattr(label, "payloads", lambda week, ids: {int(i): fake[int(i)] for i in ids})
    wd, mp = tmp_path / "work", tmp_path / "maps" / "r.parquet"
    M = label.make_batches("20260921", range(45), wd, mp, "r", batch=20, repeat_share=0.1)
    assert sorted(M["batch"].unique()) == ["rm001", "rm002", "rm003", "rr001"]
    assert M["blind_id"].is_unique and int(M["repeat"].sum()) == 4 and set(M.loc[~M["repeat"], "row_id"]) == set(range(45))
    assert (wd / "guideline.md").read_text() == label.guideline_text()
    assert (wd / "instructions.md").read_text() == label.INSTRUCTIONS
    sent = json.loads((wd / "in" / "rm001.json").read_text())["articles"]
    assert len(sent) == 15 and all(set(a) == {"id", "title", "source", "seen", "url_words", "text"} for a in sent)
    assert pd.read_parquet(mp).equals(M) and not (wd / "map.parquet").exists()
    with pytest.raises(SystemExit, match="were made already"):
        label.make_batches("20260921", range(45), wd, mp, "r")


def _write(path, recs):
    path.write_text("".join(json.dumps(r) + "\n" for r in recs))


def test_check_batch(tmp_path):
    p = tmp_path / "b.jsonl"
    good = [rec("a"), rec("b", "none", "none"),
            rec("c", "borderline", "disruption", borderline_type="price_no_event"),
            rec("d", "relevant", "disruption", sectors=["all_goods"],
                disruption={"disruption_type": "strike", "countries": ["CA"], "place": "Montreal",
                            "chokepoint": "none", "status": "ongoing"})]
    _write(p, good)
    recs, problems = label.check_batch(p, ["a", "b", "c", "d"])
    assert problems == [] and len(recs) == 4
    bad = [rec("a", policy=None), rec("b", "none", "policy"), rec("c", "borderline", "policy"),
           rec("e", confidence="sure"), rec("f", policy=dict(POLICY, hs_codes=["720810"]))]
    _write(p, bad + [{"id": "g"}])
    recs, problems = label.check_batch(p, ["a", "b", "c", "x"])
    assert problems == ["a: policy must be an object exactly when relevant policy",
                        "b: label and category disagree", "c: borderline_type None",
                        "e: text_ok or confidence", "f: a policy value is not allowed", "line 6: keys ['id']",
                        "ids differ: 1 missing, 2 unexpected, 0 duplicated"]
    assert label.check_batch(tmp_path / "none.jsonl", ["a"]) == ([], ["missing output file"])


def test_labels_flatten_like_gemini_answers_and_consistency():
    M = pd.DataFrame({"blind_id": ["a", "b", "c"], "week": "20260921", "row_id": [7, 8, 7],
                      "batch": ["rm001", "rm001", "rr001"], "repeat": [False, False, True]})
    recs = {"a": rec("a", policy=dict(POLICY, affected=["uk"])), "b": rec("b", "none", "none"),
            "c": rec("c", "borderline", "policy", borderline_type="commentary_no_measure", policy=None)}
    models = {"rm001": {"model": "claude-opus-5-5", "effort": "medium"}}
    L = label.table(M, recs, models)
    assert L["row_id"].tolist() == [7, 8] and L["relevant"].tolist() == [True, False]
    flat, _ = layer3.normalise(recs["a"])
    assert L.iloc[0]["affected"] == ["GB"] == flat["affected"] and L.iloc[0]["effective_date"] == "2026-11"
    assert L.iloc[0]["model"] == "claude-opus-5-5" and L.iloc[0]["confidence"] == "high"
    c = label.consistency(M, recs)
    assert c["n"] == 1 and c["label_agree"] == 0.0 and c["relevant_agree"] == 0.0
    assert label.consistency(M[~M["repeat"]], recs) == {"n": 0}


def test_a_results_file_of_another_identity_is_not_overwritten(tmp_path):
    """Results are named by the variant string, and "v1" names the profile's model of the day: a file recording
    another identity, or none, must not be replaced (it happened once: flash-lite's v1 results)."""
    from trade_risk_processor.layer3_eval import report
    lite = {"prompt": "v1", "fingerprint": "9e3bf52da764", "model": "gemini-3.5-flash-lite", "thinking": "MINIMAL"}
    flash = {"prompt": "v1", "fingerprint": "32016019b11d", "model": "gemini-3.8-flash", "thinking": "LOW"}
    p = tmp_path / "v1-20260921.json"
    report._guard(p, "identity", flash)                       # no file yet: fine
    p.write_text(json.dumps({"identity": lite}))
    report._guard(p, "identity", lite)                        # the same identity: fine
    with pytest.raises(SystemExit, match="Name the variant with its model"):
        report._guard(p, "identity", flash)
    p.write_text(json.dumps({"a": "v1", "b": "v2"}))          # a file from before identities were recorded
    with pytest.raises(SystemExit, match="an unrecorded identity"):
        report._guard(p, "identities", {"a": flash, "b": lite})
