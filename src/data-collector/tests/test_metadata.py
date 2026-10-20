import contextlib
import logging
import os
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from trade_risk_collector import cli, config, gdelt, metadata, storage

TS = "20261016170000"
SCHEMA = Path(__file__).parents[1] / "sql" / "schema.sql"
PRODUCTION = SCHEMA.with_name("production.sql")
GRANTS = SCHEMA.with_name("grants.sql")


@pytest.mark.parametrize("status, has_raw, expected", [
    ("ok", True, "complete"),
    ("skipped", False, "complete"),
    ("missing", False, "unavailable"),
    ("error", True, "incomplete"),
    ("error", False, "failed"),
])
def test_batch_status(status, has_raw, expected):
    assert metadata.batch_status(status, has_raw) == expected


@pytest.fixture
def fetch(monkeypatch, gkg_zip):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: gkg_zip)


def run_main(monkeypatch, *argv) -> None:
    monkeypatch.setattr(sys, "argv", ["collect", *argv])
    cli.main()


# --- Database down: ingestion goes on, one warning, no retry storm ------------

def test_connection_failure_does_not_stop_ingestion(monkeypatch, fetch, caplog):
    caplog.set_level(logging.INFO)
    calls = []

    def refused(*args, **kwargs):
        calls.append(args)
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://collector@127.0.0.1:1/none")
    monkeypatch.setattr(config, "DEV_DATABASE", True)
    monkeypatch.setattr(psycopg, "connect", refused)
    run_main(monkeypatch, "--backfill", "20261017180000", "20261017183000")  # exit 0
    assert all(storage.clean_exists(ts) for ts in cli.backfill_range("20261017180000", "20261017183000"))
    assert len(calls) == 1
    assert len([r for r in caplog.records if "metadata database unavailable" in r.message]) == 1
    assert len([r for r in caplog.records if r.message.startswith("run {")]) == 3  # still logged
    assert not config.RUNS_LOG.exists()  # no JSONL when a database is configured


def test_real_connection_failure_never_logs_the_password(monkeypatch, fetch, caplog):
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://collector:s3cret-pw@127.0.0.1:1/none")
    assert cli.collect(TS, None) == "ok"
    assert "metadata database unavailable" in caplog.text and "s3cret-pw" not in caplog.text


def test_local_disk_with_database_is_refused_before_any_work(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("must not run")

    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://collector@prod/db")
    monkeypatch.setattr(gdelt, "latest_ts", unexpected)
    monkeypatch.setattr(gdelt, "fetch_gkg", unexpected)
    monkeypatch.setattr(psycopg, "connect", unexpected)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--ts", TS)
    assert e.value.code == 2
    assert not storage.clean_exists(TS) and not config.RUNS_LOG.exists()


@pytest.mark.parametrize("setup", ["gcs", "dev database"])
def test_gcs_or_dev_database_may_record(monkeypatch, request, fetch, setup):
    if setup == "gcs":
        request.getfixturevalue("gcs")
    else:
        monkeypatch.setattr(config, "DEV_DATABASE", True)
    connects = []

    def refused(*args, **kwargs):
        connects.append(args)
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://collector@127.0.0.1:1/none")
    monkeypatch.setattr(psycopg, "connect", refused)
    run_main(monkeypatch, "--ts", TS)  # exit 0
    assert storage.clean_exists(TS) and len(connects) == 1


def test_write_failure_does_not_stop_ingestion(monkeypatch, fetch, caplog):
    class BrokenConn:
        closed = False

        def execute(self, query, params=None):
            if "INSERT" in query:
                raise psycopg.errors.QueryCanceled("statement timeout")

        def transaction(self):
            return contextlib.nullcontext()

        def close(self):
            self.closed = True

    conn = BrokenConn()
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://collector@db/none")
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: conn)
    assert cli.collect(TS, None) == "ok"
    assert cli.collect("20261016171500", None) == "ok"
    assert storage.clean_exists(TS) and storage.clean_exists("20261016171500")
    assert conn.closed
    assert len([r for r in caplog.records if r.levelno == logging.WARNING and "metadata" in r.message]) == 1


# --- Local PostgreSQL (COLLECTOR_TEST_DATABASE_URL) ----------------------------

