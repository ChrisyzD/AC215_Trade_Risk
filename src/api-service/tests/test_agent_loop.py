"""The agent loop with a scripted model: no network. What the loop promises: tools are run and answered in order, a
tool's mistake goes back to the model, a bug in a tool does not end the run, a refused final answer continues the
run, and each limit stops it with its own word."""

import json

from trade_risk_api.agent import ledger, loop
from trade_risk_api.agent.loop import Call, Limits, Tool, ToolError, Turn, Usage


class Script:
    """A Chat that plays back turns and remembers what it was sent."""

    def __init__(self, turns: list[Turn]) -> None:
        self.turns = list(turns)
        self.sent: list = []

    def send(self, message, note=None) -> Turn:
        self.sent.append((message, note))
        if not self.turns:
            raise AssertionError("the script has no more turns")
        return self.turns.pop(0)


def turn(*calls: tuple[str, dict], usd: float = 0.01) -> Turn:
    return Turn(calls=[Call(name=n, args=a, id=f"c{i}") for i, (n, a) in enumerate(calls)],
                usage=Usage(calls=1, prompt=100, output=10, usd=usd), model="scripted-1")


def tools(seen: list | None = None, accept=lambda a: True) -> list[Tool]:
    def look(a: dict) -> dict:
        if seen is not None:
            seen.append(a)
        if a.get("id") == "missing":
            raise ToolError("No such id.")
        if a.get("id") == "bug":
            raise KeyError("boom")
        return {"found": a.get("id")}

    def finish(a: dict) -> dict:
        return {"accepted": True, "answer": a} if accept(a) else {"accepted": False, "problems": ["quote not found"]}

    obj = {"type": "object", "properties": {"id": {"type": "string"}}}
    return [Tool("look", "Look one thing up.", obj, look), Tool("finish", "Give the answer.", obj, finish, final=True)]


def test_tools_are_run_and_the_final_answer_ends_the_run():
    seen: list = []
    chat = Script([turn(("look", {"id": "a"}), ("look", {"id": "b"})), turn(("finish", {"id": "a"}))])
    run = loop.run(chat, tools(seen), "the task")
    assert run.stop == "finished" and run.outcome == {"accepted": True, "answer": {"id": "a"}}
    assert seen == [{"id": "a"}, {"id": "b"}]
    assert chat.sent[0] == ("the task", None)
    replies, note = chat.sent[1]
    assert [(r.call.name, r.call.id, r.response) for r in replies] == [("look", "c0", {"found": "a"}),
                                                                      ("look", "c1", {"found": "b"})]
    assert note is None
    assert run.turns == 2 and run.usage.calls == 2 and abs(run.usage.usd - 0.02) < 1e-9
    assert [s.tool for s in run.steps] == ["look", "look", "finish"] and run.model == "scripted-1"


def test_a_tool_error_and_a_bug_go_back_to_the_model_and_the_run_goes_on():
    chat = Script([turn(("look", {"id": "missing"}), ("look", {"id": "bug"}), ("nope", {})), turn(("finish", {}))])
    run = loop.run(chat, tools(), "the task")
    assert run.stop == "finished"
    replies, _ = chat.sent[1]
    assert replies[0].response == {"error": "No such id."}
    assert "failed" in replies[1].response["error"] and "boom" not in json.dumps(replies[1].response)
    assert "no tool named 'nope'" in replies[2].response["error"]
    assert [s.ok for s in run.steps] == [False, False, False, True]


def test_a_refused_final_answer_goes_back_and_the_model_can_correct_it():
    chat = Script([turn(("finish", {"id": "bad"})), turn(("finish", {"id": "good"}))])
    run = loop.run(chat, tools(accept=lambda a: a["id"] == "good"), "the task")
    assert run.stop == "finished" and run.outcome["answer"] == {"id": "good"}
    replies, _ = chat.sent[1]
    assert replies[0].response == {"accepted": False, "problems": ["quote not found"]}


def test_the_turn_limit_stops_the_run_and_the_model_is_told_one_turn_before():
    chat = Script([turn(("look", {"id": str(i)})) for i in range(5)])
    run = loop.run(chat, tools(), "the task", Limits(turns=3))
    assert run.stop == "turns" and run.outcome is None and run.turns == 3
    assert [note for _, note in chat.sent] == [None, None, loop.LAST_TURN.format(final="finish")]


