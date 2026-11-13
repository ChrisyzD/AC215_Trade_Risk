import json
import logging
import shutil

import numpy as np
import pytest

from conftest import BUNDLE
from trade_risk_student_api import config
from trade_risk_student_api.model import BundleError, Student

ARTICLE = {"title": "US raises tariffs on steel imports from China", "source": "reuters.com",
           "url": "https://www.reuters.com/markets/us-raises-tariffs-on-steel-2026-11-12/",
           "locations": ["United States", "China"], "organizations": ["Commerce Department"]}


def test_health_and_model(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["model_run_id"] == "tiny-test" and h["kind"] == "minilm"
    m = client.get("/v1/model").json()
    assert m["threshold"] == 0.5 and m["text_version"] == 1 and m["startup_check"]["max_abs_diff"] < 1e-4
    assert m["validation"] is None                                    # the test bundle has no metrics_val.json


def test_score_one_article(client):
    r = client.post("/v1/score", json=ARTICLE)
    assert r.status_code == 200
    x = r.json()
    assert x["model_run_id"] == "tiny-test" and x["threshold"] == 0.5
    assert abs(x["p_policy"] + x["p_disruption"] + x["p_none"] - 1) < 1e-6
    assert x["score"] == pytest.approx(((1 - x["p_none"]) + x["trade_effect"]) / 2)
    assert x["kept"] == (x["score"] >= 0.5)
    assert x["category"] == max(("policy", "disruption", "none"), key=lambda c: x[f"p_{c}"])


def test_batch_is_the_same_as_one_by_one(client):
    arts = [ARTICLE, {"title": "Port strike halts shipping"}, {"title": "Weather is sunny", "locations": []}]
    b = client.post("/v1/score/batch", json={"articles": arts}).json()
    assert [r["score"] for r in b["results"]] == pytest.approx(
        [client.post("/v1/score", json=a).json()["score"] for a in arts], abs=1e-6)


def test_vertex_predict_is_the_batch_in_vertex_format(client):
    arts = [ARTICLE, {"title": "Port strike halts shipping"}]
    p = client.post("/v1/predict", json={"instances": arts, "parameters": {}}).json()
    b = client.post("/v1/score/batch", json={"articles": arts}).json()
    assert p["predictions"] == b["results"]
    assert client.post("/v1/predict", json={"instances": []}).status_code == 422


def test_bad_requests_are_422(client, monkeypatch):
    assert client.post("/v1/score", json={"source": "x.com"}).status_code == 422            # no title
    assert client.post("/v1/score", json={"title": ""}).status_code == 422
    assert client.post("/v1/score", json={"title": "t", "locations": "Paris"}).status_code == 422
    assert client.post("/v1/score/batch", json={"articles": []}).status_code == 422
    monkeypatch.setattr(config, "MAX_BATCH", 2)
    r = client.post("/v1/score/batch", json={"articles": [ARTICLE] * 3})
    assert r.status_code == 422 and "at most 2" in r.json()["detail"]


def test_every_score_call_logs_one_json_line(client, caplog):
    with caplog.at_level(logging.INFO, logger="student_api"):
        client.post("/v1/score/batch", json={"articles": [ARTICLE, ARTICLE]},
                    headers={"X-Cloud-Trace-Context": "abc123/1;o=1"})
    rec = [r for r in caplog.records if getattr(r, "fields", {}).get("event") == "score"][-1]
    f = rec.fields
    assert f["articles"] == 2 and f["model_run_id"] == "tiny-test" and f["latency_ms"] >= 0
    assert f["logging.googleapis.com/trace"].endswith("/traces/abc123")
    from trade_risk_student_api.logs import CloudJson
    line = json.loads(CloudJson().format(rec))
    assert line["severity"] == "INFO" and line["event"] == "score"


def test_a_bundle_that_does_not_reproduce_training_is_refused(tmp_path):
    bad = tmp_path / "bundle"
    shutil.copytree(BUNDLE, bad)
    chk = json.loads((bad / "check.json").read_text())
    chk["score"] = list(np.asarray(chk["score"]) + 0.01)
    (bad / "check.json").write_text(json.dumps(chk))
    with pytest.raises(BundleError, match="away from training"):
        Student(bad)
    (bad / "check.json").unlink()
    with pytest.raises(BundleError, match="check.json is missing"):
        Student(bad)


def test_unexpected_errors_are_500_with_a_reference(student, monkeypatch):
    from fastapi.testclient import TestClient
    from trade_risk_student_api.app import create_app
    c = TestClient(create_app(student), raise_server_exceptions=False)
    monkeypatch.setattr(student, "score_articles", lambda arts: 1 / 0)
    r = c.post("/v1/score", json=ARTICLE)
    assert r.status_code == 500 and len(r.json()["ref"]) == 12
