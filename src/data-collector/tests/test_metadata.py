"""Run records: attempt lines plus one run_summary line, in runs.jsonl (local disk) or one GCS object per run."""

import json
import logging
import os
import signal
import sys
from datetime import datetime, timezone

import httpx
import pandas as pd
import pytest
from google.api_core.exceptions import ServiceUnavailable
from google.cloud.storage.retry import DEFAULT_RETRY

from trade_risk_collector import cli, config, gdelt, metadata, storage

TS = "20261016170000"
START, END = "20261017180000", "20261017183000"  # a three-batch backfill
ATTEMPT_KEYS = {"attempt_id", "run_id", "mode", "cloud_run_execution_id", "ts", "lookback", "started_at", "status",
                "finished_at", "duration_s"}
OK_KEYS = ATTEMPT_KEYS | {"raw_uri", "raw_size_bytes", "n_articles", "clean_uri", "clean_size_bytes"}
SUMMARY_KEYS = {"record", "run_id", "mode", "started_at", "finished_at", "duration_s", "exit_code", "counts",
                "abort_reason", "error", "cloud_run_execution_id", "storage_backend", "bucket"}


@pytest.fixture
def fetch(monkeypatch, gkg_zip):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: gkg_zip)


def run_main(monkeypatch, *argv) -> int:
    """main() with argv; returns its exit code (0 when it returns normally)."""
    monkeypatch.setattr(sys, "argv", ["collect", *argv])
    try:
        cli.main()
    except SystemExit as e:
        return e.code
    return 0


def local_lines() -> list[dict]:
    return [json.loads(line) for line in config.RUNS_LOG.read_text().splitlines()]


def run_objects(store) -> dict[str, list[dict]]:
    """GCS run record key -> its lines."""
    return {k: [json.loads(line) for line in v.decode().splitlines()]
            for k, v in store.items() if k.startswith(config.RUN_RECORDS_PREFIX + "/")}


def no_gcs(monkeypatch) -> None:
    monkeypatch.setattr(storage, "_blob", lambda key: pytest.fail(f"local mode touched GCS: {key}"))


# --- Local mode: runs.jsonl ----------------------------------------------------

def test_local_run_appends_attempts_then_one_summary(monkeypatch, fetch):
    no_gcs(monkeypatch)
    assert run_main(monkeypatch, "--backfill", START, END) == 0
    *attempts, summary = local_lines()
    assert [set(r) for r in attempts] == [OK_KEYS] * 3  # attempt lines as before
    assert [r["status"] for r in attempts] == ["ok"] * 3
    assert set(summary) == SUMMARY_KEYS and summary["record"] == "run_summary"
    assert summary | {"started_at": None, "finished_at": None, "duration_s": None} == {
        "record": "run_summary", "run_id": metadata.run_id, "mode": "backfill", "started_at": None,
        "finished_at": None, "duration_s": None, "exit_code": 0, "counts": {"ok": 3}, "abort_reason": None,
        "error": None, "cloud_run_execution_id": None, "storage_backend": "local", "bucket": None}
    assert {r["run_id"] for r in attempts} == {summary["run_id"]}
    assert summary["started_at"] <= attempts[0]["started_at"] and summary["finished_at"] >= attempts[-1]["finished_at"]


def test_local_runs_append_to_the_same_file(monkeypatch, fetch):
    assert run_main(monkeypatch, "--ts", TS) == 0
    assert run_main(monkeypatch, "--ts", TS) == 0
    lines = local_lines()
    assert [(r.get("record"), r.get("status")) for r in lines] == [
        (None, "ok"), ("run_summary", None), (None, "skipped"), ("run_summary", None)]
    assert lines[0]["run_id"] == lines[1]["run_id"] != lines[2]["run_id"] == lines[3]["run_id"]


def test_skipped_is_counted_as_skipped_not_as_failure(monkeypatch, gkg_zip):
    window = cli.lookback_window("20261017200000")
    done, unpublished = window[1:3], window[-3:]
    for ts in done:
        storage.save_clean(ts, pd.DataFrame({"batch_ts": [ts]}))
    monkeypatch.setattr(gdelt, "latest_ts", lambda client: window[-1])
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None if ts in unpublished else gkg_zip)
    assert run_main(monkeypatch, "--ts", "latest") == 0
    summary = local_lines()[-1]
    assert summary["counts"] == {"ok": len(window) - 5, "skipped": 2, "missing": 3}
    assert (summary["exit_code"], summary["error"], summary["abort_reason"]) == (0, None, None)


