"""Verify runs as jobs (v2/verify_runs.py, v2/verify_routes.py): what starts a run and what refuses one, where the
report comes from, what is stored, and the routes. A scripted model, a stand-in fetch, runs done inline."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from test_agent_loop import Script, turn
from test_verify import DATA, OK, WHEY_NEWS

from trade_risk_api import config
from trade_risk_api.agent import fetch
from trade_risk_api.api import create_app
from trade_risk_api.v2 import verify_routes, verify_runs
from trade_risk_api.v2.verify_runs import Refused, Runner

TEXT = ("WASHINGTON, Sept 25 - The president signed a proclamation under Section 338 putting a 50% tariff on Canadian "
        "whey, in force from 19 August, the White House said.")
READING = {"about": "us_measure", "summary": "A Section 338 proclamation puts a 50% tariff on Canadian whey.",
           "affected": ["CA"], "instrument": "import_barrier", "legal_basis": "Section 338", "products": "whey",
           "stage": "passed"}
ANSWER = {"verdict": "official", "reason": "It names the Section 338 duties on whey.", "measures": [{
    "id": "s338-whey", "evidence": "under Section 338 putting a 50% tariff on Canadian whey", "rate_percent": 50,
    "rate_quote": "a 50% tariff on Canadian whey"}]}


def chats(calls: list | None = None):
    """A chat maker with a fresh script per run: read the report, then answer (a feed report: answer at once)."""
    def make(system, tools):
        if calls is not None:
            calls.append([t.name for t in tools])
        if tools[0].name == "find_candidates":
            return Script([turn(("find_candidates", READING), usd=0.02), turn(("finish", ANSWER), usd=0.01)])
        return Script([turn(("finish", OK), usd=0.01)])
    return make


def page(url: str) -> fetch.Page:
    if "paywall" in url:
        raise fetch.FetchError("too_short", "12 characters")
    return fetch.Page(url=url, title="Whey tariff signed", text=TEXT, source="daily.example",
                      published=datetime(2026, 9, 25, 14, 5, tzinfo=UTC), bytes=2000)


def runner(tmp_path, **kw) -> Runner:
    kw.setdefault("chat", chats())
    return Runner(tmp_path, record=lambda: DATA, fetcher=page, inline=True, **kw)


def test_a_pasted_text_is_checked_and_the_run_is_stored(tmp_path):
    r = runner(tmp_path)
    run, reused = r.start(text=TEXT, title="Whey tariff signed")
    assert (run["status"], reused, run["error"]) == ("done", False, None)
    assert run["result"]["verdict"] == "official" and run["result"]["report"]["origin"] == "text"
    assert [s["label"] for s in run["steps"]] == ["Read the report", "Gave the answer"]
    assert run["started_at"] and run["finished_at"] and len(run["id"]) == 12
    assert r.get(run["id"]) == run and r.get("../../etc/passwd") is None and r.get("0" * 12) is None
    stored = (tmp_path / "runs" / f"{run['id']}.json").read_text()
    assert json.loads(stored)["input"] == {"kind": "text", "title": "Whey tariff signed", "chars": len(TEXT)}
    body = TEXT.split(".")[0][-40:]                                     # a stretch of the text beyond any title
    assert body not in stored and all(body not in f.read_text() for f in tmp_path.rglob("*") if f.is_file())
    assert r._texts == {}                                               # nor held once the run has read it
    day = r.ledger.day()
    assert (day["runs"], day["calls"], day["usd"]) == (1, 2, 0.03)
    shown = verify_runs.public(run | {"input": {"kind": "text", "text": "x" * 500, "title": ""}})
    assert "text" not in shown["input"] and "key" not in shown          # an older run's text is not served


def test_a_pasted_text_lost_before_its_run_reads_it_asks_for_it_again(tmp_path):
    r = runner(tmp_path)
    r.store.save({"id": "c" * 12, "status": "queued", "key": "k", "input": {"kind": "text", "title": "", "chars": 99},
                  "created_at": "2026-12-07T00:00:00+00:00", "started_at": None, "finished_at": None, "steps": [],
                  "result": None, "error": None})
    r._work("c" * 12)                                                   # as after a restart: the text was in memory
    run = r.get("c" * 12)
    assert run["status"] == "failed" and run["error"]["code"] == "text_gone"


def test_a_link_is_fetched_once_and_its_page_is_the_report(tmp_path):
    run, _ = runner(tmp_path).start(url="https://www.daily.example/whey?utm_source=x")
    rep = run["result"]["report"]
    assert (rep["origin"], rep["url"], rep["source"], rep["title"]) == (
        "link", "https://www.daily.example/whey?utm_source=x", "daily.example", "Whey tariff signed")
    assert rep["seen"].startswith("2026-09-25T14:05")
    assert [(s["tool"], s["label"]) for s in run["steps"]][0] == ("fetch", "Fetched the page")
    assert run["steps"][0]["detail"] == "daily.example: Whey tariff signed"


def test_a_page_that_cannot_be_read_fails_the_run_with_words_for_the_user(tmp_path):
    r = runner(tmp_path)
    run, _ = r.start(url="https://paywall.example/a")
    assert run["status"] == "failed" and run["error"]["code"] == "too_short"
    assert "JavaScript or a login" in run["error"]["message"] and "Paste the report's text" in run["error"]["message"]
    assert run["steps"][0]["ok"] is False and r.ledger.day()["usd"] == 0.0
    again, reused = r.start(url="https://paywall.example/a")           # a failed run is not an answer to reuse
    assert not reused and again["id"] != run["id"]


def test_a_report_of_our_feed_is_used_as_stored_by_its_id_or_its_link(tmp_path):
    calls: list = []
    feed = {"r7": WHEY_NEWS | {"url": "https://site7.com/7"}}

    def find(report_id, url):
        return next((x for x in feed.values() if x["id"] == report_id or
                     (url and verify_runs.normal_url(x["url"]) == url)), None)

    def no_fetch(url):
        raise AssertionError("a report of the feed is not fetched")

    r = Runner(tmp_path, find=find, record=lambda: DATA, chat=chats(calls), fetcher=no_fetch, inline=True)
    run, _ = r.start(report_id="r7")
    assert run["result"]["report"]["origin"] == "feed" and run["result"]["verdict"] == "official"
    assert "find_candidates" not in calls[0]                          # its reading is the stored one
    run2, _ = r.start(url="https://SITE7.com/7/?utm_campaign=x#top")
    assert run2["result"]["report"]["id"] == "r7" and run2["id"] != run["id"]
    gone, _ = r.start(report_id="r404")
    assert gone["status"] == "failed" and gone["error"]["code"] == "no_report"


def test_the_same_link_or_text_asked_again_gets_the_stored_run(tmp_path, monkeypatch):
    calls: list = []
    r = runner(tmp_path, chat=chats(calls))
    first, _ = r.start(text=TEXT)
    again, reused = r.start(text="  " + TEXT.upper() + "\n")            # case and spacing do not make it another text
    assert reused and again["id"] == first["id"] and len(calls) == 1
    forced, reused = r.start(text=TEXT, force=True)
    assert not reused and forced["id"] != first["id"] and len(calls) == 2
    monkeypatch.setattr(verify_runs, "_now", lambda: datetime.now(UTC) + timedelta(hours=config.VERIFY_REUSE_H + 1))
    later, reused = r.start(text=TEXT)
    assert not reused and len(calls) == 3
    assert verify_runs.normal_url("HTTPS://Example.com/a/?utm_source=x&id=3&fbclid=9#frag") == \
        "https://example.com/a?id=3"


def test_what_is_refused_before_anything_starts(tmp_path, monkeypatch):
    r = runner(tmp_path)
    for kw, code in (({}, "nothing"), ({"text": "too short"}, "too_short"), ({"text": "x" * 20_001}, "too_long"),
                     ({"url": "ftp://example.com/a"}, "not_url"), ({"url": "http://example.com:8080/"}, "not_url")):
        with pytest.raises(Refused) as e:
            r.start(**kw)
        assert e.value.code == code and e.value.status == 400 and e.value.message
    assert not (tmp_path / "runs").exists()
    with pytest.raises(Refused) as e:
        Runner(tmp_path, record=lambda: None, chat=chats(), inline=True).start(text=TEXT)
    assert (e.value.code, e.value.status) == ("no_record", 503)
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", None)
    with pytest.raises(Refused) as e:
        Runner(tmp_path, record=lambda: DATA, inline=True).start(text=TEXT)      # no chat given: Vertex AI or nothing
    assert (e.value.code, e.value.status) == ("no_model", 503)


def test_the_daily_cap_and_the_queue_refuse_new_runs(tmp_path, monkeypatch):
    r = runner(tmp_path)
    r.start(text=TEXT)
    monkeypatch.setattr(config, "VERIFY_DAY_RUNS", 1)
    with pytest.raises(Refused) as e:
        r.start(text=TEXT + " More.")
    assert (e.value.code, e.value.status) == ("day_cap", 429)
    assert r.start(text=TEXT)[1] is True                               # a stored answer costs nothing: still served
    assert r.status()["open"] is False and r.status()["today"]["runs"] == 1
    monkeypatch.setattr(config, "VERIFY_DAY_RUNS", 100)
    monkeypatch.setattr(config, "VERIFY_DAY_USD", 0.02)
    with pytest.raises(Refused, match="used up"):
        r.start(text=TEXT + " More.")
    monkeypatch.setattr(config, "VERIFY_DAY_USD", 3.0)
    r._active.update(str(i) for i in range(config.VERIFY_WORKERS + config.VERIFY_QUEUE))
    with pytest.raises(Refused) as e:
        r.start(text=TEXT + " More.")
    assert (e.value.code, e.value.status) == ("busy", 429)


def test_a_run_left_running_by_a_restart_is_failed_when_it_is_read(tmp_path):
    r = runner(tmp_path)
    old = (datetime.now(UTC) - timedelta(seconds=config.VERIFY_RUN_SECONDS + 300)).isoformat(timespec="seconds")
    r.store.save({"id": "a" * 12, "status": "running", "key": "k", "input": {"kind": "text", "text": TEXT},
                  "created_at": old, "started_at": old, "finished_at": None, "steps": [], "result": None,
                  "error": None})
    got = r.get("a" * 12)
    assert got["status"] == "failed" and got["error"]["code"] == "interrupted"
    fresh = datetime.now(UTC).isoformat(timespec="seconds")
    r.store.save({"id": "b" * 12, "status": "running", "key": "k", "input": {"kind": "text", "text": TEXT},
                  "created_at": fresh, "started_at": fresh, "finished_at": None, "steps": [], "result": None,
                  "error": None})
    assert r.get("b" * 12)["status"] == "running"


def test_two_processes_on_one_folder_share_the_runs_the_reuse_and_the_daily_cap(tmp_path, monkeypatch):
    """Two API pods on one Cloud Storage bucket: a run started on one is read, and reused, on the other; the day's cap
    counts the runs of both; and no file is appended to, so no pod writes over another's lines."""
    a, b = runner(tmp_path), runner(tmp_path)
    run, _ = a.start(text=TEXT)
    assert b.get(run["id"]) == run
    again, reused = b.start(text="  " + TEXT + "\n")
    assert reused and again["id"] == run["id"]
    other, reused = b.start(url="https://www.daily.example/whey")
    assert not reused and other["status"] == "done"
    assert a.status()["today"]["runs"] == 2 == b.status()["today"]["runs"]
    monkeypatch.setattr(config, "VERIFY_DAY_RUNS", 2)
    with pytest.raises(Refused) as e:
        a.start(text=TEXT + " More.")
    assert e.value.code == "day_cap"
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    assert {f"ledger/{day}/{run['id']}.json", f"ledger/{day}/{other['id']}.json",
            f"runs/{run['id']}.json", f"runs/{other['id']}.json"} <= set(files)
    assert sum(f.startswith("keys/") for f in files) == 2 and not any(f.endswith((".jsonl", ".tmp")) for f in files)
    # a run whose pod was replaced mid-way is failed by the pod that reads it, once its time is well past
    old = (datetime.now(UTC) - timedelta(seconds=config.VERIFY_RUN_SECONDS + 300)).isoformat(timespec="seconds")
    left = a.store.load(run["id"]) | {"id": "d" * 12, "status": "running", "started_at": old, "result": None}
    a.store.save(left)
    a._active.add("d" * 12)                                             # pod a still holds it, as far as a knows
    assert a.get("d" * 12)["status"] == "running" and b.get("d" * 12)["error"]["code"] == "interrupted"


