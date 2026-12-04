"""Production contract tests use daily Extractor-shaped fixtures, with no reference or partition files."""

import json
from pathlib import Path

import pandas as pd
import pytest

from trade_risk_event_clustering import io, production


def pin(run):
    return {"dir": str(run.parents[1]), "run_id": run.name, "manifest_sha256": io.sha256(run / "manifest.json")}


def daily(data, day="20261012", status="ok", scope="policy", article="a" * 16, description="An export ban was announced"):
    home = data / "events/l3_event" / day
    dr = io.publish(home / "dataset", {"articles.parquet": pd.DataFrame([{
        "article_id": article, "gkg_record_id": f"story-{article}", "title": "Export ban", "source_name": "s"}])}, {})
    text = "The minister announced an export ban."
    cid = f"{article}:000"
    tr = io.publish(home / "fulltext", {
        "text_articles.parquet": pd.DataFrame([{"article_id": article, "text": text, "page_date": None}]),
        "chunks.parquet": pd.DataFrame([{"chunk_id": cid, "article_id": article, "chunk_index": 0,
                                         "char_start": 0, "char_end": len(text)}])}, {"dataset_run": pin(dr)})
    mid = f"{article}:{'m' if scope == 'policy' else 'd'}00"
    prompt = "extract-v2" if scope == "policy" else "extract-disruption-v1"
    xcols = ["event_mention_id", "article_id", "content_sha256", "description", "mention_index",
             "supporting_chunk_ids", "model", "prompt_version"]
    X = pd.DataFrame([[mid, article, "c" * 64, description, 0, [cid], "fixture-model", prompt]]
                     if status == "ok" else [], columns=xcols)
    er = io.publish(home / ("llm_extraction" if scope == "policy" else "llm_extraction_disruption"), {
        "event_mentions.parquet": X,
        "article_results.parquet": pd.DataFrame([{"article_id": article, "status": status, "n_mentions": len(X)}])},
        {"dataset_run": pin(dr), "text_run": pin(tr), "settings": {"scope": scope},
         "selection": {"mode": "tiers", "article_ids": [article]}})
    row = {"mention_id": mid, "article_id": article, "mention_index": 0, "event_type": scope,
           "description": description, "crawl_time": f"{day[:4]}-{day[4:6]}-{day[6:]}T00:01:00Z", "title": "Export ban",
           "source_name": "s", "supporting_chunk_ids": [cid], "content_sha256": "c" * 64, "extraction_run": er.name,
           "model": "fixture-model", "prompt_version": "extract-v2" if scope == "policy" else "extract-disruption-v1"}
    U = pd.DataFrame([row] if status == "ok" else [], columns=list(row))
    ur = io.publish(home / "event_mentions", {"event_mentions.parquet": U},
                    {"sources": [pin(er) | {"event_type": scope}]})
    return {"home": home, "unified": ur, "extraction": er, "dataset": dr, "text": tr, "row": row}


def revise(fixture, **changes):
    U = pd.read_parquet(fixture["unified"] / "event_mentions.parquet")
    for key, value in changes.items():
        U.at[0, key] = value
    m = json.loads((fixture["unified"] / "manifest.json").read_text())
    return io.publish(fixture["home"] / "event_mentions", {"event_mentions.parquet": U}, {"sources": m["sources"]})


def test_full_daily_input_joins_pinned_sources_without_research_files(tmp_path):
    f = daily(tmp_path)
    # A changed upstream CURRENT must not change evidence of the extraction's pinned run.
    io.publish(f["home"] / "fulltext", {"text_articles.parquet": pd.DataFrame([{"text": "wrong"}])}, {})
    M, info = production.load_day(tmp_path, "20261012")
    assert len(M) == 1 and M[0]["evidence"] == ["The minister announced an export ban."]
    assert M[0]["gkg_record_id"] == f"story-{'a' * 16}" and "partition" not in M[0]
    assert info["status"] == "ok" and info["eligible_articles"] == 1
    assert info["sources"][0]["fulltext"]["run_id"] == f["text"].name


@pytest.mark.parametrize("status,expected", [("no_events", "empty"), ("api_error", "partial"),
                                              ("invalid_output", "partial"), ("budget_stopped", "partial")])
def test_empty_and_partial_are_distinct(tmp_path, status, expected):
    daily(tmp_path, status=status)
    M, info = production.load_day(tmp_path, "20261012")
    assert M == [] and info["status"] == expected and info["article_status"] == {status: 1}


def test_missing_day_and_invalid_date_fail(tmp_path):
    with pytest.raises(production.InputError, match="missing"):
        production.load_day(tmp_path, "20261012")
    for day in ["20260230", "2026101", "../20261012"]:
        with pytest.raises(production.InputError, match="date|YYYYMMDD"):
            production.load_day(tmp_path, day)