def test_abort_records_reason_and_not_attempted(monkeypatch):
    ts = cli.backfill_range("20261017180000", "20261017184500")
    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(
        transport=httpx.MockTransport(lambda request: httpx.Response(403)), **kw))
    assert run_main(monkeypatch, "--backfill", ts[0], ts[-1]) == 1
    *attempts, summary = local_lines()
    assert [r["status"] for r in attempts] == ["error"]  # not_attempted batches get no line
    assert summary["counts"] == {"error": 1, "not_attempted": 3}
    assert summary["abort_reason"].startswith("GDELT returned HTTP 403") and summary["exit_code"] == 1


def test_failure_before_any_attempt_still_has_a_summary(monkeypatch):
    def down(client):
        raise httpx.ConnectError("lastupdate.txt unreachable")

    monkeypatch.setattr(gdelt, "latest_ts", down)
    monkeypatch.setattr(sys, "argv", ["collect"])
    with pytest.raises(httpx.ConnectError):  # propagates as before: Python exits 1
        cli.main()
    [summary] = local_lines()
    assert (summary["record"], summary["mode"], summary["exit_code"], summary["counts"]) == (
        "run_summary", "latest", 1, {})
    assert "lastupdate.txt unreachable" in summary["error"]


def test_nothing_published_records_the_exit_message(monkeypatch):
    monkeypatch.setattr(gdelt, "latest_ts", lambda client: "20261017200000")
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None)
    code = run_main(monkeypatch)
    summary = local_lines()[-1]
    assert isinstance(code, str) and code.startswith("no GKG batch available")  # Python prints it and exits 1
    assert (summary["exit_code"], summary["error"]) == (1, code)
    assert summary["counts"] == {"missing": config.MAX_LOOKBACK + 1}


def test_invalid_arguments_leave_no_record(monkeypatch):
    assert run_main(monkeypatch, "--backfill", END, START) == 2
    assert not config.RUNS_LOG.exists()


def test_cloud_run_execution_id_is_recorded(monkeypatch, fetch):
    monkeypatch.setenv("CLOUD_RUN_EXECUTION", "trade-risk-collector-abc12")
    run_main(monkeypatch, "--ts", TS)
    assert {r["cloud_run_execution_id"] for r in local_lines()} == {"trade-risk-collector-abc12"}


# --- GCS mode: one object per run ----------------------------------------------

def test_gcs_run_writes_one_object_and_no_local_file(gcs, monkeypatch, fetch, caplog):
    caplog.set_level(logging.INFO)
    assert run_main(monkeypatch, "--backfill", START, END) == 0
    [(key, lines)] = run_objects(gcs).items()
    *attempts, summary = lines
    assert key == f"ops/collector/runs/{summary['started_at'][:10]}/{metadata.run_id}.jsonl"
    assert summary["started_at"].endswith("+00:00")
    assert [set(r) for r in attempts] == [OK_KEYS] * 3 and [r["status"] for r in attempts] == ["ok"] * 3
    assert {r["run_id"] for r in lines} == {metadata.run_id}
    assert (summary["storage_backend"], summary["bucket"], summary["counts"]) == ("gcs", "test-bucket", {"ok": 3})
    assert attempts[0]["clean_uri"] == f"gs://test-bucket/clean/gkg/{START}.parquet"
    assert not config.RUNS_LOG.exists()  # GCS runs never write runs.jsonl
    # The object holds exactly the lines that were logged
    logged = [r.message.split(" ", 1)[1] for r in caplog.records if r.message.startswith(("run {", "run_summary {"))]
    assert gcs[key].decode() == "".join(line + "\n" for line in logged)