def test_a_bug_in_a_run_fails_it_without_words_from_the_exception(tmp_path):
    def broken(system, tools):
        raise RuntimeError("secret detail")

    run, _ = runner(tmp_path, chat=broken).start(text=TEXT)
    assert run["status"] == "failed" and run["error"] == {"code": "error", "message": "The check failed. Try again."}
    assert "secret detail" not in json.dumps(verify_runs.public(run))


# --- the routes -------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(verify_routes, "RUNNER", runner(tmp_path))
    return TestClient(create_app())


def test_the_routes_start_a_run_and_serve_it(client):
    st = client.get("/v2/verify").json()
    assert st["available"] is True and st["today"]["limit_runs"] == config.VERIFY_DAY_RUNS and st["text_min"] == 80
    resp = client.post("/v2/verify", json={"text": TEXT})
    assert resp.status_code == 202
    body = resp.json()
    assert body["reused"] is False and body["run"]["status"] == "done" and "key" not in body["run"]
    got = client.get(f"/v2/verify/{body['run']['id']}").json()
    assert got["result"]["verdict"] == "official" and got["result"]["measures"][0]["measure_id"] == "s338-whey"
    assert client.post("/v2/verify", json={"text": TEXT}).json()["reused"] is True
    assert client.get("/v2/verify/" + "f" * 12).status_code == 404
    assert client.get("/v2/verify/not-an-id").json()["detail"]["code"] == "no_run"


