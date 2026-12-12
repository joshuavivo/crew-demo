from types import SimpleNamespace as NS

import pytest

from crew.ledger import Ledger
from crew.model import BudgetExceeded, ClaudeModel, Meter, ScriptedModel, ScriptMiss, Usage, text_of

CFG = {"rates": {"input_per_mtok": 3.0, "output_per_mtok": 15.0},
       "budget": {"per_run_usd": 0.01, "per_day_usd": 0.015}}


def test_scripted_model_answers_by_key_and_never_improvises():
    m = ScriptedModel({"a|t|a1|t0": {"content": [{"type": "text", "text": "hi"}], "usage": {"input": 5, "output": 2}}})
    r = m.complete("sys", [], [], "a|t|a1|t0")
    assert text_of(r) == "hi" and r.usage.input_tokens == 5
    with pytest.raises(ScriptMiss):
        m.complete("sys", [], [], "other")


def test_scripted_variants_depend_on_the_prompt():
    fx = {"k": [{"when_system_contains": "NOTE", "content": [{"type": "text", "text": "with"}], "usage": {"input": 1, "output": 1}},
                {"content": [{"type": "text", "text": "without"}], "usage": {"input": 1, "output": 1}}]}
    m = ScriptedModel(fx)
    assert text_of(m.complete("has NOTE", [], [], "k")) == "with"
    assert text_of(m.complete("nothing", [], [], "k")) == "without"


def test_real_mode_translates_the_sdk_response_with_a_fake_client():
    seen = {}

    class FakeMessages:
        def create(self, **kw):
            seen.update(kw)
            return NS(content=[NS(type="text", text="ok"), NS(type="tool_use", id="tu_1", name="list_quotes", input={"n": 1})],
                      usage=NS(input_tokens=11, output_tokens=7), stop_reason="tool_use")

    model = ClaudeModel(client=NS(messages=FakeMessages()))
    tools = [{"name": "list_quotes", "description": "d", "input_schema": {"type": "object", "properties": {}}, "extra": 1}]
    r = model.complete("sys", [{"role": "user", "content": "go"}], tools, "ignored-key")
    assert seen["model"] == "claude-sonnet-5-5" and seen["system"] == "sys" and seen["max_tokens"] == 16000
    assert seen["tools"] == [{"name": "list_quotes", "description": "d", "input_schema": tools[0]["input_schema"]}]
    assert r.content == [{"type": "text", "text": "ok"}, {"type": "tool_use", "id": "tu_1", "name": "list_quotes", "input": {"n": 1}}]
    assert (r.usage.input_tokens, r.usage.output_tokens, r.stop_reason) == (11, 7, "tool_use")


def test_meter_stops_at_the_per_run_and_per_day_limits(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.now = "2031-03-10T08:00"
    meter = Meter(led, CFG)
    meter.check("r1")
    led.append("r1", "model_call", cost_usd=0.01)
    with pytest.raises(BudgetExceeded) as e:
        meter.check("r1")
    assert e.value.scope == "per-run"
    led.append("r2", "model_call", cost_usd=0.006)       # day total is now 0.016, r3 itself is at 0
    with pytest.raises(BudgetExceeded) as e:
        meter.check("r3")
    assert e.value.scope == "per-day"
    led.now = "2031-03-11T08:00"
    meter.check("r3")                                      # a new day starts clean


def test_cost_comes_from_usage_numbers(tmp_path):
    meter = Meter(Ledger(tmp_path / "l.db"), CFG)
    assert meter.cost(Usage(1_000_000, 1_000_000)) == pytest.approx(18.0)


def test_output_cap_is_what_the_budget_left_can_pay_for(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.now = "2031-03-10T08:00"
    meter = Meter(led, CFG)                                   # $15 per million output tokens, $0.01 a run, $0.015 a day
    assert meter.output_cap("r1") == 666                      # $0.01 / $0.000015
    led.append("r2", "model_call", cost_usd=0.012)
    assert meter.output_cap("r1") == 200                      # the day has $0.003 left, less than the run
    led.append("r1", "model_call", cost_usd=0.003)
    assert meter.output_cap("r1") == 0


def test_real_model_asks_for_no_more_than_the_cap(tmp_path):
    seen = []

    class FakeMessages:
        def create(self, **kw):
            seen.append(kw["max_tokens"])
            return NS(content=[NS(type="text", text="ok")], usage=NS(input_tokens=1, output_tokens=1), stop_reason="end_turn")

    model = ClaudeModel(client=NS(messages=FakeMessages()))
    model.complete("s", [], [], "k", max_tokens=3000)
    model.complete("s", [], [], "k", max_tokens=99999)
    model.complete("s", [], [], "k", max_tokens=0)
    assert seen == [3000, 16000, 1]
