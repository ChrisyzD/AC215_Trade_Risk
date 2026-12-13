"""Whom the record says a measure falls on (scripts/countries_check.py): which measures no lane can meet, and how the
rules' countries are counted beside a model's reading."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("countries_check", ROOT / "scripts" / "countries_check.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)


def measure(mid: str, instrument: str, countries: list[str], read: dict | None = None, **over) -> dict:
    block = None if read is None else {"agrees": [], "added": [], "held": [], "elsewhere": [], **read}
    return {"measure_id": mid, "instrument": instrument, "title": mid, "countries": countries, "all_partners": False,
            "stage": "in_force", "read": None if block is None else {"countries": block}, **over}


def model(*codes: str) -> list[dict]:
    return [{"country": c, "quote": "...", "doc_id": "fr:1", "read_by": "model"} for c in codes]


RECORD = [
    measure("s301-forced-labor", "s301", [], {"added": model("AR", "BD", "CA")}),                 # the rules name none
    measure("ec-entity-list", "export_control", ["CN", "SG"], {"agrees": ["CN", "SG"]}),          # the same
    measure("ec-unverified", "export_control", ["CN", "AE"], {"agrees": ["CN"], "held": model("TR")}),   # they differ
    measure("ieepa-x", "ieepa", ["CU"], {"elsewhere": model("RU")}),            # elsewhere is not the measure's own
    measure("s232-steel", "s232", [], {"added": model("CA")}, all_partners=True),                # on every partner
    measure("adcvd-a-518-001", "adcvd", [], {"added": model("QA")}),            # a case: its number's country, not compared
    measure("other-y", "other", [], None, stage="passed"),                      # never read by the model
    measure("ec-list", "export_control", [], {}),                               # neither names a country
]


def test_measures_no_lane_can_meet_are_those_with_no_country_that_are_not_on_every_partner():
    got = cc.run(RECORD)["no_lane_can_meet"]
    assert got["ids"] == ["adcvd-a-518-001", "ec-list", "other-y", "s301-forced-labor"]
    assert got["measures"] == 4 and got["in_force"] == 3
    assert got["by_instrument"] == {"s301": 1, "adcvd": 1, "other": 1, "export_control": 1}


def test_the_rules_countries_beside_the_models():
    got = cc.run(RECORD)["beside_the_model"]
    assert got["measures_compared"] == 4 and got["neither names a country"] == 1
    assert (got["same countries"], got["the rules name none"], got["they differ"], got["the model names none"]) == (1, 1, 1, 1)
    # right: CN, SG and CN; only the rules: AE and CU; only the model: AR, BD, CA and TR
    assert got["countries"] == {"right": 3, "extra": 2, "missed": 4, "precision": 0.6, "recall": 0.429}
    assert [d["measure_id"] for d in got["differ"]] == ["s301-forced-labor", "ec-unverified", "ieepa-x"]
    assert got["differ"][1] == {"measure_id": "ec-unverified", "title": "ec-unverified", "rules_only": ["AE"],
                                "model_only": ["TR"]}


def test_a_measure_the_model_did_not_read_is_left_out():
    assert cc.model_countries(RECORD[6]) is None and cc.model_countries(RECORD[7]) == set()
    assert cc.run([RECORD[6]])["beside_the_model"]["measures_compared"] == 0
