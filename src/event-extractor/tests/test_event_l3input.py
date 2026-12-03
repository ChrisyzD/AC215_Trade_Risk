"""Layer 3 input for event extraction (l3input), offline: a synthetic policy-input run -> dataset and full-text runs in
extractrun's formats (ids, tiers, l3_ context, lineage, text hashes, layout), explicit exclusions, refusal of a changed
input, kept runs, the dry run by tier with a pilot that leaves held-out gold articles out, and an extraction run with a
fake model on the result. No model SDK and no network."""

import hashlib
import json

import pandas as pd
import pytest
from test_event_extraction import FakeClient

from trade_risk_event_extractor import runs
from trade_risk_event_extractor import build, config, extraction, extractrun, l3input

DAY = "20261012"
BODY = ("Officials in {c} confirmed on Monday that the government raised import tariffs on steel and aluminium "
        "products from {d}, in a decision published in the official gazette. The measure takes effect next month "
        "and covers a long list of goods, the trade ministry said in a statement. Exporters warned that the decision "
        "could reduce shipments, while industry groups in {c} welcomed the protection for domestic producers. "
        "Analysts said the move follows months of negotiations that failed to resolve the dispute over market "
        "access and subsidies, and that further talks are planned before the end of the year.")


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def row(i: int, tier: str, text: str | None = None, url: str | None = None, **kw) -> dict:
    title = f"Country{i} raises steel import tariffs on Partner{i}"
    text = text if text is not None else f"{title}\n" + BODY.format(c=f"Country{i}", d=f"Partner{i}")
    return {"GKGRECORDID": f"20261012000000-{i}", "tier": tier, "title": title, "SourceCommonName": f"site{i}.com",
            "url": url or f"https://site{i}.com/news/{i}", "final_url": None,
            "crawl_time": pd.Timestamp("2026-10-12T01:00:00Z"), "pub_date": "2026-10-12",
            "available_at": pd.Timestamp("2026-11-12T04:52:00Z"), "l3_label": "relevant", "l3_category": "policy",
            **{f"l3_{c}": None for c in l3input.L3_FIELDS if c not in ("label", "category")},
            "l3_summary": f"Layer three summary {i} that must never reach a prompt",
            "l3_measure_name": "Steel safeguard", "l3_more_measures": i % 2 == 0, "l3_instrument": "import_barrier",
            "l2_score": 0.9, "text_chars_judged": min(len(text), 8000), "text_chars_full": len(text),
            "text_sha256_full": sha(text), "sent_sha256": sha(text[:8000]), "text_matches_judged": True, "text": text,
            **kw}


def publish_input(root, rows: list[dict], pool: int = 30) -> dict:
    PI = pd.DataFrame(rows)
    d = root / "policy_input" / DAY
    run_id = runs.new_run_id()
    tmp = runs.begin(d, run_id)
    PI.to_parquet(tmp / "input.parquet", index=False)
    m = {"day": DAY, "run_id": run_id, "version": "policy-input-v1", "counts": {"rescue_pool": pool},
         "layer3": {"run_id": "L3RUN", "manifest_sha256": "x"}, "layer2": {"run_id": "L2RUN"},
         "layer1": {"run_id": "L1RUN"},
         "outputs": {"input.parquet": {"rows": len(PI), "sha256": runs.sha256(tmp / "input.parquet")}}}
    runs.publish(d, tmp, m)
    return m


def gold_run(root, url: str, split: str):
    """A minimal selected gold dataset run: one article in `split`."""
    d = root / "event_gold"
    run_id = runs.new_run_id()
    tmp = runs.begin(d, run_id)
    aid = build.article_id(url)
    pd.DataFrame({"article_id": [aid], "gkg_record_id": [None]}).to_parquet(tmp / "articles.parquet", index=False)
    pd.DataFrame({"article_id": [aid], "split": [split], "in_pilot": [False]}).to_parquet(tmp / "splits.parquet",
                                                                                          index=False)
    runs.publish(d, tmp, {"run_id": run_id, "outputs": {
        n: {"rows": 1, "sha256": runs.sha256(tmp / n)} for n in ("articles.parquet", "splits.parquet")}})
    return d