@pytest.mark.parametrize("key,value,error", [("mention_id", "wrong", "extraction source"),
    ("content_sha256", "bad", "content hash"), ("extraction_run", "missing", "source"),
    ("crawl_time", "2026-10-13T00:00:00Z", "UTC day"), ("description", "", "required fields"),
    ("supporting_chunk_ids", ["another:000"], "extraction source"),
    ("description", "Altered but nonempty", "extraction source")])
def test_contract_errors_fail_even_with_consistent_file_hashes(tmp_path, key, value, error):
    f = daily(tmp_path)
    revise(f, **{key: value})
    with pytest.raises(production.InputError, match=error):
        production.load_day(tmp_path, "20261012")


def test_tampering_upstream_manifest_or_output_fails(tmp_path):
    f = daily(tmp_path)
    p = f["text"] / "chunks.parquet"
    p.write_bytes(p.read_bytes() + b"tampered")
    with pytest.raises(production.InputError, match="output hash"):
        production.load_day(tmp_path, "20261012")


def test_manifest_tamper_fails(tmp_path):
    f = daily(tmp_path)
    p = f["unified"] / "manifest.json"
    p.write_text(p.read_text() + " ")
    with pytest.raises(production.InputError, match="manifest hash"):
        production.load_day(tmp_path, "20261012")


def test_duplicate_ids_and_research_restriction_fail(tmp_path):
    f = daily(tmp_path)
    U = pd.read_parquet(f["unified"] / "event_mentions.parquet")
    m = json.loads((f["unified"] / "manifest.json").read_text())
    io.publish(f["home"] / "event_mentions", {"event_mentions.parquet": pd.concat([U, U])}, {"sources": m["sources"]})
    with pytest.raises(production.InputError, match="duplicate"):
        production.load_day(tmp_path, "20261012")
    io.publish(f["home"] / "event_mentions", {"event_mentions.parquet": U}, {"sources": m["sources"], "policy_frozen": True})
    with pytest.raises(production.InputError, match="research-restricted"):
        production.load_day(tmp_path, "20261012")


def test_disruption_scope_does_not_require_labels(tmp_path):
    daily(tmp_path, scope="disruption")
    M, _ = production.load_day(tmp_path, "20261012", "disruption")
    assert M[0]["mention_id"].endswith(":d00") and M[0]["event_type"] == "disruption"
    with pytest.raises(production.InputError, match="no extraction source"):
        production.load_day(tmp_path, "20261012", "policy")


def test_container_path_rebase(tmp_path):
    assert production.directory("/absent/host/data/dev/events/l3_event/20261012/dataset", tmp_path) == (
        tmp_path / "events/l3_event/20261012/dataset")


def test_inclusive_rolling_and_range_dates():
    assert production.window(as_of="20261012")["days"] == [f"202610{d:02d}" for d in range(6, 13)]
    assert production.window(as_of="20261012", window_days=1)["days"] == ["20261012"]
    assert production.window(start="20260228", end="20260301")["days"] == ["20260228", "20260301"]


@pytest.mark.parametrize("kw", [{}, {"day": "20261012", "as_of": "20261012"}, {"start": "20261012"},
    {"start": "20261013", "end": "20261012"}, {"as_of": "20261012", "window_days": 0},
    {"day": "20261012", "window_days": 7}])
def test_invalid_window_arguments(kw):
    with pytest.raises(production.InputError):
        production.window(**kw)


def test_missing_window_policy_and_corruption_never_suppressed(tmp_path):
    f = daily(tmp_path)
    days = ["20261011", "20261012"]
    with pytest.raises(production.InputError, match="missing"):
        production.load_window(tmp_path, days)
    M, inputs, _ = production.load_window(tmp_path, days, allow_missing=True)
    assert len(M) == 1 and [i["status"] for i in inputs] == ["missing", "ok"]
    p = f["unified"] / "manifest.json"
    p.write_text(p.read_text() + " ")
    with pytest.raises(production.InputError, match="manifest hash"):
        production.load_window(tmp_path, days, allow_missing=True, accept_partial=True)


def test_all_missing_is_not_a_valid_empty_result(tmp_path):
    with pytest.raises(production.InputError, match="no daily runs"):
        production.load_window(tmp_path, ["20261012"], allow_missing=True)


def test_cross_day_duplicate_is_kept_once_and_conflicting_content_fails(tmp_path):
    daily(tmp_path, day="20261012")
    second = daily(tmp_path, day="20261013")
    M, inputs, meta = production.load_window(tmp_path, ["20261012", "20261013"])
    assert len(M) == 1 and M[0]["day"] == "20261012" and meta["duplicate_mentions"] == 1
    assert sum(i["mentions"] for i in inputs) == 2
    daily(tmp_path, day="20261013", description="A different development")
    with pytest.raises(production.InputError, match="conflicting duplicate"):
        production.load_window(tmp_path, ["20261012", "20261013"])
