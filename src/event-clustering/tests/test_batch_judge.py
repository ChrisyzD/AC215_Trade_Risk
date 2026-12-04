import json

import pytest

from trade_risk_event_clustering.batch_judge import BatchJudge, Task
from trade_risk_event_clustering.judge import BudgetStop, CacheMiss, Judge

OK = {"SAME", "DIFF"}


def task():
    return Task("t", "sys", {"type": "object"},
                lambda items, errs: "\n".join(x["id"] for x in items) + ("\nERR " + ";".join(errs) if errs else ""),
                "rows", "id", lambda r: None if r.get("v") in OK else "bad value v")


def mk(tmp_path, behaviour, budget=5.0, offline=False, out_tokens=5):
    calls = []

    def client(m, system, user, schema):
        calls.append(user)
        r = behaviour(user, len(calls))
        if isinstance(r, Exception):
            raise r
        return {"text": r if isinstance(r, str) else json.dumps(r), "input_tokens": 10, "output_tokens": out_tokens,
                "model_version": "f"}
    return Judge(tmp_path / "c", budget, None if offline else client), calls


def good(user, n):
    ids = [l for l in user.split("\n") if l.startswith("i")]
    return {"rows": [{"id": i, "v": "SAME"} for i in ids]}


def items(n):
    return [{"id": f"i{k}"} for k in range(n)]


def test_chunking_and_stats(tmp_path):
    j, calls = mk(tmp_path, good)
    b = BatchJudge(j, batch_size=4)
    r = b.run(task(), items(10))
    assert len(r.answers) == 10 and not r.unresolved
    s = b.stats
    assert (s["logical_batches"], s["requests"], s["api_requests"], s["cache_hits"], s["items_judged"]) == (3, 3, 3, 0, 10)
    assert s["input_tokens"] == 30 and s["usd"] > 0 and len(s["latency_ms"]) == 3


def test_cache_hits_and_offline_replay(tmp_path):
    j, _ = mk(tmp_path, good)
    BatchJudge(j, 5).run(task(), items(10))
    j2, calls = mk(tmp_path, good, offline=True)
    b = BatchJudge(j2, 5)
    assert len(b.run(task(), items(10)).answers) == 10 and b.stats["cache_hits"] == 2 and b.stats["api_requests"] == 0
    with pytest.raises(CacheMiss):
        b.run(task(), items(3))                               # not cached: offline never invents an answer


def test_missing_id_repaired_once(tmp_path):
    def beh(user, n):
        return {"rows": [{"id": "i0", "v": "SAME"}]} if n == 1 else good(user, n)
    j, calls = mk(tmp_path, beh)
    b = BatchJudge(j, 3)
    r = b.run(task(), items(3))
    assert len(r.answers) == 3 and b.stats["repairs"] == 1 and "missing ids: i1, i2" in calls[1]


def test_never_silent_difference(tmp_path):
    bad = lambda user, n: {"rows": [{"id": "i0", "v": "SAME"}, {"id": "i0", "v": "DIFF"}, {"id": "zz", "v": "SAME"},
                                    {"id": "i2", "v": "MAYBE"}]}
    j, _ = mk(tmp_path, bad)
    b = BatchJudge(j, 3)
    r = b.run(task(), items(3))
    assert r.answers == {} and set(r.unresolved) == {"i0", "i1", "i2"}       # duplicate dropped, unknown ignored, none -> DIFF
    assert "duplicate id i0" in r.unresolved["i0"] and "bad value" in r.unresolved["i2"] and b.stats["items_unresolved"] == 3


def test_partial_salvage_keeps_valid_rows(tmp_path):
    beh = lambda user, n: {"rows": [{"id": "i0", "v": "DIFF"}, {"id": "i1", "v": "NOPE"}]}
    j, _ = mk(tmp_path, beh)
    r = BatchJudge(j, 2).run(task(), items(2))
    assert r.answers["i0"]["v"] == "DIFF" and "i1" in r.unresolved


