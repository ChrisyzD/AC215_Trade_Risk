from types import SimpleNamespace

import pytest

from trade_risk_forecaster import gemini


def _resp(version="v1", text='{"answer": "A"}', thoughts=2):
    usage = SimpleNamespace(prompt_token_count=10, candidates_token_count=4, thoughts_token_count=thoughts)
    return SimpleNamespace(model_version=version, text=text, usage_metadata=usage)


class FakeModels:
    def __init__(self, script):
        self.script, self.configs = list(script), []

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ["GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT", "GEMINI_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS"]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(gemini, "_VERSIONS", {})
    monkeypatch.setattr(gemini, "_THINKING", {})


def test_backend_order(monkeypatch):
    assert gemini.backends() == []
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert gemini.backends() == ["api_key"]
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    assert gemini.backends() == ["vertex", "api_key"]


def test_not_configured_raises():
    with pytest.raises(RuntimeError):
        gemini.generate("m", "hi")


def test_records_version_tokens_and_alerts(monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    models = FakeModels([_resp("v1"), _resp("v2")])
    monkeypatch.setattr(gemini, "client", lambda backend: SimpleNamespace(models=models))
    a = gemini.generate("m", "hi")
    assert (a.model_version, a.backend, a.prompt_tokens, a.output_tokens, a.thought_tokens) == ("v1", "api_key", 10, 4, 2)
    assert a.thinking_level == "MINIMAL" and models.configs[0].temperature == 0.0
    with caplog.at_level("WARNING"):
        gemini.generate("m", "hi")
    assert any("ALERT gemini model version changed" in r.message for r in caplog.records)


def test_vertex_failure_falls_back_to_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "1")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    clients = {"vertex": FakeModels([PermissionError("no ADC")]), "api_key": FakeModels([_resp()])}
    monkeypatch.setattr(gemini, "client", lambda backend: SimpleNamespace(models=clients[backend]))
    assert gemini.generate("m", "hi").backend == "api_key"


def test_unsupported_thinking_level_steps_up_and_is_remembered(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    models = FakeModels([RuntimeError("400 Thinking level is unsupported: THINKING_LEVEL_MINIMAL"), _resp(), _resp()])
    monkeypatch.setattr(gemini, "client", lambda backend: SimpleNamespace(models=models))
    assert gemini.generate("big", "hi").thinking_level == "LOW"
    assert gemini.generate("big", "hi").thinking_level == "LOW"  # no second failed attempt
    assert len(models.configs) == 3


def test_vertex_client_ignores_missing_key_file(monkeypatch, tmp_path):
    from google import genai

    seen = {}
    monkeypatch.setattr(genai, "Client", lambda **kw: seen.update(kw) or "client")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/path/to/service-account-key.json")
    gemini.client("vertex")
    assert seen == {"vertexai": True, "project": "p", "location": "global"}
    import os
    assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    gemini.client("api_key")
    assert seen["vertexai"] is False and seen["api_key"] == "k"
