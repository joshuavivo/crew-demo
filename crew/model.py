"""Models: a scripted stand-in (default, no network) and an opt-in real Claude model.

Both take the same input and return the same shape, so the rest of the code cannot tell which one
it is talking to:

    complete(system, messages, tools, key, max_tokens=None) -> Response(content=[blocks], usage=Usage, stop_reason)

`messages` and `content` use the Messages API block format (text, tool_use, tool_result, and in real mode thinking),
as plain dicts.
`key` names the step ("agent|task|attempt|turn"). Only the scripted model reads it.
`max_tokens` is the most output the budget has room for. Only the real model reads it.
"""
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Response:
    content: list
    usage: Usage
    stop_reason: str = "end_turn"


def text_of(response):
    return "".join(b["text"] for b in response.content if b["type"] == "text")


class ScriptMiss(Exception):
    """The script has no answer for this step. Loud on purpose: a scripted run never improvises."""


class ScriptedModel:
    """Fixture responses keyed by step. It does not read the prompt except for one thing:
    an entry may be a list of variants, each with an optional `when_system_contains`, so a test
    can show that what an agent remembers really reaches its prompt (first matching variant wins)."""

    name = "scripted"

    def __init__(self, fixtures):
        self.fixtures = fixtures if isinstance(fixtures, dict) else json.loads(Path(fixtures).read_text())
        self.calls = []

    def complete(self, system, messages, tools, key, max_tokens=None):
        entry = self.fixtures.get(key)
        if entry is None:
            raise ScriptMiss(f"no scripted response for step {key!r}")
        variants = entry if isinstance(entry, list) else [entry]
        for v in variants:
            needle = v.get("when_system_contains")
            if needle is None or needle in system:
                self.calls.append(key)
                u = v["usage"]
                return Response(v["content"], Usage(u["input"], u["output"]), v.get("stop_reason", "end_turn"))
        raise ScriptMiss(f"step {key!r} has variants but none matches the prompt")


class ClaudeModel:
    """Real model through the official `anthropic` SDK (Messages API with tool use).

    Opt-in: needs `pip install anthropic` and ANTHROPIC_API_KEY. Pass `client=` to inject a fake in tests.
    This path is covered by a test with a fake client only; it has not been run against the live API.
    """

    def __init__(self, name="claude-sonnet-5-5", max_tokens=16000, client=None):
        self.name = name
        self.max_tokens = max_tokens
        if client is None:
            try:
                import anthropic
            except ImportError as e:
                raise SystemExit("real mode needs the SDK: pip install anthropic") from e
            client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY from the environment
        self.client = client

    def complete(self, system, messages, tools, key, max_tokens=None):
        cap = self.max_tokens if max_tokens is None else max(1, min(self.max_tokens, max_tokens))
        resp = self.client.messages.create(
            model=self.name, max_tokens=cap, system=system, messages=messages,
            tools=[{"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]}
                   for t in tools])
        blocks = []
        for b in resp.content:
            if b.type == "text":
                blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                blocks.append({"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input)})
            else:
                # thinking and redacted_thinking blocks go back to the model unchanged on the next turn;
                # newer models check that their earlier turns come back unchanged, so dropping them can fail the request
                blocks.append(_as_dict(b))
        return Response(blocks, Usage(resp.usage.input_tokens, resp.usage.output_tokens), resp.stop_reason)


class ModelStopped(RuntimeError):
    """The model stopped before a usable answer: cut off at max_tokens or the context window, or it declined.

    Raised by the caller after the call is logged (so its cost still counts against the budget), instead
    of acting on a partial answer: the run fails and nothing from that answer is acted on.
    """


FAILED_STOPS = ("max_tokens", "refusal", "model_context_window_exceeded")


def check_stop(resp):
    if resp.stop_reason in FAILED_STOPS:
        raise ModelStopped(f"model stopped with {resp.stop_reason!r} before a usable answer "
                           f"({resp.usage.output_tokens} output tokens)")


def _as_dict(block):
    if hasattr(block, "model_dump"):                    # SDK objects
        return block.model_dump(exclude_none=True)
    return {k: v for k, v in vars(block).items() if v is not None}


class BudgetExceeded(Exception):
    def __init__(self, scope, spent, limit):
        super().__init__(f"{scope} budget reached: ${spent:.4f} spent of ${limit:.4f}")
        self.scope, self.spent, self.limit = scope, spent, limit


class Meter:
    """Estimates cost from usage numbers and enforces the per-run and per-day limits.

    Rates come from crew.toml (one model's list prices on one date): check the provider's current pricing.
    The limit is checked before each model call, and the real model's output is capped to what is left, so one
    call can overshoot it by that call's input cost.
    """

    def __init__(self, ledger, cfg):
        self.ledger = ledger
        self.in_rate = cfg["rates"]["input_per_mtok"] / 1e6
        self.out_rate = cfg["rates"]["output_per_mtok"] / 1e6
        self.per_run = cfg["budget"]["per_run_usd"]
        self.per_day = cfg["budget"]["per_day_usd"]

    def check(self, run_id):
        run_usd, _ = self.ledger.spent(run_id=run_id)
        if run_usd >= self.per_run:
            raise BudgetExceeded("per-run", run_usd, self.per_run)
        day_usd, _ = self.ledger.spent(day=self.ledger.now[:10])
        if day_usd >= self.per_day:
            raise BudgetExceeded("per-day", day_usd, self.per_day)

    def output_cap(self, run_id):
        """The most output tokens the budget left for this run and this day can pay for.

        The real model never asks for more than this, so a call can overshoot a limit only by its input cost.
        """
        run_usd, _ = self.ledger.spent(run_id=run_id)
        day_usd, _ = self.ledger.spent(day=self.ledger.now[:10])
        left = min(self.per_run - run_usd, self.per_day - day_usd)
        return max(0, int(left / self.out_rate + 1e-9))

    def stop(self, run_id):
        """The BudgetExceeded for whichever limit is tighter now (used when the cap, not the model, cut a call short)."""
        run_usd, _ = self.ledger.spent(run_id=run_id)
        day_usd, _ = self.ledger.spent(day=self.ledger.now[:10])
        if self.per_run - run_usd <= self.per_day - day_usd:
            return BudgetExceeded("per-run", run_usd, self.per_run)
        return BudgetExceeded("per-day", day_usd, self.per_day)

    def cost(self, usage):
        return usage.input_tokens * self.in_rate + usage.output_tokens * self.out_rate


def call_model(ctx, run_id, actor, step, system, messages, tools, key):
    """One model call with the budget around it: check, cap the output, call, log, then judge how it stopped.

    The call is logged before any exception, so its cost always counts. A real call cut off by the budget cap
    (not by the model's own max_tokens) is a budget stop, which the scheduler does not retry.
    """
    ctx.meter.check(run_id)                                  # may raise BudgetExceeded before any spend
    cap = ctx.meter.output_cap(run_id)
    if cap == 0 and getattr(ctx.model, "max_tokens", None):
        raise ctx.meter.stop(run_id)                         # not even one output token is paid for: do not call
    resp = ctx.model.complete(system, messages, tools, key, max_tokens=cap)
    ctx.ledger.append(run_id, "model_call", actor, {"step": step, "model": ctx.model.name, "stop": resp.stop_reason},
                      resp.usage.input_tokens, resp.usage.output_tokens, ctx.meter.cost(resp.usage))
    full = getattr(ctx.model, "max_tokens", None)
    if resp.stop_reason == "max_tokens" and full and cap < full:
        raise ctx.meter.stop(run_id)
    check_stop(resp)
    return resp
