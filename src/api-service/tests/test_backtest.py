"""The walk-forward backtest of the rates on the measures page (scripts/backtest.py, v2/backtest.py,
GET /v2/track-record/backtest; docs/evaluation/README.md): a forecast rests on nothing later than its own day, it is
shown as the app shows it, the scores are what they say, and the file is served as the page reads it."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_links import doc, measure, record

from trade_risk_api import config
from trade_risk_api.api import create_app
from trade_risk_api.v2 import backtest, forecast

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "backtest.py"
spec = importlib.util.spec_from_file_location("backtest_script", SCRIPT)
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

client = TestClient(create_app())
MONDAY = datetime(2025, 1, 6, 12, tzinfo=UTC)          # the first Monday the history counts from (base_rates.SINCE)


def iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def case(i: int, opened: int, decided: int, order: int | None) -> dict:
    """An antidumping case: opened, decided by Commerce and, unless `order` is None, in force, each so many weeks
    after the first Monday (on a Tuesday). The order's day is known only once it is published."""
    at = [iso(MONDAY + timedelta(weeks=w, days=1)) if w is not None else None for w in (opened, decided, order)]
    timeline = [doc(at[0], f"Widgets {i}: Initiation of Less-Than-Fair-Value Investigation", "proposal", ["CN"]),
                doc(at[1], f"Widgets {i}: Final Affirmative Determination of Sales at Less Than Fair Value", "passed", ["CN"])]
    if order is not None:
        timeline.append(doc(at[2], f"Widgets {i}: Antidumping Duty Order", "in_force", ["CN"]))
    return measure(f"adcvd-a-570-{900 + i}", "adcvd", f"Widgets {i} from China (antidumping duty)", timeline,
                   countries=["CN"], passed_at=at[1], effective_at=at[2], product=f"Widgets {i}",
                   schedule=[{"known_at": at[2], "effective_at": at[2]}] if order is not None else [])


def cases(n: int = 14, no_order: int | None = None) -> list[dict]:
    """`n` cases, one opened every two weeks, each decided 6 weeks after it opened and in force 5 weeks after that;
    the order of case `no_order` never comes."""
    return [case(i, 2 * i, 2 * i + 6, None if i == no_order else 2 * i + 11) for i in range(n)]


def rows_of(ms: list[dict], as_of: str = "2026-03-02T00:00:00+00:00") -> list[dict]:
    return S.forecasts(S.B.q2_history(record(*ms, as_of=as_of)))


# --- the forecasts --------------------------------------------------------------------------------------------------

def test_a_forecast_rests_on_nothing_later_than_its_own_day():
    """The same history with one thing changed: the order of case 5 never comes. Every forecast made before that
    could be known is the same, to the last digit; later ones move."""
    full, cut = rows_of(cases()), rows_of(cases(no_order=5))
    # case 5's order came in week 21, so the first forecast it answers differently is the 8-week one of week 14, and
    # that answer is known 8 weeks and a week of grace later
    known = MONDAY + timedelta(weeks=14 + 9)

    def said(rows: list[dict], late: bool) -> dict:
        return {(r["measure_id"], r["at"], r["window"]): (r["p"], r["shown"], r["overall"]) for r in rows
                if (r["at"] >= known) == late and r["measure_id"] != "adcvd-a-570-905"}

    assert said(full, False) and said(full, False) == said(cut, False)
    assert said(full, True) and said(full, True) != said(cut, True)


def test_the_first_weeks_have_no_history_and_so_no_rate():
    rows = rows_of(cases())
    first = [r for r in rows if r["at"] < MONDAY + timedelta(weeks=9)]
    assert first and all(r["p"] is None and not r["shown"] and r["overall"] is None for r in first)


def test_a_rate_is_shown_only_where_the_cell_rests_on_enough_measures():
    rows = rows_of(cases(26), as_of="2026-09-07T00:00:00+00:00")
    assert any(r["shown"] for r in rows) and any(not r["shown"] and r["p"] is not None for r in rows)
    assert all(r["m"] >= forecast.Q2_ENOUGH for r in rows if r["shown"])
    assert all(r["m"] < forecast.Q2_ENOUGH for r in rows if not r["shown"] and r["p"] is not None)


