import json
import os
import signal
import time

import httpx
import pandas as pd
import pytest

from trade_risk_collector import cli, config, gdelt, metadata, parse, storage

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
    """This run's attempt lines: runs.jsonl on local disk, or, on GCS, the lines kept for the run's object
    (run_summary lines are tested in test_metadata.py)."""
    lines = metadata._lines if config.GCS_BUCKET else config.RUNS_LOG.read_text().splitlines()
    return [r for r in map(json.loads, lines) if r.get("record") != "run_summary"]


VOLATILE = ("attempt_id", "run_id", "started_at", "finished_at", "duration_s")


def test_collect_ok(fetch, gkg_zip):
    assert cli.collect(TS, None) == "ok"
    assert storage.load_raw(TS) is not None
    assert storage.clean_exists(TS)
    r = runs()[-1]
    assert r["started_at"] <= r["finished_at"]
    assert {k: v for k, v in r.items() if k not in VOLATILE} == {
        "mode": "ts", "cloud_run_execution_id": None, "ts": TS, "lookback": 0, "status": "ok", "n_articles": 1,
        "raw_uri": storage.raw_uri(TS), "raw_size_bytes": len(gkg_zip),
        "clean_uri": storage.clean_uri(TS), "clean_size_bytes": storage.clean_path(TS).stat().st_size,
    }


def test_rerun_is_skipped(fetch):
    cli.collect(TS, None)
    assert cli.collect(TS, None) == "skipped"
    assert fetch == [TS]
    assert runs()[-1]["status"] == "skipped" and runs()[-1]["clean_uri"] == storage.clean_uri(TS)


def test_jsonl_failure_keeps_the_attempt_result(fetch, monkeypatch, caplog):
    def disk_full(line):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(storage, "append_run", disk_full)
    assert cli.collect(TS, None) == "ok"  # still ok, so the run never counts it as an error or redoes it
    assert storage.clean_exists(TS) and fetch == [TS]
    assert "could not append" in caplog.text
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: CORRUPT_ZIP)
    with pytest.raises(ValueError, match="corrupt GKG zip"):  # the original exception, not the OSError
        cli.collect("20261016171500", None)


def test_clean_exists_failure_is_recorded(monkeypatch):
    def broken(ts):
        raise ConnectionError("GCS unreachable")

    monkeypatch.setattr(storage, "clean_exists", broken)
    with pytest.raises(ConnectionError):
        cli.collect(TS, None)
    assert runs()[-1]["status"] == "error" and "GCS unreachable" in runs()[-1]["error"]


def test_interrupted_attempt_is_recorded(monkeypatch, fetch):
    def interrupted(data, ts):
        raise KeyboardInterrupt

    monkeypatch.setattr(parse, "parse_gkg", interrupted)
    with pytest.raises(KeyboardInterrupt):
        cli.collect(TS, None)
    r = runs()[-1]
    assert (r["status"], r["error"]) == ("error", "interrupted")
    assert r["raw_uri"] == storage.raw_uri(TS)  # raw was archived before the interruption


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


# --- Raw zip integrity (local disk and GCS) ------------------------------------

CORRUPT_ZIP = b"PK\x03\x04 truncated"


@pytest.fixture(params=["local", "gcs"])
def backend(request):
    if request.param == "gcs":
        request.getfixturevalue("gcs")
    return request.param


def test_valid_archived_zip_is_reused_without_download_or_upload(backend, fetch, monkeypatch, gkg_zip):
    storage.save_raw(TS, gkg_zip)
    saved = []
    monkeypatch.setattr(storage, "save_raw", lambda ts, data: saved.append(ts))
    assert cli.collect(TS, None) == "ok"
    assert fetch == [] and saved == []
    assert storage.clean_exists(TS)


def test_corrupt_archived_zip_is_downloaded_again(backend, fetch, gkg_zip):
    storage.save_raw(TS, CORRUPT_ZIP)
    assert cli.collect(TS, None) == "ok"
    assert fetch == [TS]
    assert storage.load_raw(TS) == gkg_zip
    assert storage.clean_exists(TS)


def test_corrupt_download_is_never_saved(backend, monkeypatch):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: CORRUPT_ZIP)
    with pytest.raises(ValueError, match="corrupt GKG zip"):
        cli.collect(TS, None)
    assert storage.load_raw(TS) is None
    assert not storage.clean_exists(TS)
    assert runs()[-1]["status"] == "error"