@pytest.fixture
def made(tmp_path):
    rows = [row(1, "A_core"), row(2, "A_core", text="   Country2 raises steel import tariffs on Partner2\n\n   " +
                                  BODY.format(c="Country2", d="Partner2") + "\n   "),
            row(3, "B_adjacent", l3_label="borderline", l3_category="policy"),
            row(4, "C_rescue_audit", l3_category="disruption"),
            row(5, "A_core", text="Country5 raises steel import tariffs on Partner5. Too short."),
            row(6, "B_adjacent", text=BODY.format(c="Country6", d="Partner6") + "\n" + "word " * 10000),
            row(7, "A_core", url="https://site1.com/news/1")]                       # the same URL as article 1
    pm = publish_input(tmp_path, rows)
    gold = gold_run(tmp_path, "https://site3.com/news/3", "heldout_eval")
    m = l3input.make(DAY, policy_dir=tmp_path / "policy_input", root=tmp_path / "l3", gold_dir=gold)
    return {"m": m, "pm": pm, "rows": rows, "dirs": l3input.dirs(DAY, tmp_path / "l3"), "tmp": tmp_path, "gold": gold}


def tables(made):
    dd, _ = runs.current(made["dirs"]["dataset"])
    td, _ = runs.current(made["dirs"]["text"])
    return (pd.read_parquet(dd / "articles.parquet"), pd.read_parquet(dd / "l3_context.parquet"),
            pd.read_parquet(td / "text_articles.parquet"), pd.read_parquet(td / "chunks.parquet"))


def test_maps_articles_with_ids_tiers_context_and_lineage(made):
    A, X, T, C = tables(made)
    assert len(A) == 6 and made["m"]["counts"]["excluded_at_mapping"][0]["reason"] == "duplicate_url"
    a1 = build.article_id("https://site1.com/news/1")
    assert a1 in set(A["article_id"]) and A.set_index("article_id").at[a1, "gkg_record_id"] == "20261012000000-1"
    assert dict(zip(A["article_id"], A["sample_stratum"])) == dict(zip(X["article_id"], X["tier"])) \
        == dict(zip(T["article_id"], T["split"]))
    assert A.set_index("sample_stratum").loc["C_rescue_audit", "sample_weight"] == 30.0
    assert {"l3_label", "l3_category", "l3_summary", "l3_measure_name", "l3_more_measures", "l2_score"} <= set(X)
    src = {r["GKGRECORDID"]: r for r in made["rows"]}
    assert all(src[g]["text_sha256_full"] == s for g, s in zip(X["gkg_record_id"], X["text_sha256_full"]))
    dm, tm = made["m"]["dataset"], made["m"]["text"]
    assert dm["policy_input_run"]["run_id"] == made["pm"]["run_id"] and dm["upstream"]["layer3"]["run_id"] == "L3RUN"
    assert tm["dataset_run"]["run_id"] == dm["run_id"]
    data = extractrun.load(made["dirs"]["dataset"], made["dirs"]["text"])           # extractrun reads them as is
    assert len(data["A"]) == 6 and set(data["C"]["article_id"]) <= set(data["A"]["article_id"])


def test_layout_keeps_words_and_chunks_span_the_text(made):
    _, X, T, C = tables(made)
    a2 = X.set_index("gkg_record_id").at["20261012000000-2", "article_id"]
    t = T.set_index("article_id").loc[a2]
    assert t["extraction_status"] == "ok" and not t["text"].startswith(" ") and "\n\n" not in t["raw_text"]
    assert t["raw_text"].split() == made["rows"][1]["text"].split()
    data = extractrun.load(made["dirs"]["dataset"], made["dirs"]["text"])
    el = extractrun.eligibility(data["A"])
    arts = extractrun.articles(data, sorted(el[el == "eligible"].index))
    assert arts and all(extraction.check_input(a) == [] for a in arts)
    assert l3input.layout("  a  b\n\n c ") == "a  b\nc"


