# ruff: noqa: F811  the imported fixture `clean` is a test parameter by design
"""policy_input (policy-input-v1), offline: tiers and reason codes from a layer-3 run (fake Jev, web and Gemini from
test_layer3), the full text from the fetch log matching what layer 3 judged, lineage, and a kept run on the same
inputs. No network."""

import hashlib

import pandas as pd
import pytest
from test_layer3 import ANSWERS, GRAIN, MON, OIL, PORT, TRADE, FakeGemini, FakeWeb, _upstream
from test_layer3 import clean  # noqa: F401  the fixture, used by name

from trade_risk_processor import config, policy_input, runs, steps_layer3

TALKS = "Tariff talks resume between the two governments"          # borderline policy (a summit, no measure)
GARBLED = "Steel tariff decision page fails to load"                # relevant policy, but the text is not the article
EXTRA = {
    TALKS: {"note": "talks only", "text_ok": True, "label": "borderline", "category": "policy",
            "borderline_type": "summit_visit_investment_no_measure", "sectors": [], "summary": "Talks resumed.",
            "policy": None, "disruption": None},
    GARBLED: ANSWERS[TRADE] | {"text_ok": False},
}
ROWS = ((TRADE, "a.com"), (PORT, "c.com"), (GRAIN, "d.com"), (OIL, "e.com"), (TALKS, "f.com"), (GARBLED, "g.com"))


class Gemini(FakeGemini):
    async def __call__(self, st):
        if st["title"] in EXTRA:
            return {"outcome": "ok", "answer": EXTRA[st["title"]], "finish_reason": "STOP", "model_version": "fake-1",
                    "usage": {"prompt": 3000, "cached": 0, "output": 120, "thoughts": 0}}
        return await super().__call__(st)


@pytest.fixture
def built(clean):
    web = FakeWeb()
    _upstream(clean, ROWS, web)
    steps_layer3.run(MON, MON, False, Gemini(), web.transport)
    m = policy_input.main(MON)
    d, _ = runs.current(config.DATA_DIR / "events/policy_input" / MON)
    return {"m": m, "I": pd.read_parquet(d / "input.parquet"), "E": pd.read_parquet(d / "excluded.parquet")}


def test_tiers_and_reason_codes(built):
    tier = dict(zip(built["I"]["title"], built["I"]["tier"]))
    assert tier == {TRADE: "A_core", TALKS: "B_adjacent", PORT: "C_rescue_audit"}       # the pool of one is sampled
    J = steps_layer3.current(MON)[0] / "judgments.parquet"
    E = built["E"].set_index("title")["reason"].to_dict()
    assert E[OIL] == "label_none" and E[GRAIN] == "gkg_card_only"                      # d.com answers 404
    assert E[GARBLED] == "text_not_ok"                       # a numpy False: once misread as `is not True`
    assert len(built["I"]) + len(built["E"]) == len(pd.read_parquet(J))
    c = built["m"]["counts"]
    assert c["by_tier"] == {"A_core": 1, "B_adjacent": 1, "C_rescue_audit": 1} and c["rescue_pool"] == 1


def test_text_is_the_judged_fetch_and_lineage_is_recorded(built):
    for r in built["I"].itertuples():
        assert r.text and hashlib.sha256(r.text.encode()).hexdigest() == r.text_sha256_full
        assert hashlib.sha256(r.text[:config.TEXT_CAP].encode()).hexdigest() == r.sent_sha256
        assert r.text_matches_judged
    m = built["m"]
    d3, m3 = steps_layer3.current(MON)
    assert m["layer3"]["run_id"] == m3["run_id"] and m["layer3"]["manifest_sha256"] == runs.sha256(d3 / runs.MANIFEST)
    assert m["builder"]["module"] == "trade_risk_processor.policy_input" and m["version"] == "policy-input-v1"


def test_same_inputs_keep_the_run(built):
    again = policy_input.main(MON)
    assert again["kept"] and again["run_id"] == built["m"]["run_id"]
    assert len(runs.history(config.DATA_DIR / "events/policy_input" / MON)) == 1
