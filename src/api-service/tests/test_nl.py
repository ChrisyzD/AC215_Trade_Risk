import os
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
    monkeypatch.setattr(nl, "_client", lambda backend=None: SimpleNamespace(models=models))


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


# --- Gemini backend: Vertex AI first, API key as fallback ----------------------------------


def _capture_client(monkeypatch):
    from google import genai

    seen = {}

    def fake_client(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(models=None)

    monkeypatch.setattr(genai, "Client", fake_client)
    return seen


def _set_backend(monkeypatch, *, vertex=False, project=None, key=None, location="global"):
    monkeypatch.setattr(config, "GEMINI_USE_VERTEX", vertex)
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", project)
    monkeypatch.setattr(config, "GOOGLE_CLOUD_LOCATION", location)
    monkeypatch.setattr(config, "GEMINI_API_KEY", key)


def test_backend_prefers_vertex_over_key(monkeypatch):
    _set_backend(monkeypatch, vertex=True, project="proj", key="k")
    assert config.gemini_backend() == "vertex"
    seen = _capture_client(monkeypatch)
    nl._client()
    assert seen["vertexai"] is True and seen["project"] == "proj" and seen["location"] == "global"
    assert "api_key" not in seen


def test_backend_falls_back_to_key(monkeypatch):
    _set_backend(monkeypatch, vertex=False, key="k")
    assert config.gemini_backend() == "api_key"
    seen = _capture_client(monkeypatch)
    nl._client()
    assert seen["vertexai"] is False and seen["api_key"] == "k"


def test_vertex_without_project_uses_key_or_rules(monkeypatch):
    _set_backend(monkeypatch, vertex=True, project=None, key="k")
    assert config.gemini_backend() == "api_key"
    _set_backend(monkeypatch, vertex=True, project=None, key=None)
    assert config.gemini_backend() is None
    assert nl.parse_query("steel tariffs from the EU")[1] == "rules"


def test_missing_key_file_is_ignored_for_vertex(monkeypatch, tmp_path):
    _set_backend(monkeypatch, vertex=True, project="proj")
    _capture_client(monkeypatch)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/path/to/service-account-key.json")
    nl._client()
    assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ

    real = tmp_path / "adc.json"
    real.write_text("{}")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(real))
    nl._client()
    assert os.environ["GOOGLE_APPLICATION_CREDENTIALS"] == str(real)


def test_vertex_failure_retries_with_key(monkeypatch):
    _set_backend(monkeypatch, vertex=True, project="proj", key="k")
    assert config.gemini_backends() == ["vertex", "api_key"]
    used = []

    def fake_client(backend=None):
        used.append(backend)
        if backend == "vertex":
            return SimpleNamespace(models=FakeModels(exc=PermissionError("no ADC")))
        return SimpleNamespace(models=FakeModels(EventFilter(implementer="EU", hs="steel")))

    monkeypatch.setattr(nl, "_client", fake_client)
    f, method = nl.parse_query("EU steel")
    assert used == ["vertex", "api_key"] and method == "gemini" and f.implementer == "EU"


def test_all_backends_fail_falls_back_to_rules(monkeypatch):
    _set_backend(monkeypatch, vertex=True, project="proj", key="k")
    monkeypatch.setattr(nl, "_client",
                        lambda backend=None: SimpleNamespace(models=FakeModels(exc=TimeoutError())))
    assert nl.parse_query("steel tariffs from the EU")[1] == "rules_fallback"


def test_model_version_recorded_and_change_alerts(monkeypatch, caplog):
    monkeypatch.setattr(nl, "MODEL_VERSIONS", {})
    usage = SimpleNamespace(prompt_token_count=10, candidates_token_count=5, thoughts_token_count=3)
    first = SimpleNamespace(model_version="gemini-3.5-flash-lite-a", usage_metadata=usage)
    later = SimpleNamespace(model_version="gemini-3.5-flash-lite-b", usage_metadata=usage)
    with caplog.at_level("INFO", logger="trade_risk_api.nl"):
        nl._record_model_version("gemini-3.5-flash-lite", "vertex", first)
        nl._record_model_version("gemini-3.5-flash-lite", "vertex", first)
        assert not [r for r in caplog.records if r.message.startswith("ALERT")]
        nl._record_model_version("gemini-3.5-flash-lite", "vertex", later)
    alerts = [r for r in caplog.records if r.message.startswith("ALERT gemini model version changed")]
    assert len(alerts) == 1 and "flash-lite-a -> gemini-3.5-flash-lite-b" in alerts[0].message
    assert nl.MODEL_VERSIONS == {"gemini-3.5-flash-lite": "gemini-3.5-flash-lite-b"}
    assert "thoughts=3" in caplog.records[0].message


def test_default_model_is_flash_lite():
    if "GEMINI_MODEL" not in os.environ:
        assert config.GEMINI_MODEL == "gemini-3.5-flash-lite"


def test_without_google_credentials_vertex_is_not_tried(monkeypatch, tmp_path):
    """Vertex AI is on by default. On a machine with no credentials each call would wait for google-auth to give up
    (95 s for one news request, measured), so the settings alone must not select it."""
    from trade_risk_api.v2 import stories

    monkeypatch.undo()                                           # the real adc_available
    for k in ("API_ASSUME_ADC", "GOOGLE_APPLICATION_CREDENTIALS", "K_SERVICE", "CLOUD_RUN_JOB",
              "KUBERNETES_SERVICE_HOST"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path))         # an empty gcloud folder
    monkeypatch.setattr(config, "GEMINI_USE_VERTEX", True)
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setattr(config, "GEMINI_API_KEY", None)
    monkeypatch.setattr(config, "RELEVANCE_ENDPOINT", "projects/p/locations/us/endpoints/1")
    assert not config.adc_available()
    assert config.gemini_backends() == [] and stories.endpoint() is None
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    assert config.gemini_backends() == ["api_key"]              # the key still works without Google credentials

    (tmp_path / "application_default_credentials.json").write_text("{}")     # after `gcloud auth application-default login`
    assert config.adc_available() and config.gemini_backends() == ["vertex", "api_key"]
    assert stories.endpoint() == "projects/p/locations/us/endpoints/1"
    (tmp_path / "application_default_credentials.json").unlink()
    key = tmp_path / "key.json"
    key.write_text("{}")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(key))
    assert config.adc_available()
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS")
    assert not config.adc_available()
    monkeypatch.setenv("K_SERVICE", "trade-risk-api")            # Cloud Run: the metadata server answers
    assert config.adc_available()
    monkeypatch.delenv("K_SERVICE")
    monkeypatch.setenv("API_ASSUME_ADC", "1")
    assert config.adc_available()

