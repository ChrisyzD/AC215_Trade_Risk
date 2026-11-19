"""The matching profile read from a user's words (v2.profile.read), with Gemini's answer stubbed: what we check and
derive ourselves, whatever the model says. Accuracy against real Gemini is scripts/parse_eval.py."""

from datetime import date

import pytest

from trade_risk_api import config
from trade_risk_api.v2 import profile
from trade_risk_api.v2.profile import LLMRead
from trade_risk_api.v2.routes import store

T = date(2026, 11, 15)
P = LLMRead.Place


@pytest.fixture
def gemini(monkeypatch):
    out: dict[str, LLMRead] = {}
    monkeypatch.setattr(profile, "_gemini_read", lambda text, as_of: out[text])
    return out


def test_a_maker_buys_inputs_and_sells_at_home(gemini):
    text = "We make furniture in the US using plywood from China."
    gemini[text] = LLMRead(
        home=P(phrase="US", code="US"),
        buys=[LLMRead.Bought(phrase="plywood", label="plywood", hs4=["4412.31", "99x"], origins=[P(phrase="China", code="cn")], use="input")],
        sells=[LLMRead.Sold(phrase="furniture", label="furniture", hs4=["9403"], markets=[P(phrase="US", code="US")])])
    r = profile.read(text, "", T, store())
    assert r["role"] == "importer"   # sells only at home
    assert r["buys"] == [{"label": "plywood", "hs": ["4412"], "from": ["CN"], "use": "input", "from_text": "plywood"}]
    assert r["sells"][0]["to"] == ["US"] and r["country_spans"] == {"US": "US", "CN": "China"}


def test_selling_abroad_too_makes_both_and_home_is_never_a_supplier(gemini):
    text = "Based in Texas, we import auto parts from Mexico and export them to Canada."
    gemini[text] = LLMRead(
        home=P(phrase="Texas", code="US"),
        buys=[LLMRead.Bought(phrase="auto parts", label="auto parts", hs4=["8708"],
                             origins=[P(phrase="Mexico", code="MX"), P(phrase="Texas", code="US")], use="resale")],
        sells=[LLMRead.Sold(phrase="auto parts", label="auto parts", hs4=["8708"], markets=[P(phrase="Canada", code="CA")])])
    r = profile.read(text, "", T, store())
    assert r["role"] == "both" and r["buys"][0]["from"] == ["MX"] and r["sells"][0]["to"] == ["CA"]


def test_a_distributor_selling_at_home_keeps_only_the_import(gemini):
    text = "We distribute Indian generic medicines in Nigeria."
    gemini[text] = LLMRead(
        home=P(phrase="Nigeria", code="NG"),
        buys=[LLMRead.Bought(phrase="generic medicines", label="generic medicines", hs4=["3004"], origins=[P(phrase="Indian", code="IN")], use="resale")],
        sells=[LLMRead.Sold(phrase="generic medicines", label="generic medicines", hs4=["3004"], markets=[P(phrase="Nigeria", code="NG")])])
    r = profile.read(text, "", T, store())
    assert r["sells"] == [] and r["role"] == "importer"


def test_no_home_is_assumed_and_said(gemini):
    gemini["We trade goods."] = LLMRead()
    r = profile.read("We trade goods.", "", T, store())
    assert r["home"] == "US" and any("assumed the US" in n for n in r["notes"])
    assert any("did not recognise a product" in n for n in r["notes"])


def test_without_gemini_the_rules_still_answer(monkeypatch):
    monkeypatch.setattr(config, "gemini_backend", lambda: None)
    r = profile.read("We are a US company exporting soybeans to China.", "", T, store())
    assert r["method"] == "rules" and r["role"] == "exporter" and r["home"] == "US"
    assert r["sells"] and r["sells"][0]["to"] == ["CN"] and r["sells"][0]["hs"] == ["1201"]