def test_exclusions_are_explicit(made):
    _, X, T, _ = tables(made)
    s = T.merge(X[["article_id", "gkg_record_id"]], on="article_id").set_index("gkg_record_id")
    assert s.at["20261012000000-5", "extraction_status"] == "too_short"
    assert s.at["20261012000000-6", "partial_text"] and "store_cap_truncated" in s.at["20261012000000-6",
                                                                                         "quality_notes"]
    el = made["m"]["counts"]["eligibility"]
    assert el["A_core|no_full_text"] == 1 and el["B_adjacent|excluded_partial_text"] == 1
    assert sum(el.values()) == 6


def test_refuses_a_changed_input_and_keeps_runs(made):
    again = l3input.make(DAY, policy_dir=made["tmp"] / "policy_input", root=made["tmp"] / "l3",
                         gold_dir=made["gold"])
    assert again["kept"] == {"dataset": True, "text": True}
    bad = [r | {"text_sha256_full": "0" * 64} if r["GKGRECORDID"].endswith("-1") else r for r in made["rows"]]
    publish_input(made["tmp"], bad)
    with pytest.raises(SystemExit, match="text_sha256_full"):
        l3input.make(DAY, policy_dir=made["tmp"] / "policy_input", root=made["tmp"] / "l3", gold_dir=made["gold"])


def test_dry_run_by_tier_pilot_without_heldout_gold_and_no_l3_fields_in_prompts(made, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "OUT_DIR", made["gold"])
    d = l3input.dry_run(DAY, root=made["tmp"] / "l3")
    assert d["ok"] and d["cached"] == 0 and not d["weak_label_leaks"]
    assert d["all_eligible"]["articles"] == 4 == sum(t["articles"] for t in d["by_tier"].values())
    assert d["all_eligible"]["usd"]["expected"] > 0
    _, X, _, _ = tables(made)
    heldout = X.set_index("gkg_record_id").at["20261012000000-3", "article_id"]
    assert X.set_index("article_id").at[heldout, "gold_split"] == "heldout_eval"
    assert heldout not in d["pilot"]["ids"] and len(d["pilot"]["ids"]) == 3
    data = extractrun.load(made["dirs"]["dataset"], made["dirs"]["text"])
    for a in extractrun.articles(data, d["pilot"]["ids"]):
        p = extraction.SYSTEM + extraction.render(a)
        assert "Layer three summary" not in p and "Steel safeguard" not in p


def test_extraction_runs_on_the_l3_input_with_a_fake_model(made, tmp_path):
    _, X, _, _ = tables(made)
    data = extractrun.load(made["dirs"]["dataset"], made["dirs"]["text"])
    el = extractrun.eligibility(data["A"])
    ids = sorted(el[el == "eligible"].index)
    A = data["A"].set_index("article_id")
    ans = json.dumps({"events": [{"description": "A government raised steel and aluminium import tariffs on a "
                                                 "trading partner, effective next month.", "salience_score": 3,
                                  "is_primary": True, "evidence_confidence": "high", "modality": "announced",
                                  "event_date": None, "event_date_text": None, "effective_date": None,
                                  "effective_date_text": None, "supporting_chunks": ["C0"]}],
                      "no_event_reason": None})
    client = FakeClient({A.at[a, "title"]: [ans] for a in ids})
    m = extractrun.run("ids", ids, allow_live=True, dataset_dir=made["dirs"]["dataset"],
                       text_dir=made["dirs"]["text"], out_dir=made["dirs"]["llm"], cache_dir=tmp_path / "cache",
                       client_factory=lambda: client, sleep=lambda s: None)
    assert m["stats"]["status"] == {"ok": len(ids)} and m["dataset_run"]["run_id"] == made["m"]["dataset"]["run_id"]
    d, _ = runs.current(made["dirs"]["llm"])
    M = pd.read_parquet(d / "event_mentions.parquet").merge(X[["article_id", "tier"]], on="article_id")
    assert set(M["tier"]) == {"A_core", "B_adjacent", "C_rescue_audit"}
