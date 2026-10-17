import json

import pytest

from trade_risk_collector import cli, config, gdelt, storage

TS = "20261016170000"


@pytest.fixture
def fetch(monkeypatch, gkg_zip) -> list:
    """Fake GDELT download; returns the list of requested timestamps."""
    calls = []

    def fake(ts, client):
        calls.append(ts)
        return gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    return calls


def runs() -> list[dict]:
    return [json.loads(line) for line in config.RUNS_LOG.read_text().splitlines()]


def test_collect_ok(fetch):
    assert cli.collect(TS, None) == "ok"
    assert storage.load_raw(TS) is not None
    assert storage.clean_exists(TS)
    assert runs()[-1] | {"duration_s": 0} == {"ts": TS, "lookback": 0, "status": "ok", "n_articles": 1, "duration_s": 0}


def test_rerun_is_skipped(fetch):
    cli.collect(TS, None)
    assert cli.collect(TS, None) == "skipped"
    assert fetch == [TS]


def test_missing_batch(monkeypatch):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None)
    assert cli.collect(TS, None) == "missing"
    assert not storage.clean_exists(TS)
    assert runs()[-1]["status"] == "missing"


def test_collect_ok_gcs(gcs, fetch):
    assert cli.collect(TS, None) == "ok"
    assert set(gcs) == {f"raw/gkg/{TS}.gkg.csv.zip", f"clean/gkg/{TS}.parquet"}


def test_gcs_clean_upload_failure_is_retried(gcs, fetch, monkeypatch):
    class BrokenBlob:
        def exists(self):
            return False

        def upload_from_string(self, *args, **kwargs):
            raise ConnectionError("upload failed")

    blob = storage._blob
    monkeypatch.setattr(storage, "_blob", lambda key: BrokenBlob() if key.endswith(".parquet") else blob(key))
    with pytest.raises(ConnectionError):
        cli.collect(TS, None)
    assert runs()[-1]["status"] == "error"
    assert not storage.clean_exists(TS)

    # Next run finishes the batch from the archived raw zip without downloading again
    monkeypatch.setattr(storage, "_blob", blob)
    assert cli.collect(TS, None) == "ok"
    assert storage.clean_exists(TS)
    assert fetch == [TS]


# --- CLI end to end (main() with fake GDELT) ---------------------------------

import sys

import pandas as pd

LATEST = "20261017200000"


def run_main(monkeypatch, *argv) -> None:
    monkeypatch.setattr(sys, "argv", ["collect", *argv])
    cli.main()


def test_latest_sweeps_whole_window(monkeypatch, gkg_zip):
    window = cli.lookback_window(LATEST)
    assert len(window) == config.MAX_LOOKBACK + 1 and window[-1] == LATEST
    done, unpublished = window[1:3], window[-3:]  # 2 already collected, 3 not on GDELT yet (incl. LATEST)
    for ts in done:
        storage.save_clean(ts, pd.DataFrame({"batch_ts": [ts]}))
    monkeypatch.setattr(gdelt, "latest_ts", lambda client: LATEST)
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None if ts in unpublished else gkg_zip)

    run_main(monkeypatch, "--ts", "latest")  # exit 0: no SystemExit

    assert all(storage.clean_exists(ts) for ts in window if ts not in unpublished)
    by_ts = {r["ts"]: r for r in runs()}
    assert sorted(by_ts) == sorted(set(window) - set(done))  # skipped batches write no record
    assert {by_ts[ts]["status"] for ts in unpublished} == {"missing"}
    assert by_ts[window[0]] | {"duration_s": 0} == {
        "ts": window[0], "lookback": config.MAX_LOOKBACK, "status": "ok", "n_articles": 1, "duration_s": 0,
    }
    assert by_ts[LATEST]["lookback"] == 0


def test_latest_nothing_available_exits_nonzero(monkeypatch):
    monkeypatch.setattr(gdelt, "latest_ts", lambda client: LATEST)
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--ts", "latest")
    assert e.value.code not in (0, None)
    assert [r["status"] for r in runs()] == ["missing"] * (config.MAX_LOOKBACK + 1)


def test_backfill_continues_after_error(monkeypatch, gkg_zip):
    a, b, c = cli.backfill_range("20261017180000", "20261017183000")

    def fake(ts, client):
        if ts == b:
            raise ConnectionError("network down")
        return gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--backfill", a, c)
    assert e.value.code == 1
    assert storage.clean_exists(a) and not storage.clean_exists(b) and storage.clean_exists(c)
    assert [r["status"] for r in runs()] == ["ok", "error", "ok"]


def test_single_ts_error_exits_1(monkeypatch):
    def fake(ts, client):
        raise ConnectionError("down")

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--ts", TS)
    assert e.value.code == 1
    assert runs()[-1]["status"] == "error"


@pytest.mark.parametrize(
    "argv",
    [
        ["--ts", "20261017181000"],                           # not on the 15-min grid
        ["--ts", "2026101718"],                               # too short
        ["--backfill", "20261017180000", "2026-10-17"],       # wrong format
        ["--backfill", "20261017190000", "20261017180000"],   # START after END
    ],
)
def test_bad_timestamps_are_rejected_before_any_download(monkeypatch, argv):
    monkeypatch.setattr(gdelt, "latest_ts", lambda client: pytest.fail("must not hit GDELT"))
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: pytest.fail("must not hit GDELT"))
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, *argv)
    assert e.value.code == 2
    assert not config.RUNS_LOG.exists()
