"""Integration tests against a running API, over HTTP: the container CI's `system` job starts with Docker Compose (the
image that is deployed), called directly and through the web app's /api proxy, as the browser calls it.

Skipped unless API_URL is set, so the unit run (`pytest` in this folder) passes without a server:

    docker compose --profile app up --build --detach --wait api-service frontend-app
    API_URL=http://localhost:8000 WEB_URL=http://localhost:3000 uv run pytest tests/test_running_api.py

They also run against the deployed app: API_URL=http://<cluster IP>/api WEB_URL=http://<cluster IP>.
No credentials are assumed: whether Gemini or the rules read a description, the answer must have the same shape.
"""

import json
import os
import urllib.error
import urllib.request

import pytest

API = os.environ.get("API_URL", "").rstrip("/")
WEB = os.environ.get("WEB_URL", "").rstrip("/")

pytestmark = pytest.mark.skipif(not API, reason="API_URL not set: no running API to call")


def call(method: str, url: str, body: dict | None = None) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, raw = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode()
    try:
        return status, json.loads(raw) if raw else ""
    except json.JSONDecodeError:
        return status, raw


def get(path: str) -> tuple[int, dict | str]:
    return call("GET", API + path)


def post(path: str, body: dict) -> tuple[int, dict | str]:
    return call("POST", API + path, body)


def test_health():
    status, body = get("/health")
    assert status == 200
    assert body["status"] == "ok"
    assert body["seed"]["events"] > 0


def test_meta_describes_the_served_data():
    status, body = get("/v2/meta")
    assert status == 200
    assert body["cases"] > 0
    assert body["data_starts"] <= body["data_ends"]


def test_measures_page_and_detail():
    status, page = get("/v2/measures?limit=3")
    assert status == 200
    assert 0 < len(page["items"]) <= 3
    assert page["total"] >= len(page["items"])
    first = page["items"][0]["id"]

    status, measure = get(f"/v2/measures/{first}")
    assert status == 200
    assert measure["id"] == first


def test_measures_filter_by_country():
    status, page = get("/v2/measures?country=CN&limit=200")
    assert status == 200
    status, everything = get("/v2/measures?limit=200")
    assert 0 < page["total"] < everything["total"]            # the filter leaves some measures out, and not all
    assert page["items"] and all("CN" in {c["code"] for c in m["countries"]} for m in page["items"])


def test_unknown_measure_is_404():
    status, _ = get("/v2/measures/no-such-measure")
    assert status == 404


@pytest.mark.parametrize("path", ["/v2/measures?limit=0", "/v2/measures?country=China", "/v2/live?batches=0"])
def test_invalid_query_is_422(path):
    status, _ = get(path)
    assert status == 422


def test_profile_parse_reads_origins_and_products():
    status, body = post("/v2/profile/parse", {"text": "We import flat-rolled steel from China and Vietnam"})
    assert status == 200
    assert body["method"] in {"gemini", "rules"}
    assert {"CN", "VN"} <= {o["code"] for o in body["origins"]}
    assert any(h.startswith("72") for p in body["products"] for h in p["hs"])


def test_profile_parse_rejects_empty_text():
    status, _ = post("/v2/profile/parse", {"text": ""})
    assert status == 422


def test_profile_read():
    status, read = post("/v2/profile/read", {"text": "We import auto parts from Mexico and Canada"})
    assert status == 200
    assert read["method"] in {"gemini", "rules"}


def test_live_feed_says_where_it_comes_from():
    status, body = get("/v2/live")
    assert status == 200
    assert body["source"] in {"live", "seed"}


def test_official_record_says_whether_it_is_built():
    status, body = get("/v2/official")
    assert status == 200
    assert body["source"] in {"official", "none"}


@pytest.mark.skipif(not WEB, reason="WEB_URL not set")
def test_web_app_proxies_the_api():
    status, html = call("GET", WEB + "/")
    assert status == 200 and "<html" in html.lower()
    direct = get("/v2/meta")
    proxied = call("GET", WEB + "/api/v2/meta")
    assert proxied == direct


@pytest.mark.skipif(not WEB, reason="WEB_URL not set")
def test_web_app_serves_client_routes():
    status, html = call("GET", WEB + "/measures/anything")
    assert status == 200 and "<html" in html.lower()