def test_a_refusal_is_an_http_error_with_a_code_and_a_sentence(client, monkeypatch):
    for body, status, code in (({}, 400, "nothing"), ({"url": "file:///etc/passwd"}, 400, "not_url"),
                               ({"text": "short"}, 400, "too_short"), ({"text": "x" * 20_001}, 400, "too_long")):
        resp = client.post("/v2/verify", json=body)
        assert resp.status_code == status and resp.json()["detail"]["code"] == code
        assert resp.json()["detail"]["message"]
    monkeypatch.setattr(config, "VERIFY_DAY_RUNS", 0)
    resp = client.post("/v2/verify", json={"text": TEXT})
    assert resp.status_code == 429 and resp.json()["detail"]["code"] == "day_cap"
    assert client.post("/v2/verify", json={"url": "x" * 5000}).status_code == 422


# --- the command line (scripts/verify.py) -----------------------------------------------------------------------------

def _cli():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("verify_cli", Path(__file__).parents[1] / "scripts" / "verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_command_line_prints_the_answer_as_text(tmp_path, monkeypatch, capsys):
    cli = _cli()
    monkeypatch.setattr(cli.verify_runs, "Runner", lambda inline: runner(tmp_path))
    src = tmp_path / "report.txt"
    src.write_text(TEXT, encoding="utf-8")
    assert cli.main(["--text", str(src), "--title", "Whey tariff signed"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("OFFICIAL: An official document stands behind this report.")
    assert "The report   Whey tariff signed" in out and "[s338-whey]" in out
    assert 'tied by    "under Section 338 putting a 50% tariff on Canadian whey"' in out
    assert 'rate       report: 50% "a 50% tariff on Canadian whey"' in out and "-> agrees" in out
    assert "1. Read the report" in out and "2 model calls" in out
    assert "Read by a model. Check the document before acting." in out and "Today: 1 of" in out
    assert cli.main(["--text", str(src), "--title", "Whey tariff signed"]) == 0          # asked again: the stored answer
    assert capsys.readouterr().out.startswith("(a stored answer from ")


def test_the_command_line_says_why_nothing_was_checked(tmp_path, monkeypatch, capsys):
    cli = _cli()
    monkeypatch.setattr(cli.verify_runs, "Runner", lambda inline: runner(tmp_path))
    assert cli.main(["http://10.0.0.8/admin"]) == 2
    assert "Refused (private_address)" in capsys.readouterr().err
    assert cli.main(["https://paywall.example/a"]) == 1
    assert capsys.readouterr().out.startswith("The check did not run: ")
