from trade_risk_api import vocab


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["llm"] == "rules" and body["database"] == "unused"
    assert body["seed"]["events"] == 8 and body["seed"]["default_as_of"] == "2026-10-19"


def test_vocab(client):
    v = client.get("/meta/vocab").json()
    assert v["stages"] == list(vocab.values(vocab.Stage))
    assert v["impact_channels"] == list(vocab.values(vocab.ImpactChannel))
    assert v["markets"] == ["US", "EU", "GB", "JP", "AU"]
    assert {a["code"] for a in v["action_codes"]} == set(vocab.values(vocab.ActionCode))


def test_profile_lifecycle(client):
    draft = client.post("/profiles/parse", json={"text": "We import flat-rolled steel from China, HS 7208"}).json()
    assert draft["parse_method"] == "rules" and [c["code"] for c in draft["hs_codes"]] == ["7208"]
    r = client.post("/profiles", json={**draft, "confirmed": True})
    assert r.status_code == 201
    p = r.json()
    assert p["profile_id"].startswith("pf-") and p["hs_codes"][0]["label"] == "Flat-rolled steel"
    assert client.get(f"/profiles/{p['profile_id']}").json() == p
    patched = client.patch(f"/profiles/{p['profile_id']}", json={"hs_codes": [{"code": "7610"}]}).json()
    assert [c["code"] for c in patched["hs_codes"]] == ["7610"] and patched["sectors"] == ["metals"]
    assert patched["role"] == "importer" and patched["updated_at"] >= p["updated_at"]
    assert client.get("/profiles/pf-nope").status_code == 404
    assert client.patch("/profiles/pf-nope", json={"role": "exporter"}).status_code == 404


def test_profile_validation(client):
    assert client.post("/profiles/parse", json={"text": ""}).status_code == 422
    assert client.post("/profiles", json={"home_market": "CN"}).status_code == 422
    assert client.post("/profiles", json={"hs_codes": [{"code": "123"}]}).status_code == 422


def test_events_list_filters_and_pagination(client):
    all_ = client.get("/events").json()
    assert all_["as_of"] == "2026-10-19" and all_["total"] == 7  # ev-future not yet visible
    assert client.get("/events", params={"as_of": "2026-10-20"}).json()["total"] == 8
    assert {e["event_id"] for e in client.get("/events", params={"implementer": "GB"}).json()["items"]} == {"ev-gb"}
    assert client.get("/events", params={"market": "CN"}).json()["total"] == 7
    assert client.get("/events", params={"hs": "87"}).json()["items"][0]["event_id"] == "ev-cars"
    assert client.get("/events", params={"stage": "passed"}).json()["total"] == 1
    page = client.get("/events", params={"limit": 2, "offset": 2}).json()
    assert len(page["items"]) == 2 and page["total"] == 7
    assert client.get("/events", params={"synthetic": "false"}).json()["total"] == 6
    assert client.get("/events", params={"stage": "bogus"}).status_code == 422
    assert client.get("/events", params={"hs": "7"}).status_code == 422


def test_event_detail(client):
    r = client.get("/events/ev-new")
    assert r.status_code == 200
    e = r.json()
    assert e["version_count"] == 1 and e["gta"]["status"] == "unlinked"
    assert [t["kind"] for t in e["timeline"]] == ["evidence", "version"]
    assert client.get("/events/ev-missing").status_code == 404
    assert client.get("/events/ev-future").status_code == 404  # exists, but not visible yet


def test_search(client):
    r = client.post("/events/search", json={"query": "steel tariffs in China"}).json()
    assert r["method"] == "rules" and r["interpreted"]["market"] == "CN"
    assert client.post("/events/search", json={"query": ""}).status_code == 422


def _profile(client):
    body = {"role": "importer", "home_market": "US", "counterpart_countries": ["CN"],
            "hs_codes": [{"code": "7208"}], "confirmed": True}
    return client.post("/profiles", json=body).json()["profile_id"]


def test_brief_and_alerts_routes(client):
    pid = _profile(client)
    b = client.get(f"/profiles/{pid}/brief").json()
    assert b["brief_date"] == "2026-10-19" and b["counts"]["matched"] == 3
    a = client.get(f"/profiles/{pid}/alerts", params={"since": "2026-10-10"}).json()
    assert a["items"] and all(x["issued_at"] >= "2026-10-10" for x in a["items"])
    assert client.get("/profiles/pf-nope/brief").status_code == 404


def test_report_card_route(client):
    rc = client.get("/report-card").json()
    assert rc["demo_data"] is True and rc["settled_events"] == 1
    assert client.get("/report-card", params={"market": "XX"}).status_code == 422


def test_cors_allows_the_frontend(client):
    r = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
