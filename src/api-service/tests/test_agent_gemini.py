"""The Gemini adapter (agent/gemini.py) against a stand-in client: what is sent, how a turn is read, what a call
costs and when it is tried again. No network."""

from types import SimpleNamespace as NS

import pytest

from trade_risk_api import config
from trade_risk_api.agent import gemini
from trade_risk_api.agent.loop import Call, Reply, Tool

TOOLS = [Tool("look", "Look one thing up.", {"type": "object", "properties": {"id": {"type": "string"}}}, lambda a: a),
         Tool("finish", "Give the answer.", {"type": "object", "properties": {}}, lambda a: a, final=True)]


def answer(*parts, prompt=1000, cached=0, out=20, thoughts=30, version="gemini-3.8-flash"):
    from google.genai import types

    content = types.Content(role="model", parts=list(parts)) if parts else None
    return NS(candidates=[NS(content=content, finish_reason="STOP")], model_version=version,
              usage_metadata=NS(prompt_token_count=prompt, cached_content_token_count=cached,
                                candidates_token_count=out, thoughts_token_count=thoughts))


def call(name, **args):
    from google.genai import types

    return types.Part(function_call=types.FunctionCall(name=name, args=args, id=f"id-{name}"),
                      thought_signature=b"sig")


class Client:
    def __init__(self, answers):
        self.answers, self.requests = list(answers), []
        self.models = self

    def generate_content(self, model, contents, config):
        self.requests.append((model, list(contents), config))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


class ApiError(Exception):
    def __init__(self, code):
        super().__init__(f"{code}")
        self.code = code


def chat(answers, **kw):
    c = Client(answers)
    waits: list = []
    return gemini.GeminiChat("Be exact.", TOOLS, client_=c, sleep=waits.append, **kw), c, waits


def test_a_turn_is_read_into_calls_and_priced():
    g, c, _ = chat([answer(call("look", id="a"), call("look", id="b"), prompt=4000, cached=1000, out=50, thoughts=50)])
    t = g.send("the task")
    assert t.calls == [Call("look", {"id": "a"}, "id-look"), Call("look", {"id": "b"}, "id-look")]
    assert t.model == "gemini-3.8-flash" and (t.usage.calls, t.usage.prompt, t.usage.cached) == (1, 4000, 1000)
    # 3,000 fresh at $1.50, 1,000 cached at $0.15, 100 out at $7.50, per million
    assert t.usage.usd == pytest.approx((3000 * 1.5 + 1000 * 0.15 + 100 * 7.5) / 1e6)
    model, contents, cfg = c.requests[0]
    assert model == "gemini-3.8-flash" and contents[0].role == "user" and contents[0].parts[0].text == "the task"
    assert cfg.system_instruction == "Be exact." and cfg.temperature == 0.0
    assert [d.name for d in cfg.tools[0].function_declarations] == ["look", "finish"]
    assert cfg.tool_config.function_calling_config.mode == "ANY"
    assert cfg.automatic_function_calling.disable is True


def test_a_regional_endpoint_costs_a_tenth_more():
    assert gemini.usd("gemini-3.8-flash", 1_000_000, 0, 0, 0) == pytest.approx(1.50)
    assert gemini.usd("gemini-3.8-flash", 1_000_000, 0, 0, 0, "us") == pytest.approx(1.65)
    assert gemini.usd("some-new-model", 0, 0, 1_000_000, 0) == pytest.approx(7.50)       # priced as the default model
    g, _, _ = chat([answer(call("finish"), prompt=1_000_000, out=0, thoughts=0)], location="us")
    assert g.send("x").usage.usd == pytest.approx(1.65)


def test_tool_answers_go_back_with_the_models_own_turn_and_a_note_rides_inside_the_last():
    g, c, _ = chat([answer(call("look", id="a"), call("look", id="b")), answer(call("finish"))])
    first = g.send("the task")
    g.send([Reply(first.calls[0], {"found": "a"}), Reply(first.calls[1], {"found": "b"})], note="One turn is left.")
    _, contents, _ = c.requests[1]
    assert [x.role for x in contents] == ["user", "model", "user"]
    assert contents[1].parts[0].thought_signature == b"sig"            # the model's turn, unchanged
    back = contents[2].parts
    assert [p.function_response.name for p in back] == ["look", "look"] and all(p.text is None for p in back)
    assert back[0].function_response.response == {"found": "a"} and back[0].function_response.id == "id-look"
    assert back[1].function_response.response == {"found": "b", "note_to_you": "One turn is left."}


def test_a_failed_call_is_tried_again_and_a_429_waits_longer():
    g, c, waits = chat([ApiError(503), ApiError(504), answer(call("finish"))])
    assert g.send("x").calls[0].name == "finish" and waits == [2.0, 6.0] and len(c.requests) == 3
    g, c, waits = chat([ApiError(429), ApiError(429), ApiError(429), answer(call("finish"))])
    assert g.send("x").calls and waits == [5.0, 15.0, 30.0]
    g, c, waits = chat([ApiError(503)] * 3)
    with pytest.raises(ApiError):
        g.send("x")
    assert waits == [2.0, 6.0]
    g, c, waits = chat([ApiError(400), answer(call("finish"))])       # our mistake, not the service's: not retried
    with pytest.raises(ApiError):
        g.send("x")
    assert waits == []


def test_an_answer_with_no_content_is_asked_for_once_more_then_is_a_turn_with_no_call():
    g, c, _ = chat([answer(), answer(call("finish"))])
    t = g.send("x")
    assert t.calls[0].name == "finish" and t.usage.calls == 2 and len(g.contents) == 2
    g, c, _ = chat([answer(), answer()])
    t = g.send("x")
    assert t.calls == [] and t.usage.calls == 2 and len(g.contents) == 1


def test_without_a_project_or_credentials_there_is_no_client(monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLOUD_PROJECT", None)
    monkeypatch.setattr(gemini, "_CLIENTS", {})
    assert gemini.available() is False
    with pytest.raises(gemini.Unavailable):
        gemini.client("us")
