"""The loop: send the model a message, run the tools it calls, send their answers back, until it calls a final tool
whose answer is accepted, or a limit is reached.

- A tool is a name, a description, a JSON schema for its arguments and a function from the arguments to a JSON
  answer. A tool raises ToolError for a mistake the model can correct (an id that does not exist); any other
  exception is logged and reaches the model as "the tool failed".
- A final tool ends the run when its answer has `"accepted": True`. An answer without it goes back to the model like
  any other, so a task can refuse an answer and say why (v2/verify.py refuses a quote that is not in the report).
- Limits: turns (model calls), cost and wall time. One turn before the last the model is told to finish.
- The trace (Run.steps) holds every call with its arguments, what went back and how long it took.

The model sits behind Chat, so tests run the loop with scripted turns and no network.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

log = logging.getLogger(__name__)


class ToolError(Exception):
    """A mistake in a call that the model should see and can correct."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict                    # JSON schema of the arguments (an object)
    run: Callable[[dict], dict]
    final: bool = False                 # its accepted answer ends the run


@dataclass(frozen=True)
class Call:
    name: str
    args: dict
    id: str | None = None


@dataclass(frozen=True)
class Reply:
    call: Call
    response: dict


@dataclass
class Usage:
    calls: int = 0                      # model calls
    prompt: int = 0                     # tokens sent, cached ones included
    cached: int = 0
    output: int = 0
    thoughts: int = 0
    usd: float = 0.0

    def add(self, o: Usage) -> None:
        self.calls += o.calls
        self.prompt += o.prompt
        self.cached += o.cached
        self.output += o.output
        self.thoughts += o.thoughts
        self.usd += o.usd

    def public(self) -> dict:
        return {"calls": self.calls, "prompt": self.prompt, "cached": self.cached, "output": self.output,
                "thoughts": self.thoughts, "usd": round(self.usd, 6)}


@dataclass(frozen=True)
class Turn:
    """One answer of the model: the tools it calls, and whatever it said beside them."""

    calls: list[Call]
    text: str = ""
    usage: Usage = field(default_factory=Usage)
    model: str | None = None            # the model version that answered
    ms: int = 0                         # how long the model took to answer


class Chat(Protocol):
    def send(self, message: str | list[Reply], note: str | None = None) -> Turn:
        """Send the first message, or the answers to the last turn's calls (with an optional note), and return the
        model's next turn."""


@dataclass(frozen=True)
class Limits:
    turns: int = 8
    usd: float = 0.25
    seconds: float = 150.0
    reply_chars: int = 16_000           # a tool's answer longer than this is cut, and says so


@dataclass
class Step:
    turn: int
    tool: str
    args: dict
    ok: bool
    result: dict                        # what went back to the model
    ms: int

    def public(self) -> dict:
        return {"turn": self.turn, "tool": self.tool, "args": self.args, "ok": self.ok, "result": self.result,
                "ms": self.ms}


@dataclass
class Run:
    stop: str                           # finished, turns, budget, time, no_call, error
    outcome: dict | None                # the final tool's accepted answer
    steps: list[Step]
    usage: Usage
    turns: int
    seconds: float
    model: str | None = None
    error: str | None = None
    model_ms: list[int] = field(default_factory=list)      # how long each model call took


LAST_TURN = "One turn is left. Call {final} now with what you have."


def _clip(result: dict, limit: int) -> dict:
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return result
    return {"cut": True, "note": f"The answer was {len(text)} characters long; only the first {limit} are given. "
                                 "Ask for less.", "text": text[:limit]}


def run(chat: Chat, tools: list[Tool], message: str, limits: Limits = Limits(),
        on_step: Callable[[Step], None] | None = None, clock: Callable[[], float] = time.monotonic) -> Run:
    """Run one task to its end. Never raises for what the model or a tool does: the Run says how it stopped."""
    by_name = {t.name: t for t in tools}
    finals = [t.name for t in tools if t.final]
    usage, steps, t0 = Usage(), [], clock()
    model, outcome, stop, error = None, None, "turns", None
    model_ms: list[int] = []
    send: str | list[Reply] = message
    note: str | None = None
    n = 0
    while n < limits.turns:
        if usage.usd >= limits.usd:
            stop = "budget"
            break
        if clock() - t0 >= limits.seconds:
            stop = "time"
            break
        try:
            turn = chat.send(send, note)
        except Exception as e:  # the model call failed for good (the adapter has retried)
            log.warning("agent: the model call failed: %s", e)
            stop, error = "error", f"{type(e).__name__}: {e}"[:300]
            break
        n += 1
        usage.add(turn.usage)
        model = turn.model or model
        model_ms.append(turn.ms)
        if not turn.calls:
            stop = "no_call"
            break
        replies = []
        for call in turn.calls:
            tool, t1 = by_name.get(call.name), clock()
            try:
                if tool is None:
                    raise ToolError(f"There is no tool named {call.name!r}. The tools are: {', '.join(by_name)}.")
                result, ok = tool.run(dict(call.args or {})), True
            except ToolError as e:
                result, ok = {"error": str(e)}, False
            except Exception:  # a bug in a tool must not end the run
                log.exception("agent: tool %s failed", call.name)
                result, ok = {"error": "The tool failed. Try another way, or finish with what you have."}, False
            result = _clip(result, limits.reply_chars)
            step = Step(turn=n, tool=call.name, args=dict(call.args or {}), ok=ok, result=result,
                        ms=int((clock() - t1) * 1000))
            steps.append(step)
            if on_step is not None:
                try:
                    on_step(step)
                except Exception:
                    log.exception("agent: on_step failed")
            if tool is not None and tool.final and ok and result.get("accepted") is True:
                outcome, stop = result, "finished"
                break
            replies.append(Reply(call=call, response=result))
        if outcome is not None:
            break
        send = replies
        note = LAST_TURN.format(final=" or ".join(finals)) if finals and n == limits.turns - 1 else None
    return Run(stop=stop, outcome=outcome, steps=steps, usage=usage, turns=n, seconds=round(clock() - t0, 2),
               model=model, error=error, model_ms=model_ms)
