from types import SimpleNamespace

from trade_risk_api import config, hs, nl
from trade_risk_api.models import EventFilter, LLMProfile


def test_hs_keywords_prefer_specific_codes():
    assert hs.codes_for_text("certain aluminium window and door imports") == ["7610"]
    assert hs.codes_for_text("iron and steel, aluminium") == ["72", "76"]
    assert hs.sector_of("7013") == "toys_consumer_goods"
    assert hs.sector_of("7208") == "metals"
    assert hs.overlap(["7208"], ["72"]) and hs.overlap(["72"], ["7208"]) and not hs.overlap(["7208"], ["76"])


def test_explicit_hs_codes_ignore_years():
    assert hs.explicit_codes("Founded 2019. HS 9401 and 9403") == ["9401", "9403"]
    assert hs.explicit_codes("We grew 2024 to 2026") == []


def test_rules_profile_importer():
    d = nl.parse_profile("We import aluminium windows and doors from China into Australia.")
    assert (d.parse_method, d.role, d.home_market) == ("rules", "importer", "AU")
    assert d.counterpart_countries == ["CN"]
    assert [c.code for c in d.hs_codes] == ["7610"]
    assert d.sectors == ["metals"]


def test_rules_profile_exporter_and_eu_member():
    d = nl.parse_profile("German exporter of machinery to the US and Japan")
    assert (d.role, d.home_market, d.counterpart_countries) == ("exporter", "EU", ["US", "JP"])
    assert [c.code for c in d.hs_codes] == ["84"]
    assert any("broad" in n for n in d.notes)


def test_rules_profile_defaults_are_noted():
    d = nl.parse_profile("Our ABS plastic comes from China and Vietnam")
    assert d.home_market == "US" and d.counterpart_countries == ["CN", "VN"]
    assert any("assumed the US" in n for n in d.notes)


def test_us_pronoun_is_not_a_country():
    d = nl.parse_profile("Suppliers in China send us toys")
    assert d.counterpart_countries == ["CN"]


class FakeModels:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, 0

    def generate_content(self, **kwargs):
        self.calls += 1
        if self.exc:
            raise self.exc
        return SimpleNamespace(parsed=self.result, text="")


def _fake_client(monkeypatch, models):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(nl, "_client", lambda: SimpleNamespace(models=models))


def test_gemini_profile_is_validated(monkeypatch):
    models = FakeModels(LLMProfile(role="importer", home_market="GB", counterpart_countries=["cn", "DE", "GB"],
                                   hs_codes=["2823", "28.23", "99999", "abc"], sectors=["chemicals_plastics"]))
    _fake_client(monkeypatch, models)
    d = nl.parse_profile("UK paint maker buying titanium dioxide from China")
    assert d.parse_method == "gemini" and models.calls == 1
    assert d.counterpart_countries == ["CN", "EU"]  # home market dropped, DE collapsed to EU
    assert [c.code for c in d.hs_codes] == ["2823"]
    assert d.hs_codes[0].label == "Titanium oxides"
    assert any("99999" in n for n in d.notes)


def test_gemini_failure_falls_back_to_rules(monkeypatch):
    _fake_client(monkeypatch, FakeModels(exc=RuntimeError("quota")))
    d = nl.parse_profile("We import aluminium windows from China into Australia.")
    assert d.parse_method == "rules_fallback" and d.home_market == "AU"
    assert "unavailable" in d.notes[0]


def test_rules_query():
    f = nl.parse_query_rules("steel tariffs in the EU")
    assert f == EventFilter(market="EU", sector="metals", q="tariffs")
    f = nl.parse_query_rules("anti-dumping on Chinese aluminium windows")
    assert (f.market, f.instrument_group, f.hs, f.q) == ("CN", "trade_defence", "7610", None)


def test_gemini_query_and_fallback(monkeypatch):
    _fake_client(monkeypatch, FakeModels(EventFilter(implementer="EU", hs="steel")))
    f, method = nl.parse_query("steel in the EU")
    assert method == "gemini" and f.implementer == "EU" and f.hs is None  # invalid hs dropped
    _fake_client(monkeypatch, FakeModels(exc=TimeoutError()))
    assert nl.parse_query("steel in the EU")[1] == "rules_fallback"