def require_local_server(admin) -> None:
    """Fail closed unless the server is a local PostgreSQL (e.g. docker compose) where this role may create databases."""
    if admin.info.host not in ("localhost", "127.0.0.1", "::1"):
        pytest.fail(f"COLLECTOR_TEST_DATABASE_URL must use a loopback host, not {admin.info.host!r}")
    if admin.execute("SELECT 1 FROM pg_roles WHERE rolname = 'cloudsqlsuperuser'").fetchone():
        pytest.fail("COLLECTOR_TEST_DATABASE_URL reaches Cloud SQL (e.g. through the Auth Proxy); use local PostgreSQL")
    if not admin.execute("SELECT rolsuper OR rolcreatedb FROM pg_roles WHERE rolname = current_user").fetchone()[0]:
        pytest.fail("the COLLECTOR_TEST_DATABASE_URL role cannot create databases")


@pytest.fixture
def pg(monkeypatch):
    """A throwaway database per test, created and dropped here: no existing database or schema is ever modified."""
    admin_url = os.environ.get("COLLECTOR_TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("set COLLECTOR_TEST_DATABASE_URL to run against PostgreSQL")
    dbname = f"collector_test_{uuid.uuid4().hex[:12]}"
    name = sql.Identifier(dbname)
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as admin:
        require_local_server(admin)
        admin.execute(sql.SQL("CREATE DATABASE {}").format(name))
        try:
            url = make_conninfo(admin_url, dbname=dbname)
            with psycopg.connect(url, autocommit=True) as conn:
                conn.execute(SCHEMA.read_text())
                conn.execute(SCHEMA.read_text())  # idempotent
                monkeypatch.setattr(config, "DATABASE_URL", url)
                monkeypatch.setattr(config, "DEV_DATABASE", True)
                yield conn
        finally:
            metadata.start_run("ts")  # close the collector's connection to it
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(name))


@pytest.mark.parametrize("host, rows, reason", [
    ("10.20.0.3", [], "loopback host"),
    ("localhost", [(1,)], "Cloud SQL"),                      # cloudsqlsuperuser exists
    ("127.0.0.1", [None, (False,)], "cannot create databases"),
])
def test_unverified_test_server_fails_closed(host, rows, reason):
    class FakeAdmin:
        info = SimpleNamespace(host=host)

        def execute(self, query):
            return self

        def fetchone(self):
            return rows.pop(0)

    with pytest.raises(pytest.fail.Exception, match=reason):
        require_local_server(FakeAdmin())


def completed(b: dict) -> dict:
    """The fields a complete batch keeps across later skipped / missing / error attempts."""
    keys = ("status", "completed_at", "raw_uri", "clean_uri", "raw_size_bytes", "clean_size_bytes", "article_count")
    return {k: b[k] for k in keys}


def utc(ts: str) -> datetime:
    return datetime.strptime(ts, config.TS_FORMAT).replace(tzinfo=timezone.utc)


def attempts(pg) -> list[tuple]:
    return pg.execute("SELECT to_char(batch_ts AT TIME ZONE 'UTC', 'YYYYMMDDHH24MISS'), status, error_message, mode,"
                      " run_id::text FROM ops.collector_runs ORDER BY finished_at").fetchall()


def batch(pg, ts=TS) -> dict:
    cur = pg.cursor(row_factory=psycopg.rows.dict_row)
    return cur.execute("SELECT * FROM ops.collector_batches WHERE batch_ts = %s", [utc(ts)]).fetchone()


def test_schema(pg):
    tables = pg.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'ops'"
                        " ORDER BY 1").fetchall()
    assert tables == [("collector_batches",), ("collector_runs",)]


@pytest.mark.parametrize("backend", ["local", "gcs"])
def test_ok_attempt_and_batch(pg, request, backend, fetch, gkg_zip):
    if backend == "gcs":
        request.getfixturevalue("gcs")
    assert cli.collect(TS, None) == "ok"
    [(ts, status, error, mode, run_id)] = attempts(pg)
    assert (ts, status, error, mode, run_id) == (TS, "ok", None, "ts", metadata.run_id)
    b = batch(pg)
    assert b["status"] == "complete" and b["completed_at"] is not None
    assert (b["raw_uri"], b["clean_uri"]) == (storage.raw_uri(TS), storage.clean_uri(TS))
    assert b["raw_uri"].startswith("gs://" if backend == "gcs" else "/")
    assert (b["raw_size_bytes"], b["article_count"]) == (len(gkg_zip), 1) and b["clean_size_bytes"] > 0