def test_non_json_answer_is_unresolved(tmp_path):
    j, _ = mk(tmp_path, lambda u, n: "not json")
    r = BatchJudge(j, 2).run(task(), items(2))
    assert set(r.unresolved) == {"i0", "i1"}


class Err(Exception):
    code = 400


def test_context_error_splits(tmp_path):
    def beh(user, n):
        return Err("input token count exceeds the maximum") if len([l for l in user.split("\n") if l.startswith("i")]) > 2 else good(user, n)
    j, _ = mk(tmp_path, beh)
    b = BatchJudge(j, 8)
    r = b.run(task(), items(8))
    assert len(r.answers) == 8 and b.stats["splits"] == 3 and b.stats["logical_batches"] == 1


def test_truncated_output_splits_and_size_one_gives_up(tmp_path):
    def beh(user, n):
        ids = [l for l in user.split("\n") if l.startswith("i")]
        return "{\"rows\": [" if len(ids) > 1 else good(user, n)
    j, _ = mk(tmp_path, beh, out_tokens=8192)
    b = BatchJudge(j, 4)
    assert len(b.run(task(), items(4)).answers) == 4 and b.stats["splits"] == 3
    j2, _ = mk(tmp_path / "x", lambda u, n: "{\"rows\": [", out_tokens=8192)
    r = BatchJudge(j2, 1).run(task(), items(1))
    assert r.unresolved == {"i0": "context or output limit"}


def test_budget_stop_propagates(tmp_path):
    j, _ = mk(tmp_path, good, budget=0.0)
    with pytest.raises(BudgetStop):
        BatchJudge(j, 3).run(task(), items(3))


def test_duplicate_item_ids_rejected(tmp_path):
    j, _ = mk(tmp_path, good)
    with pytest.raises(ValueError):
        BatchJudge(j, 3).run(task(), [{"id": "a"}, {"id": "a"}])


def test_rows_carry_request_scope(tmp_path):
    j, _ = mk(tmp_path, good)
    r = BatchJudge(j, 2).run(task(), items(5))
    req = [r.answers[f"i{k}"]["_request"] for k in range(5)]
    assert req[0] == req[1] != req[2] == req[3] != req[4] and len(set(req)) == 3


def test_parallel_workers_give_the_same_result_and_stats(tmp_path):
    import time

    def slow(user, n):
        time.sleep(0.01 * (hash(user) % 5))                       # requests finish in a different order than they started
        return good(user, n)
    out = []
    for w in (1, 4):
        j, _ = mk(tmp_path / str(w), slow)
        b = BatchJudge(j, 2, workers=w)
        r = b.run(task(), items(9))
        out.append((r.answers, {k: v for k, v in b.stats.items() if k != "latency_ms"}))
        assert len(b.stats["latency_ms"]) == 5
    assert out[0] == out[1]


def test_parallel_budget_waits_for_requests_in_flight(tmp_path):
    import threading
    import time
    live, peak, mu = [0], [0], threading.Lock()

    def slow(user, n):
        with mu:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.03)
        with mu:
            live[0] -= 1
        return good(user, n)
    j, _ = mk(tmp_path, slow, budget=0.2)       # worst case of one request is ~0.123: two never fit together, but one at a time does
    r = BatchJudge(j, 1, workers=4).run(task(), items(6))
    assert len(r.answers) == 6 and peak[0] == 1 and j.reserved == 0 and j.stats["usd"] < 0.2


def test_budget_stop_when_settled_spend_leaves_no_room(tmp_path):
    j, _ = mk(tmp_path, good, budget=0.1)       # below the worst case of a single request
    with pytest.raises(BudgetStop):
        BatchJudge(j, 1, workers=4).run(task(), items(3))


class Auth(Exception):
    code = 401


def test_parallel_error_propagates_and_stops_new_requests(tmp_path):
    import time

    def boom(user, n):
        time.sleep(0.02)
        return Auth("provider rejected the request") if n == 2 else good(user, n)
    j, calls = mk(tmp_path, boom)
    with pytest.raises(Auth):
        BatchJudge(j, 1, workers=2).run(task(), items(30))
    assert len(calls) < 30
