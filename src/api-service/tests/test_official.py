"""/v2/official: the official record that `registry official-build` writes (src/measure-registry) is served from
API_OFFICIAL_DIR, filtered, and read again when a new build replaces the manifest; without a build it says so."""

import json

import pytest
from fastapi.testclient import TestClient

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import official, routes


def measure(mid: str, instrument: str, title: str, stage: str, countries=(), all_partners=False, status="active",
            last="2026-11-01T12:00:00+00:00", **kw) -> dict:
    labels = {"s232": "Section 232 (national security)", "s338": "Section 338 (discrimination)",
              "adcvd": "Antidumping / countervailing duty"}
    return {"measure_id": mid, "aliases": kw.pop("aliases", []), "instrument": instrument,
            "instrument_label": labels[instrument], "title": title, "product": kw.pop("product", ""), "kind": None,
            "countries": list(countries), "all_partners": all_partners, "stage": stage, "status": status,
            "in_force_evidence": "cbp" if stage == "in_force" else None, "last_event_at": last,
            "effective_at": kw.pop("effective_at", None),
            "timeline": [{"at": last, "date": last[:10], "stage": stage, "source": "federal_register",
                          "source_label": "Federal Register", "doc_id": f"fr:{mid}", "title": title,
                          "url": f"https://www.federalregister.gov/d/{mid}", "note": None}], **kw}


MEASURES = [
    measure("s338-canada-motor-vehicles", "s338", "Imposing Additional Duties To Offset Canadian Discrimination "
            "With Respect to Motor Vehicles", "in_force", ["CA"], effective_at="2026-08-22T04:01:00+00:00"),
    measure("s232-fr-2025-13100", "s232", "Adjusting Imports of Polysilicon and Its Derivatives", "passed",
            all_partners=True, product="Polysilicon and Its Derivatives", last="2026-11-12T16:38:00+00:00"),
    measure("adcvd-a-570-198", "adcvd", "Temporary Steel Fencing From China (antidumping duty)", "in_force", ["CN"],
            aliases=["adcvd-731-ta-1732"], last="2026-05-13T12:00:00+00:00"),
    measure("adcvd-a-552-900", "adcvd", "Wooden Fence Components From Vietnam (antidumping duty)", "proposal", ["VN"],
            status="ended", last="2026-04-01T12:00:00+00:00"),
]


def write(folder, measures, built_at="2026-12-01T18:00:00+00:00"):
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"built_at": built_at, "as_of": built_at, "coverage": {"csms": {"documents": 100, "from": "2026-09-15",
                                                                           "to": "2026-12-01"}}}
    (folder / "measures.json").write_text(json.dumps({**meta, "measures": measures}))
    (folder / "manifest.json").write_text(json.dumps({**meta, "outputs": []}))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OFFICIAL_DIR", str(tmp_path / "official"))
    monkeypatch.setattr(config, "OFFICIAL_CHECK_S", 0.0)
    routes.record.reset()
    yield TestClient(create_app()), tmp_path / "official"
    routes.record.reset()


def test_without_a_build_the_record_says_none(client):
    c, _ = client
    r = c.get("/v2/official").json()
    assert (r["source"], r["total"], r["items"]) == ("none", 0, [])
    assert c.get("/v2/official/s232-x").status_code == 404


def test_lists_filters_and_facets(client):
    c, folder = client
    write(folder, MEASURES)
    r = c.get("/v2/official").json()
    assert r["source"] == "official" and r["built_at"] == "2026-12-01T18:00:00+00:00" and r["total"] == 4
    assert r["coverage"]["csms"]["from"] == "2026-09-15"
    assert r["labels"]["s338"] == "Section 338 (discrimination)"
    assert r["facets"]["instrument"] == {"adcvd": 2, "s338": 1, "s232": 1}
    assert r["items"][0]["timeline"][0]["url"].startswith("https://www.federalregister.gov/")
    # a country keeps its own measures and the ones on all trading partners
    cn = c.get("/v2/official", params={"country": "cn"}).json()
    assert [m["measure_id"] for m in cn["items"]] == ["s232-fr-2025-13100", "adcvd-a-570-198"]
    assert c.get("/v2/official", params={"instrument": "adcvd", "status": "active"}).json()["total"] == 1
    staged = c.get("/v2/official", params={"stage": "in_force"}).json()
    assert staged["total"] == 2 and staged["facets"]["stage"] == {"proposal": 1, "passed": 1, "in_force": 2}
    assert [m["measure_id"] for m in c.get("/v2/official", params={"q": "polysil"}).json()["items"]] == \
        ["s232-fr-2025-13100"]
    page = c.get("/v2/official", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 4 and len(page["items"]) == 1
    assert c.get("/v2/official", params={"stage": "rumor"}).status_code == 422


def test_one_measure_by_id_or_alias(client):
    c, folder = client
    write(folder, MEASURES)
    assert c.get("/v2/official/adcvd-a-570-198").json()["title"].startswith("Temporary Steel Fencing")
    assert c.get("/v2/official/adcvd-731-ta-1732").json()["measure_id"] == "adcvd-a-570-198"
    assert c.get("/v2/official/nope").status_code == 404


def test_a_new_build_is_served_without_a_restart(client):
    c, folder = client
    write(folder, MEASURES[:1])
    assert c.get("/v2/official").json()["total"] == 1
    write(folder, MEASURES, built_at="2026-12-01T19:00:00+00:00")
    r = c.get("/v2/official").json()
    assert (r["total"], r["built_at"]) == (4, "2026-12-01T19:00:00+00:00")


def test_listing_without_data():
    assert official.listing(None)["source"] == "none"
    assert official.one(None, "x") is None
