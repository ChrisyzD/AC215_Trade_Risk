"""The policy extractor is frozen: extract-v2's prompt and response schema hash to the values the frozen policy mentions
were made with (event_identity pins the same two), a policy request is what it was before the move (so its cache key
is too), and policy runs keep their settings. With the local data folder, the moved code rebuilds the exact cache keys
of the 20261012 policy extraction run from its own input runs."""

import json
import os
from pathlib import Path

import pandas as pd
import pytest

from trade_risk_event_extractor import config, disruption, extraction, extractrun, llm, runs

PROMPT_SHA = "c96251d8abc252050afca78e79b6cfdd82b19e2fabf50c55173e076f6aff6676"     # event_identity.config
SCHEMA_SHA = "0b524535b53e50d6f61e9e3861e9bbc6c740b0e31da904d8a315b782993311e3"     # EXTRACT_PROMPT/SCHEMA_SHA


def test_policy_prompt_and_schema_are_frozen():
    assert extraction.PROMPT_VERSION == "extract-v2"
    assert extraction.prompt_sha() == PROMPT_SHA and extraction.schema_sha() == SCHEMA_SHA
    assert extractrun.SCOPES["policy"]["module"] is extraction


def test_event_identity_pins_the_same_hashes():
    cfg = config.REPO_ROOT / "src/data-processor/src/trade_risk_processor/event_identity/config.py"
    if not cfg.exists():
        pytest.skip("no data-processor checkout")
    text = cfg.read_text()
    assert f'EXTRACT_PROMPT_SHA = "{PROMPT_SHA}"' in text and f'EXTRACT_SCHEMA_SHA = "{SCHEMA_SHA}"' in text


def test_disruption_scope_never_shares_a_policy_request_or_id():
    assert disruption.prompt_sha() != PROMPT_SHA and disruption.schema_sha() != SCHEMA_SHA
    assert extraction.ID_PREFIX == "m" and disruption.ID_PREFIX == "d"
    assert disruption.TEMPLATE is extraction.TEMPLATE            # the same article rendering


def test_policy_request_keys_are_unchanged_by_scopes():
    a = extraction.Article("a1", "t", "s", "2026-10-16T05:45:00Z", None, "word " * 50, (("a1:000", 0, 250),))
    req = extractrun.request(a)
    assert set(req) == {"provider", "settings", "prompt_version", "schema_sha256", "system", "prompt"}
    assert req == extractrun.request(a, scope="policy") and req["system"] is extraction.SYSTEM
    assert llm.request_key(req) != llm.request_key(extractrun.request(a, scope="disruption"))


LOCAL = Path(os.environ.get("EXTRACTOR_LOCAL_DATA") or config.REPO_ROOT / "data" / "dev")
L3P = LOCAL / "events/l3_policy/20261012"


@pytest.mark.skipif(not (L3P / "llm_extraction/CURRENT.json").exists(), reason="no local data")
def test_moved_code_rebuilds_the_cache_keys_of_a_real_policy_run():
    d, m = runs.current(L3P / "llm_extraction")
    assert m["settings"]["prompt_sha256"] == PROMPT_SHA and m["settings"]["schema_sha256"] == SCHEMA_SHA
    data = extractrun.load(L3P / "dataset", L3P / "fulltext")
    assert data["dataset"][1]["run_id"] == m["dataset_run"]["run_id"] and data["text"][1]["run_id"] == m["text_run"]["run_id"]
    R = pd.read_parquet(d / "article_results.parquet")
    arts = {a.article_id: a for a in extractrun.articles(data, list(R["article_id"]))}
    for r in R.itertuples():
        first = json.loads(r.request_keys) if isinstance(r.request_keys, str) else list(r.request_keys)
        assert llm.request_key(extractrun.request(arts[r.article_id])) == first[0], r.article_id