@pytest.mark.parametrize("replacement", ["corrupt", "network error", "404"])
def test_failed_replacement_keeps_archive_untouched(backend, monkeypatch, replacement):
    storage.save_raw(TS, CORRUPT_ZIP)

    def fake(ts, client):
        if replacement == "network error":
            raise httpx.ConnectError("network down")
        return CORRUPT_ZIP[:5] if replacement == "corrupt" else None

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    try:
        status = cli.collect(TS, None)
    except (ValueError, httpx.ConnectError):
        status = "error"
    assert status == ("missing" if replacement == "404" else "error")
    assert storage.load_raw(TS) == CORRUPT_ZIP  # nothing overwrote it; the next run tries again
    assert not storage.clean_exists(TS)


def test_valid_zip_is_reused_after_parse_failure(backend, fetch, monkeypatch):
    real_parse = parse.parse_gkg

    def broken(data, ts):
        raise RuntimeError("parse failed")

    monkeypatch.setattr(parse, "parse_gkg", broken)
    with pytest.raises(RuntimeError):
        cli.collect(TS, None)
    assert storage.load_raw(TS) is not None and not storage.clean_exists(TS)

    monkeypatch.setattr(parse, "parse_gkg", real_parse)
    assert cli.collect(TS, None) == "ok"
    assert fetch == [TS]  # downloaded once, processed from the archive on retry


def test_completed_batch_is_skipped_even_if_raw_is_corrupt(backend, fetch):
    storage.save_raw(TS, CORRUPT_ZIP)
    storage.save_clean(TS, pd.DataFrame({"batch_ts": [TS]}))
    assert cli.collect(TS, None) == "skipped"
    assert fetch == []
    assert storage.load_raw(TS) == CORRUPT_ZIP


# --- CLI end to end (main() with fake GDELT) ---------------------------------

import sys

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
    assert sorted(by_ts) == window  # skipped batches are recorded too
    assert {by_ts[ts]["status"] for ts in done} == {"skipped"}
    assert {by_ts[ts]["status"] for ts in unpublished} == {"missing"}
    assert (by_ts[window[0]]["status"], by_ts[window[0]]["lookback"]) == ("ok", config.MAX_LOOKBACK)
    assert by_ts[LATEST]["lookback"] == 0
    assert {(r["run_id"], r["mode"]) for r in runs()} == {(runs()[0]["run_id"], "latest")}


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



# --- Circuit breaker and run time budget --------------------------------------

T = config.BREAKER_THRESHOLD


def batches(n: int) -> list[str]:
    """n consecutive batch timestamps ending at LATEST, oldest first."""
    start = LATEST
    for _ in range(n - 1):
        start = gdelt.prev_ts(start)
    return cli.backfill_range(start, LATEST)


def fake_fetch(monkeypatch, gkg_zip, fail=(), missing=()) -> list:
    """Fake fetch_gkg: network error for `fail`, 404 (None) for `missing`, else a batch. Returns requested ts."""
    calls = []

    def fake(ts, client):
        calls.append(ts)
        if ts in fail:
            raise httpx.ConnectError("network down")
        return None if ts in missing else gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    return calls


def fake_gdelt(monkeypatch, handler) -> list:
    """Serve main()'s httpx.Client from handler, so the real retry code runs. Returns requested URLs."""
    urls = []
    real_client = httpx.Client

    def route(request):
        urls.append(str(request.url))
        return handler(request)

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(route), **kw))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return urls


def test_transient_network_error_then_success(monkeypatch, gkg_zip):
    a, b = batches(2)
    seen = []

    def handler(request):
        seen.append(1)
        if len(seen) == 1:
            raise httpx.ConnectError("blip", request=request)
        return httpx.Response(200, content=gkg_zip)

    urls = fake_gdelt(monkeypatch, handler)
    run_main(monkeypatch, "--backfill", a, b)  # exit 0: no SystemExit
    assert [r["status"] for r in runs()] == ["ok", "ok"]
    assert len(urls) == 3  # one retry, then both batches succeed


@pytest.mark.parametrize("failure", ["connect", 503, 429])
def test_breaker_trips_on_consecutive_outages(monkeypatch, caplog, failure):
    ts = batches(T + 3)

    def handler(request):
        if failure == "connect":
            raise httpx.ConnectError("network down", request=request)
        return httpx.Response(failure)

    urls = fake_gdelt(monkeypatch, handler)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--backfill", ts[0], ts[-1])
    assert e.value.code == 1
    assert [r["status"] for r in runs()] == ["error"] * T
    assert len(urls) == T * config.HTTP_RETRIES  # the last 3 batches never hit GDELT
    assert f"aborted: circuit breaker: {T} consecutive batches failed" in caplog.text
    assert f"3 batches not attempted: {ts[T]}..{ts[-1]}" in caplog.text


def test_ok_batch_resets_breaker(monkeypatch, gkg_zip):
    ts = batches(2 * T)
    fail = set(ts[:T - 1]) | set(ts[T:2 * T - 1])  # T-1 failures, ok, T-1 failures, ok
    calls = fake_fetch(monkeypatch, gkg_zip, fail=fail)
    assert cli.run_batches(ts, None) == {"error": 2 * (T - 1), "ok": 2}
    assert calls == ts