def test_every_forecast_is_one_the_app_asks_and_the_record_settles():
    ms = cases()
    data = record(*ms, as_of="2026-03-02T00:00:00+00:00")
    rows = S.forecasts(S.B.q2_history(data))
    assert {r["window"] for r in rows} == set(forecast.WINDOWS["q2"])
    assert {r["stage"] for r in rows} == {"proposal", "passed"}            # never a measure already in force
    by = {m["measure_id"]: m for m in ms}
    for r in rows[:: max(1, len(rows) // 40)]:
        start = datetime.fromisoformat(by[r["measure_id"]]["effective_at"])
        assert r["y"] == int(start <= r["at"] + timedelta(days=r["window"]))
        assert r["official_date"] == 0.0 and r["never"] == 0.0             # an order's day is not known ahead


def test_a_wider_cell_is_priced_only_as_a_what_if():
    rates = forecast.BaseRates("t", {"q2|adcvd|passed|none|56": {"k": 3, "n": 4, "measures": 2},
                                     "q2|all|passed|none|56": {"k": 30, "n": 40, "measures": 12},
                                     "q2|all|passed|all|56": {"k": 30, "n": 40, "measures": 12},
                                     "q2|all|all|all|56": {"k": 30, "n": 400, "measures": 40}})
    chain = forecast.chain("q2", group="adcvd", stage="passed", sched="none", window=56)
    p, cell = S.widened(chain, rates)
    assert cell == "q2|all|passed|none|56" and p == pytest.approx(rates.estimate(chain[1:])[0])
    assert S.widened(chain, forecast.BaseRates("t", {})) is None


# --- the scores -----------------------------------------------------------------------------------------------------

def row(mid: str, p: float, y: int, **kw) -> dict:
    return {"measure_id": mid, "group": "adcvd", "stage": "passed", "sched": "none", "at": MONDAY, "window": 56, "y": y,
            "p": p, "shown": True, "m": 12, "official_date": 0.0, "never": 0.0, "overall": 0.25, "wider": p,
            "wider_cell": "q2|adcvd|passed|none|56"} | kw


def test_auc_is_the_chance_a_yes_was_given_more_than_a_no():
    assert S._auc([(0.9, 1), (0.1, 0)]) == 1.0 and S._auc([(0.1, 1), (0.9, 0)]) == 0.0
    assert S._auc([(0.5, 1), (0.5, 0)]) == 0.5 and S._auc([(0.5, 1)]) is None
    assert S._auc([(0.9, 1), (0.6, 0), (0.6, 1), (0.1, 0)]) == 0.875


def test_a_column_is_scored_over_forecasts_and_with_each_measure_counting_once():
    rows = [row("a", 0.8, 1), row("a", 0.8, 1), row("a", 0.8, 1), row("b", 0.8, 0)]
    c = S.column(rows, "p")
    assert c["brier"] == pytest.approx((3 * 0.04 + 0.64) / 4) and c["given"] == 4 and c["came_true"] == 3
    assert c["per_measure"]["brier"] == pytest.approx((0.04 + 0.64) / 2)            # one measure, three forecasts
    likely = next(b for b in c["bins"] if b["label"] == "Likely")
    assert (likely["scored"], likely["came_true"], likely["said"]) == (4, 3, 0.8)
    never = S.column(rows, "never")
    assert never["brier"] == 0.75 and never["auc"] == 0.5


def test_against_is_ours_minus_theirs_with_measures_resampled():
    rows = [row(f"m{i}", 0.9, 1) for i in range(8)] + [row(f"n{i}", 0.1, 0) for i in range(24)]
    a = S.against(rows, "overall")                     # one rate, 0.25, for everything
    assert a["forecasts"]["diff"] == pytest.approx(0.01 - (8 * 0.5625 + 24 * 0.0625) / 32, abs=1e-4)
    assert a["forecasts"]["high"] < 0 and a["forecasts"]["better_share"] == 1.0 and a["per_measure"]["diff"] < 0
    assert a["skill"] == pytest.approx(1 - 0.01 / 0.1875, abs=1e-3)
    worse = S.against([row("a", 0.9, 0), row("b", 0.1, 1)], "overall")
    assert worse["forecasts"]["diff"] > 0 and worse["skill"] < 0


def test_the_file_counts_what_it_says():
    out, rows = S.build(record(*cases(26), as_of="2026-09-07T00:00:00+00:00"))
    assert out["enough"] == forecast.Q2_ENOUGH and out["mondays"] == len({r["at"] for r in rows})
    for w in out["windows"]:
        mine = [r for r in rows if r["window"] == w["window_days"]]
        assert w["forecasts"] == len(mine) == w["shown"]["forecasts"] + w["not_shown"]["forecasts"]
        assert w["came_true"] == sum(r["y"] for r in mine)
        f = w["shown"]["forecast"]
        assert sum(b["scored"] for b in f["bins"]) == w["shown"]["forecasts"] == f["given"]
        assert [b["name"] for b in w["shown"]["baselines"]] == list(S.COLUMNS)
        assert sum(p["forecasts"] for p in w["shown"]["by_period"]) == w["shown"]["forecasts"]
        assert w["what_if_wider"]["forecasts"] >= w["shown"]["forecasts"]
    early = out["early"]
    came = [m for m in out["measures"] if m["came_true"]]
    assert early["measures"] == len(out["measures"]) and early["came_into_force"] == len(came)
    assert early["likely"]["measures"] == sum(early["likely"][k] for k in ("in_window", "later", "not_in_force"))
    assert early["likely_before_start"] == early["lead_days"]["n"] <= early["came_into_force"]
    assert all(m["said_at"] and m["in_force_at"] for m in came)


def test_notice_is_the_days_a_measure_was_in_the_record_before_it_started():
    ms = [case(0, 0, 6, 11), case(1, 2, 8, None)]
    (n,) = S.notice(record(*ms, as_of="2026-03-02T00:00:00+00:00"))
    assert (n["group"], n["started"], n["n"], n["median"]) == ("adcvd", 1, 1, 77.0)
    assert n["ahead"] == {"7": 1, "30": 1, "60": 1} and n["no_notice"] == 0


# --- the file, served -----------------------------------------------------------------------------------------------

@pytest.fixture
def served(tmp_path, monkeypatch):
    out, _ = S.build(record(*cases(26), as_of="2026-09-07T00:00:00+00:00"))
    p = tmp_path / "backtest.json"
    p.write_text(json.dumps(out), encoding="utf-8")
    monkeypatch.setattr(config, "BACKTEST_PATH", p)
    backtest.FILE.reset()
    yield out
    backtest.FILE.reset()


def test_the_route_serves_the_scores_and_pages_the_measures(served):
    d = client.get("/v2/track-record/backtest", params={"limit": 5}).json()
    assert d["source"] == "seed" and d["version"] == served["version"] and d["total"] == len(served["measures"])
    assert len(d["measures"]) == 5 and d["groups"] == ["adcvd"]
    assert [w["window_days"] for w in d["windows"]] == [56, 84]
    assert all("what_if_wider" not in w and "forecast" in w["shown"] for w in d["windows"])
    starts = [m["in_force_at"] for m in d["measures"]]
    assert all(starts) and starts == sorted(starts, reverse=True)                 # the newest start first
    nxt = client.get("/v2/track-record/backtest", params={"limit": 5, "offset": 5}).json()
    assert {m["measure_id"] for m in nxt["measures"]}.isdisjoint(m["measure_id"] for m in d["measures"])
    not_yet = client.get("/v2/track-record/backtest", params={"came": "false", "limit": 100}).json()
    assert not_yet["total"] == sum(not m["came_true"] for m in served["measures"])
    assert client.get("/v2/track-record/backtest", params={"group": "s232"}).json()["total"] == 0
    assert client.get("/v2/track-record/backtest", params={"limit": 0}).status_code == 422


def test_no_file_is_said_not_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKTEST_PATH", tmp_path / "none.json")
    backtest.FILE.reset()
    try:
        d = client.get("/v2/track-record/backtest").json()
    finally:
        backtest.FILE.reset()
    assert d == {"source": "none", "windows": [], "measures": [], "total": 0, "limit": 12, "offset": 0}


def test_the_committed_file_was_counted_on_the_record_the_base_rates_were():
    """Both seeds are counted from one build of the official record: rebuild them together."""
    seed = config.SERVICE_DIR / "seed"
    back = json.loads((seed / "backtest.json").read_text(encoding="utf-8"))
    rates = json.loads((seed / "base_rates.json").read_text(encoding="utf-8"))
    assert back["record_built_at"] == rates["record_built_at"]
    assert back["enough"] == forecast.Q2_ENOUGH and [w["window_days"] for w in back["windows"]] == list(forecast.WINDOWS["q2"])
    shown = back["windows"][0]["shown"]
    assert shown["forecasts"] == sum(b["scored"] for b in shown["forecast"]["bins"]) > 1000