def test_attempts_of_one_run_share_run_id(pg, monkeypatch, fetch):
    run_main(monkeypatch, "--backfill", "20261017180000", "20261017183000")
    rows = attempts(pg)
    assert [r[1] for r in rows] == ["ok"] * 3
    assert len({r[4] for r in rows}) == 1 and {r[3] for r in rows} == {"backfill"}
    assert pg.execute("SELECT count(*) FROM ops.collector_batches WHERE status = 'complete'").fetchone() == (3,)


def test_missing_ok_skipped_transitions(pg, monkeypatch, gkg_zip):
    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: None)
    assert cli.collect(TS, None) == "missing"
    assert batch(pg)["status"] == "unavailable"
    assert cli.collect(TS, None) == "missing"

    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: gkg_zip)
    assert cli.collect(TS, None) == "ok"
    done = batch(pg)
    assert done["status"] == "complete"

    metadata.start_run("ts")  # the next run
    assert cli.collect(TS, None) == "skipped"
    assert completed(batch(pg)) == completed(done)  # a skipped attempt keeps the completed batch data
    assert batch(pg)["last_attempted_at"] > done["last_attempted_at"]
    assert str(batch(pg)["last_run_id"]) == metadata.run_id
    assert [r[1] for r in attempts(pg)] == ["missing", "missing", "ok", "skipped"]


def test_complete_batch_is_never_downgraded(pg, monkeypatch, fetch):
    assert cli.collect(TS, None) == "ok"
    done = batch(pg)
    now = metadata.now()
    for status in ("missing", "error"):  # e.g. a later attempt that raced a concurrent successful one
        metadata.start_run("ts")
        metadata.record_attempt({"ts": TS, "lookback": 0, "status": status, "started_at": now, "finished_at": now})
    assert completed(batch(pg)) == completed(done)
    assert (batch(pg)["last_attempted_at"], str(batch(pg)["last_run_id"])) == (now, metadata.run_id)
    assert [r[1] for r in attempts(pg)] == ["ok", "missing", "error"]


def test_out_of_order_attempts_keep_the_latest(pg):
    """Overlapping runs: an older attempt that commits last does not overwrite the newer attempt's state."""
    t0 = metadata.now()
    newer = {"ts": TS, "lookback": 0, "status": "missing", "started_at": t0, "finished_at": t0}
    older = newer | {"status": "error", "started_at": t0 - timedelta(minutes=1), "finished_at": t0 - timedelta(seconds=50)}
    metadata.record_attempt(newer)
    newer_run = metadata.run_id
    metadata.start_run("ts")
    metadata.record_attempt(older)
    b = batch(pg)
    assert (b["status"], b["last_attempted_at"], str(b["last_run_id"])) == ("unavailable", t0, newer_run)

    metadata.start_run("ts")  # an older ok still completes the batch, keeping the newer attempt time
    metadata.record_attempt(older | {"status": "ok", "clean_uri": "c"})
    b = batch(pg)
    assert (b["status"], b["last_attempted_at"], b["completed_at"]) == ("complete", t0, older["finished_at"])


def test_error_with_and_without_raw(pg, monkeypatch, gkg_zip):
    def broken(data, ts):
        raise RuntimeError("parse failed")

    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: b"not a zip")
    with pytest.raises(ValueError):
        cli.collect(TS, None)
    assert batch(pg)["status"] == "failed" and batch(pg)["raw_uri"] is None

    monkeypatch.setattr(gdelt, "fetch_gkg", lambda ts, client: gkg_zip)
    monkeypatch.setattr(cli.parse, "parse_gkg", broken)
    with pytest.raises(RuntimeError):
        cli.collect(TS, None)
    b = batch(pg)
    assert b["status"] == "incomplete" and b["raw_uri"] == storage.raw_uri(TS) and b["completed_at"] is None
    assert attempts(pg)[-1][2] == "RuntimeError('parse failed')"


def test_skipped_untracked_batch_becomes_complete(pg):
    storage.save_clean(TS, pd.DataFrame({"batch_ts": [TS]}))  # collected before metadata tracking existed
    assert cli.collect(TS, None) == "skipped"
    b = batch(pg)
    assert b["status"] == "complete" and b["completed_at"] is None and b["clean_uri"] == storage.clean_uri(TS)