def test_gcs_directory_is_the_utc_start_date(gcs, monkeypatch, fetch):
    real_now = metadata.now
    # The run starts at 23:59:59 UTC; its later lines carry the real time, and the folder follows the start
    late = datetime(2026, 10, 17, 23, 59, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(metadata, "now", lambda: late)
    metadata.start_run("ts")
    monkeypatch.setattr(metadata, "start_run", lambda mode: None)  # keep that start time for main()
    monkeypatch.setattr(metadata, "now", real_now)
    run_main(monkeypatch, "--ts", TS)
    [key] = run_objects(gcs)
    assert key == f"ops/collector/runs/2026-10-17/{metadata.run_id}.jsonl"


def test_each_gcs_run_gets_its_own_object(gcs, monkeypatch, fetch):
    run_main(monkeypatch, "--ts", TS)
    run_main(monkeypatch, "--ts", TS)
    objects = run_objects(gcs)
    assert len(objects) == 2
    statuses = sorted([r.get("status") for r in lines if "status" in r] for lines in objects.values())
    assert statuses == [["ok"], ["skipped"]]
    assert len({lines[0]["run_id"] for lines in objects.values()}) == 2


def test_only_run_records_are_create_only(gcs, monkeypatch, fetch):
    run_main(monkeypatch, "--ts", TS)
    kwargs = dict(gcs.uploads)
    [key] = run_objects(gcs)
    assert kwargs[key]["if_generation_match"] == 0
    for data_key in (f"raw/gkg/{TS}.gkg.csv.zip", f"clean/gkg/{TS}.parquet"):
        assert "if_generation_match" not in kwargs[data_key]  # raw / clean overwrite as before
        assert kwargs[data_key]["retry"] is DEFAULT_RETRY


def test_raw_and_clean_still_overwrite(gcs, gkg_zip):
    gcs[f"raw/gkg/{TS}.gkg.csv.zip"] = b"old"
    gcs[f"clean/gkg/{TS}.parquet"] = b"old"
    storage.save_raw(TS, gkg_zip)
    storage.save_clean(TS, pd.DataFrame({"batch_ts": [TS]}))
    assert gcs[f"raw/gkg/{TS}.gkg.csv.zip"] == gkg_zip and gcs[f"clean/gkg/{TS}.parquet"] != b"old"


@pytest.mark.parametrize("fails, exit_code", [(False, 0), (True, 1)])
def test_run_record_upload_failure_keeps_the_exit_code(gcs, monkeypatch, gkg_zip, caplog, fails, exit_code):
    blob = storage._blob

    class DownBlob:
        def upload_from_string(self, *args, **kwargs):
            raise ServiceUnavailable("GCS down")

    monkeypatch.setattr(storage, "_blob", lambda key: DownBlob() if key.startswith("ops/") else blob(key))

    def fake(ts, client):
        if fails and ts == START:
            raise ConnectionError("network down")
        return gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", fake)
    assert run_main(monkeypatch, "--backfill", START, END) == exit_code
    assert run_objects(gcs) == {} and storage.clean_exists(END)
    assert "could not store the record of run" in caplog.text and "GCS down" in caplog.text


def test_run_record_upload_has_a_bounded_retry(gcs, monkeypatch):
    storage.save_run_record("2026-10-17", "r", b"{}\n")
    [(key, kwargs)] = gcs.uploads
    assert kwargs["retry"].timeout == kwargs["timeout"] == config.RUN_RECORD_UPLOAD_S


def test_existing_identical_run_record_is_accepted(gcs):
    """A retried upload whose first try had already succeeded gets 412; the same bytes mean it is stored."""
    key = "ops/collector/runs/2026-10-17/r.jsonl"
    gcs[key] = b'{"a": 1}\n'
    assert storage.save_run_record("2026-10-17", "r", b'{"a": 1}\n') == f"gs://test-bucket/{key}"
    assert gcs[key] == b'{"a": 1}\n'


def test_existing_different_run_record_is_never_replaced(gcs, monkeypatch, caplog):
    key = "ops/collector/runs/2026-10-17/r.jsonl"
    gcs[key] = b"other run\n"
    with pytest.raises(FileExistsError):
        storage.save_run_record("2026-10-17", "r", b"this run\n")
    assert gcs[key] == b"other run\n"

    # Through the CLI: a warning, and the run's own result
    def collision(*args):
        raise FileExistsError(key)

    monkeypatch.setattr(storage, "save_run_record", collision)
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None)
    assert run_main(monkeypatch, "--ts", TS) == 0
    assert "could not store the record of run" in caplog.text


def test_sigterm_keeps_exit_143_and_stores_the_record(gcs, monkeypatch, gkg_zip):
    def terminated(ts, client):
        if ts == "20261017181500":
            os.kill(os.getpid(), signal.SIGTERM)
        return gkg_zip

    monkeypatch.setattr(gdelt, "fetch_gkg", terminated)
    assert run_main(monkeypatch, "--backfill", START, END) == 143
    [lines] = run_objects(gcs).values()
    *attempts, summary = lines
    assert [(r["status"], r.get("error")) for r in attempts] == [("ok", None), ("error", "interrupted")]
    assert (summary["exit_code"], summary["abort_reason"]) == (143, "SIGTERM received")
    assert summary["counts"] == {"ok": 1, "error": 1}
    assert not storage.clean_exists("20261017181500") and not storage.clean_exists(END)


def test_local_mode_never_uploads_a_run_record(monkeypatch, fetch):
    no_gcs(monkeypatch)
    monkeypatch.setattr(storage, "save_run_record", lambda *a: pytest.fail("local mode uploaded a run record"))
    assert run_main(monkeypatch, "--backfill", START, END) == 0
    assert local_lines()[-1]["storage_backend"] == "local"