def test_the_cost_limit_and_the_time_limit_stop_the_run():
    chat = Script([turn(("look", {"id": "a"}), usd=0.2), turn(("look", {"id": "b"}), usd=0.2)])
    run = loop.run(chat, tools(), "the task", Limits(usd=0.15))
    assert run.stop == "budget" and run.turns == 1

    now = iter([0.0, 0.0, 1.0, 1.0, 200.0, 200.0, 200.0])
    chat = Script([turn(("look", {"id": "a"})), turn(("look", {"id": "b"}))])
    run = loop.run(chat, tools(), "the task", Limits(seconds=100), clock=lambda: next(now))
    assert run.stop == "time" and run.turns == 1


def test_no_call_and_a_failed_model_call_stop_the_run_without_raising():
    run = loop.run(Script([Turn(calls=[], text="I think it is official.")]), tools(), "the task")
    assert run.stop == "no_call" and run.outcome is None

    class Broken:
        def send(self, message, note=None):
            raise TimeoutError("no answer")

    run = loop.run(Broken(), tools(), "the task")
    assert run.stop == "error" and "TimeoutError" in run.error and run.turns == 0


def test_a_long_tool_answer_is_cut_and_says_so():
    big = Tool("big", "A lot.", {"type": "object", "properties": {}}, lambda a: {"text": "x" * 5000})
    chat = Script([turn(("big", {})), turn(("finish", {}))])
    run = loop.run(chat, [big, *tools()], "the task", Limits(reply_chars=1000))
    cut = run.steps[0].result
    assert cut["cut"] is True and len(cut["text"]) == 1000 and "5012 characters" in cut["note"]


def test_on_step_sees_each_step_and_its_failure_is_ignored():
    got = []

    def on_step(s):
        got.append(s.tool)
        raise RuntimeError("the disk is full")

    run = loop.run(Script([turn(("look", {"id": "a"})), turn(("finish", {}))]), tools(), "the task", on_step=on_step)
    assert run.stop == "finished" and got == ["look", "finish"]


def test_the_ledger_counts_a_day_and_survives_a_cut_line(tmp_path):
    from datetime import UTC, datetime

    led = ledger.Ledger(tmp_path / "x" / "ledger.jsonl")
    d1, d2 = datetime(2026, 12, 6, 23, 0, tzinfo=UTC), datetime(2026, 12, 7, 1, 0, tzinfo=UTC)
    led.add("r1", 0.04, 3, task="verify", now=d1)
    led.add("r2", 0.06, 4, task="verify", now=d1)
    led.add("r3", 0.01, 1, task="verify", now=d2)
    with led.path.open("a") as fh:
        fh.write('{"at": "2026-12-07T02:00:00+00:00", "day": "2026-12-')        # a crash mid-line
    assert led.day(d1) == {"day": "2026-12-06", "runs": 2, "calls": 7, "usd": 0.1}
    assert led.day(d2)["runs"] == 1 and led.total()["usd"] == 0.11
    assert led.allows(0.2, 10, now=d1) and not led.allows(0.1, 10, now=d1) and not led.allows(1.0, 2, now=d1)


def test_a_run_ledger_counts_what_other_processes_add_and_not_a_file_still_being_written(tmp_path):
    """Two processes on one folder (two API pods on one bucket): each sees the other's runs, a file once read is
    remembered, and a file on its way into place is not counted."""
    from datetime import UTC, datetime, timedelta

    a, b = ledger.RunLedger(tmp_path / "ledger"), ledger.RunLedger(tmp_path / "ledger")
    d1 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    a.add("r1", 0.04, 3, task="verify", now=d1)
    assert b.day(d1) == {"day": "2026-12-11", "runs": 1, "calls": 3, "usd": 0.04}
    b.add("r2", 0.06, 4, task="verify", now=d1)
    a.add("r3", 0.01, 1, task="verify", now=d1 + timedelta(days=1))
    (tmp_path / "ledger" / "2026-12-11" / ".r4.json.abc123.tmp").write_text('{"day": "2026-12-11", "usd": 9')
    assert a.day(d1) == {"day": "2026-12-11", "runs": 2, "calls": 7, "usd": 0.1}
    assert a.total() == {"runs": 3, "calls": 8, "usd": 0.11} and len(a._seen) == 3
    assert sorted(p.name for p in (tmp_path / "ledger" / "2026-12-11").glob("*.json")) == ["r1.json", "r2.json"]
    assert a.allows(0.2, 10, now=d1) and not a.allows(0.1, 10, now=d1) and not a.allows(1.0, 2, now=d1)
    assert ledger.RunLedger(tmp_path / "none").day(d1)["runs"] == 0 and ledger.RunLedger(tmp_path / "none").total() == {
        "runs": 0, "calls": 0, "usd": 0}
