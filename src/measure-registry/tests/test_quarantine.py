"""The 2025 quarantine: every entry point raises on the sealed period, before any network or disk access."""

import json
from datetime import date

import pytest

from trade_risk_registry import build, cli, fetch, quarantine
from trade_risk_registry.quarantine import QuarantineError


@pytest.mark.parametrize("d", [date(2025, 1, 1), "2025-01-01", "2025-06-30", date(2026, 11, 1)])
def test_sealed_dates_raise(d):
    with pytest.raises(QuarantineError):
        quarantine.check_date(d, "x")


@pytest.mark.parametrize("d", [None, ""])
def test_unknown_date_raises(d):
    with pytest.raises(QuarantineError):
        quarantine.check_date(d, "x")


def test_last_open_day_passes():
    quarantine.check_date(date(2024, 12, 31), "x")
    quarantine.check_window(date(2018, 1, 1), date(2024, 12, 31))


def test_cli_refuses_a_2025_window_without_network(monkeypatch, tmp_path):
    def no_network(*a, **k):
        raise AssertionError("network touched")
    monkeypatch.setattr(fetch, "_get", no_network)
    with pytest.raises(QuarantineError):
        cli.main(["--data-dir", str(tmp_path), "fetch-fr", "--start", "2024-12-01", "--end", "2025-01-01"])
    assert not any(tmp_path.iterdir())


def test_fetch_refuses_a_2025_document_in_a_response_and_writes_nothing(monkeypatch, tmp_path):
    # The API returning a sealed document (a bad query, a server bug) must stop the fetch before it is stored
    page = {"count": 1, "results": [{"document_number": "2025-00001", "publication_date": "2025-01-02"}]}
    monkeypatch.setattr(fetch, "_get", lambda url: json.dumps(page).encode())
    with pytest.raises(QuarantineError):
        fetch._fetch_window(date(2024, 1, 1), date(2024, 12, 31), ["document_number"], None, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_fetch_text_refuses_a_2025_document(tmp_path):
    with pytest.raises(QuarantineError):
        fetch.fetch_text({"document_number": "2025-00001", "publication_date": "2025-01-02",
                          "raw_text_url": "https://example.invalid"}, tmp_path)


def test_build_refuses_raw_data_with_a_2025_document(fixture_data, tmp_path):
    # A real 2024 record re-dated into 2025 and dropped into the raw folder
    raw = tmp_path / "data/raw/fr"
    (raw / "documents").mkdir(parents=True)
    page = json.loads(next((fixture_data / "raw/fr/documents").glob("*.json")).read_text())
    page["response"]["results"] = page["response"]["results"][:1]
    page["response"]["results"][0]["publication_date"] = "2025-01-03"
    (raw / "documents/2025_p1.json").write_text(json.dumps(page))
    with pytest.raises(QuarantineError):
        build.build(tmp_path / "data", tmp_path / "out")
    assert not (tmp_path / "out").exists()