def test_interrupted_attempt_leaves_batch_incomplete(pg, monkeypatch, fetch):
    def interrupted(data, ts):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.parse, "parse_gkg", interrupted)
    with pytest.raises(KeyboardInterrupt):
        cli.collect(TS, None)
    assert attempts(pg)[-1][1:3] == ("error", "interrupted")
    assert batch(pg)["status"] == "incomplete"


def test_failed_write_rolls_back_both_tables(pg, fetch, caplog):
    assert cli.collect(TS, None) == "ok"
    before = batch(pg)
    # finished_at < started_at violates a CHECK on collector_runs: the insert fails after the batch upsert
    now = metadata.now()
    metadata.record_attempt({"ts": TS, "lookback": 0, "status": "ok", "started_at": now,
                             "finished_at": now - timedelta(seconds=1), "n_articles": 99})
    assert batch(pg) == before  # the upsert was rolled back with the failed insert
    assert len(attempts(pg)) == 1
    assert any("metadata database unavailable" in r.message for r in caplog.records)


def test_concurrent_attempt_waits_and_never_downgrades(pg):
    """Another run's ok holds the batch row; this run's missing upsert waits for it, then leaves it complete."""
    now = metadata.now()
    missing = {"ts": TS, "lookback": 0, "status": "missing", "started_at": now, "finished_at": now}
    with psycopg.connect(config.DATABASE_URL, autocommit=True) as other:
        with other.transaction():
            other.execute("INSERT INTO ops.collector_batches (batch_ts, status, clean_uri) VALUES (%s, 'complete', 'c')",
                          [utc(TS)])
            writer = threading.Thread(target=metadata.record_attempt, args=(missing,))
            writer.start()
            writer.join(0.5)
            assert writer.is_alive()  # blocked on the uncommitted row
        writer.join(5)
    assert not writer.is_alive()
    assert batch(pg)["status"] == "complete"
    assert [r[1] for r in attempts(pg)] == ["missing"]


@pytest.mark.parametrize("bucket, stored", [(None, False), ("other-bucket", False), ("trade-risk-data", True)])
def test_production_constraint_only_accepts_the_production_bucket(pg, request, monkeypatch, fetch, bucket, stored):
    pg.execute(PRODUCTION.read_text())
    pg.execute(PRODUCTION.read_text())  # idempotent
    if bucket:
        request.getfixturevalue("gcs")
        monkeypatch.setattr(config, "GCS_BUCKET", bucket)
    assert cli.collect(TS, None) == "ok"  # ingestion is unaffected either way
    assert (batch(pg) is not None) == stored
    assert len(attempts(pg)) == int(stored)  # a rejected batch rolls back its attempt too


def test_least_privilege_login(pg, monkeypatch, fetch):
    """A login that only joins collector_writer (sql/grants.sql) can record attempts and nothing more."""
    pg.execute(GRANTS.read_text())
    pg.execute(GRANTS.read_text())  # idempotent
    login, password = f"collector_test_login_{uuid.uuid4().hex[:8]}", uuid.uuid4().hex
    pg.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE collector_writer")
               .format(sql.Identifier(login), sql.Literal(password)))
    try:
        url = make_conninfo(config.DATABASE_URL, user=login, password=password)
        monkeypatch.setattr(config, "DATABASE_URL", url)
        assert cli.collect(TS, None) == "ok"
        metadata.start_run("ts")
        assert cli.collect(TS, None) == "skipped"
        assert [r[1] for r in attempts(pg)] == ["ok", "skipped"] and batch(pg)["status"] == "complete"
        with psycopg.connect(url, autocommit=True) as conn:
            for query in ("DELETE FROM ops.collector_runs WHERE false", "TRUNCATE ops.collector_batches",
                          "SELECT 1 FROM ops.collector_runs", "CREATE TABLE ops.probe ()", "CREATE TEMP TABLE probe ()"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(query)
        roles = pg.execute("SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid"
                           " WHERE m.member = %s::regrole", [login]).fetchall()
        assert roles == [("collector_writer",)]
    finally:
        metadata.start_run("ts")  # close the collector's connection before dropping its role
        pg.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(login)))