@pytest.mark.parametrize("kind", ["skipped", "missing"])
def test_skipped_and_missing_do_not_reset_breaker(monkeypatch, gkg_zip, kind):
    ts = batches(T + 2)
    gap = ts[2]
    if kind == "skipped":
        storage.save_clean(gap, pd.DataFrame({"batch_ts": [gap]}))
    fake_fetch(monkeypatch, gkg_zip, fail=set(ts) - {gap}, missing={gap})
    # Failures on both sides of the gap add up to T, so the last batch is never attempted
    assert cli.run_batches(ts, None) == {"error": T, kind: 1, "not_attempted": 1}


def test_404_does_not_trip_breaker(monkeypatch):
    ts = batches(T + 3)
    urls = fake_gdelt(monkeypatch, lambda request: httpx.Response(404))
    run_main(monkeypatch, "--backfill", ts[0], ts[-1])  # missing alone exits 0
    assert [r["status"] for r in runs()] == ["missing"] * len(ts)
    assert len(urls) == len(ts)  # 404 is never retried


def test_403_aborts_run_immediately(monkeypatch, caplog):
    ts = batches(4)
    urls = fake_gdelt(monkeypatch, lambda request: httpx.Response(403))
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--backfill", ts[0], ts[-1])
    assert e.value.code == 1
    assert len(urls) == 1
    assert [r["status"] for r in runs()] == ["error"]
    assert "aborted: GDELT returned HTTP 403" in caplog.text
    assert "3 batches not attempted" in caplog.text


def test_latest_outage_reports_breaker_not_missing(monkeypatch, caplog):
    def handler(request):
        if request.url.path.endswith("lastupdate.txt"):
            return httpx.Response(200, text=f"1 abc {gdelt.gkg_url(LATEST)}\n")
        return httpx.Response(503)

    fake_gdelt(monkeypatch, handler)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--ts", "latest")
    assert e.value.code == 1  # not the "no GKG batch available" message
    assert "circuit breaker" in caplog.text
    assert f"{config.MAX_LOOKBACK + 1 - T} batches not attempted" in caplog.text


def test_time_budget_stops_starting_new_batches(monkeypatch, gkg_zip, caplog):
    ts = batches(4)
    fake_fetch(monkeypatch, gkg_zip)
    fetch, now = gdelt.fetch_gkg, [0.0]

    def slow(t, client):
        now[0] += 100
        return fetch(t, client)

    monkeypatch.setattr(gdelt, "fetch_gkg", slow)
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    assert cli.run_batches(ts, None, deadline=150) == {"ok": 2, "not_attempted": 2}
    assert "aborted: run time budget" in caplog.text


def test_rerun_after_breaker_resumes_from_gcs(gcs, monkeypatch, gkg_zip):
    ts = batches(T + 4)
    fake_fetch(monkeypatch, gkg_zip, fail=set(ts[2:]))
    assert cli.run_batches(ts, None) == {"ok": 2, "error": T, "not_attempted": 2}

    calls = fake_fetch(monkeypatch, gkg_zip)  # GDELT is back
    assert cli.run_batches(ts, None) == {"skipped": 2, "ok": T + 2}
    assert calls == ts[2:]  # batches done before the outage are not downloaded again
    assert all(f"clean/gkg/{t}.parquet" in gcs for t in ts)


def test_each_invocation_gets_its_own_run_id(monkeypatch, gkg_zip):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: gkg_zip)
    run_main(monkeypatch, "--backfill", "20261017180000", "20261017183000")
    run_main(monkeypatch, "--ts", "20261017183000")
    first, second = runs()[:3], runs()[3:]
    assert len({r["run_id"] for r in first}) == 1 and {r["mode"] for r in first} == {"backfill"}
    assert [(r["status"], r["mode"]) for r in second] == [("skipped", "ts")]
    assert second[0]["run_id"] != first[0]["run_id"]
    assert len({r["attempt_id"] for r in runs()}) == 4


def test_sigterm_records_attempt_and_exits_143(monkeypatch, gkg_zip):
    def terminated(ts, client):
        if ts == "20261017181500":
            os.kill(os.getpid(), signal.SIGTERM)  # handled by cli._on_sigterm while the batch is in progress
        return gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", terminated)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--backfill", "20261017180000", "20261017183000")
    assert e.value.code == 143
    assert [(r["status"], r.get("error")) for r in runs()] == [("ok", None), ("error", "interrupted")]
    assert not storage.clean_exists("20261017181500") and not storage.clean_exists("20261017183000")
