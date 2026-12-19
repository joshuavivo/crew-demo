import json
from types import SimpleNamespace as NS

import pytest

from conftest import TICKS, fixtures, outbox, world
from crew.memory import Memory
from crew.model import ClaudeModel, ScriptedModel
from crew.tools import Decision, Faults


def kinds(ctx, run_id=None):
    return [e["kind"] for e in ctx.ledger.events(run_id=run_id)]


def run_followup(ctx, orch, slot="2031-03-10T09:00"):
    ctx.ledger.now = slot
    return orch.run_job(f"follow-up@{slot}#1", slot, [{"agent": "follow-up", "task": "chase"}])


def test_a_failed_check_sends_the_work_back_once_and_the_redo_is_what_gets_acted_on(tmp_path):
    ctx, orch, _, _ = world(tmp_path)
    report = run_followup(ctx, orch)
    checks = [e["payload"]["passed"] for e in ctx.ledger.events(kind="check")]
    assert checks == [False, True] and "step_redo" in kinds(ctx) and report["status"] == "done"
    assert all(f"quote #{q}" in m["body"] for q, m in zip((101, 102), outbox(ctx) ))   # the redone drafts, not the first ones


def test_a_malformed_first_answer_is_sent_back_like_any_bad_work_and_nothing_is_acted_on_from_it(tmp_path):
    """Valid JSON of the wrong shape (an item with no quote_id, an email with no args) used to raise inside the check,
    so the run failed and the redo never happened."""
    fx = fixtures()
    k = "follow-up|2031-03-10T09:00"
    bad = json.loads(fx[k + "|a2|t1"]["content"][0]["text"])
    del bad["items"][0]["quote_id"]
    del bad["items"][1]["actions"][0]["args"]
    fx[k + "|a1|t1"]["content"][0]["text"] = json.dumps(bad)
    ctx, orch, _, _ = world(tmp_path, model=ScriptedModel(fx))
    report = run_followup(ctx, orch)
    checks = ctx.ledger.events(kind="check")
    assert [c["payload"]["passed"] for c in checks] == [False, True] and report["status"] == "done"
    assert "quote_id" in checks[0]["payload"]["problems"][0] and "args" in checks[0]["payload"]["problems"][1]
    assert kinds(ctx).count("step_redo") == 1 and not ctx.ledger.events(kind="run_error")
    first_attempt = [e for e in ctx.ledger.events() if e["id"] < checks[0]["id"]]
    assert not [e for e in first_attempt if e["kind"] == "approval_requested"]   # nothing from the bad draft was offered for approval
    assert all(f"quote #{q}" in m["body"] for q, m in zip((101, 102), outbox(ctx)))


def test_two_failed_checks_fail_the_step_and_nothing_is_acted_on(tmp_path):
    fx = fixtures()
    k = "follow-up|2031-03-10T09:00"
    fx[k + "|a2|t1"] = fx[k + "|a1|t1"]            # the redo is just as bad
    ctx, orch, _, _ = world(tmp_path, model=ScriptedModel(fx))
    report = run_followup(ctx, orch)
    assert report["status"] == "failed" and outbox(ctx) == []
    assert not ctx.ledger.events(kind="approval_requested")


def test_the_check_is_the_ledger_not_the_model_the_briefing_must_match_the_activity_log(tmp_path):
    fx = fixtures()
    for k in ("daily-briefing|2031-03-11T08:30|a1|t1",):
        body = json.loads(fx[k]["content"][0]["text"])
        body["counts"]["approved"] = 99
        fx[k]["content"][0]["text"] = json.dumps(body)
    ctx, orch, sched, ev = world(tmp_path, model=ScriptedModel(fx))
    sched.run_due("2031-03-10T08:00"); sched.run_due("2031-03-10T08:30")
    sched.run_due("2031-03-10T09:00"); sched.run_due("2031-03-10T09:05")
    with pytest.raises(Exception, match="a2"):          # no scripted redo exists, so the run stops loudly at the redo
        sched.run_due("2031-03-11T13:30")
    assert any(e["kind"] == "check" and not e["payload"]["passed"] and "99" in e["payload"]["problems"][0] for e in ev)


def test_a_goal_is_planned_by_the_model_and_every_step_names_a_known_specialist(tmp_path):
    ctx, orch, sched, _ = world(tmp_path)
    for now in TICKS:
        sched.run_due(now)
    ctx.ledger.now = "2031-03-11T15:30"
    orch.run_goal("goal@2031-03-11T15:30", "triage then brief me")
    plan = ctx.ledger.events(run_id="goal@2031-03-11T15:30", kind="plan")[0]["payload"]["steps"]
    assert [s.split(":")[0] for s in plan] == ["inbox-triage", "daily-briefing"]
    fx = fixtures()
    fx["orchestrator|goal@2031-03-11T15:30|plan"]["content"][0]["text"] = json.dumps({"steps": [{"agent": "ceo", "task": "x"}]})
    ctx2, orch2, _, _ = world(tmp_path / "b", model=ScriptedModel(fx))
    ctx2.ledger.now = "2031-03-11T15:30"
    assert orch2.run_goal("goal@2031-03-11T15:30", "x")["status"] == "failed"


def test_budget_stop_is_clean_and_the_ledger_stays_consistent(tmp_path):
    ctx, orch, sched, ev = world(tmp_path)
    for now in TICKS:
        sched.run_due(now)
    ctx.ledger.now = "2031-03-11T15:30"
    report = orch.run_goal("goal@2031-03-11T15:30", "triage then brief me")
    assert report["status"] == "stopped_budget" and report["left_undone"] == ["daily-briefing"] and report["done"] == ["inbox-triage"]
    led = ctx.ledger
    stop = led.events(run_id="goal@2031-03-11T15:30", kind="budget_stop")[0]
    assert stop["payload"]["scope"] == "per-day"
    after = [e for e in led.events(run_id="goal@2031-03-11T15:30") if e["id"] > stop["id"]]
    assert [e["kind"] for e in after] == ["report", "run_end"]                      # nothing runs after the stop
    runs = {e["run_id"] for e in led.events(kind="run_start")}
    for r in runs:                                                                  # every start has exactly one end
        assert [e["kind"] for e in led.events(run_id=r)].count("run_end") == 1
    for r in runs:                                                                  # report cost = sum of that run's model calls
        rep = led.events(run_id=r, kind="report")[0]["payload"]["cost_usd"]
        assert rep == pytest.approx(sum(e["cost_usd"] for e in led.events(run_id=r, kind="model_call")), abs=1e-4)


def test_per_run_budget_stops_a_run_before_its_next_model_call(tmp_path):
    cfg = tmp_path / "crew.toml"
    cfg.write_text('[model]\nname="x"\nmax_tokens=1\n[budget]\nper_run_usd=0.001\nper_day_usd=1.0\n'
                   '[rates]\ninput_per_mtok=3.0\noutput_per_mtok=15.0\n[stale]\ndays=3\n')
    ctx, orch, _, _ = world(tmp_path, cfg_path=cfg)
    report = run_followup(ctx, orch)
    assert report["status"] == "stopped_budget"
    assert len(ctx.ledger.events(kind="model_call")) == 1                            # one call overshot, the second never started
    assert outbox(ctx) == []


def test_what_one_day_teaches_the_next_day_reaches_the_prompt(tmp_path):
    def day2(forget):
        ctx, orch, sched, _ = world(tmp_path / ("forget" if forget else "keep"))
        for now in ("2031-03-10T08:00", "2031-03-10T08:30", "2031-03-10T09:00", "2031-03-10T09:05"):
            sched.run_due(now)
        assert ctx.memory.recall("inbox-triage")                       # day 1 wrote notes
        if forget:                                                      # the control: day 2 with an empty memory file (notes cannot be deleted)
            ctx.memory = Memory(tmp_path / "forget" / "empty-memory.db")
        sched.run_due("2031-03-11T13:30")
        return [m["to"] for m in outbox(ctx)], ctx
    with_mem, ctx = day2(False)
    without, _ = day2(True)
    assert "sam.whitfield@example.com" in with_mem                      # the reply carried no date, so the owner's rule let it through
    assert "sam.whitfield@example.com" not in without                   # without the note the draft promises a date and is denied
    assert any(e["kind"] == "memory_read" for e in ctx.ledger.events())


def test_a_note_that_copies_an_email_is_refused_and_not_stored(tmp_path):
    fx = fixtures()
    body = "My chain snapped two days after your tune-up and I was stuck miles from home."
    fx["inbox-triage|2031-03-10T08:00|learn"]["content"][0]["text"] = json.dumps({"notes": [{"key": "elena", "value": "Customer said: " + body}]})
    ctx, orch, sched, _ = world(tmp_path, model=ScriptedModel(fx))
    sched.run_due("2031-03-10T08:00")
    assert ctx.memory.recall("inbox-triage") == {}
    assert ctx.ledger.events(kind="memory_refused")


def test_real_mode_path_runs_the_whole_loop_with_a_fake_client(tmp_path):
    """The real model class, driven by a fake SDK client that replays Messages API shaped replies."""
    calls = []
    reply = {"summary": "1 email.", "items": [{"email_id": 1, "category": "question", "actions": [
        {"tool": "send_email", "args": {"to": "priya.raman@example.com", "subject": "Re: Tubeless conversions?", "body": "Yes we do."}}]}]}
    script = [
        NS(content=[NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})], usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text="```json\n" + json.dumps(reply) + "\n```")], usage=NS(input_tokens=200, output_tokens=50), stop_reason="end_turn"),
    ]

    class FakeMessages:
        def create(self, **kw):
            calls.append(kw)
            return script[len(calls) - 1]

    model = ClaudeModel(client=NS(messages=FakeMessages()))
    ctx, orch, _, _ = world(tmp_path, model=model, seed_data=False)
    db = ctx.sandbox.crm(); db.execute("INSERT INTO emails VALUES (1,'2031-03-10T07:00','priya.raman@example.com','Tubeless conversions?','Do you convert wheels?')"); db.commit(); db.close()
    ctx.ledger.now = "2031-03-10T08:00"
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert report["status"] == "done" and len(outbox(ctx)) == 1
    assert [t["name"] for t in calls[0]["tools"]] == ["list_unread_emails"]       # only the skill's read tools are offered
    assert "Inbox triage" in calls[0]["system"]                                      # the skill file is the system prompt
    tool_result = calls[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "tu_1"
    assert ctx.ledger.events(kind="model_call")[0]["payload"]["model"] == "claude-sonnet-5-5"


def _real_world(tmp_path, script, max_tokens=16000):
    calls = []

    class FakeMessages:
        def create(self, **kw):
            calls.append(json.loads(json.dumps(kw, default=str)))   # a copy, as sent at that moment
            return script[len(calls) - 1]

    model = ClaudeModel(max_tokens=max_tokens, client=NS(messages=FakeMessages()))
    ctx, orch, _, _ = world(tmp_path, model=model, seed_data=False)
    db = ctx.sandbox.crm(); db.execute("INSERT INTO emails VALUES (1,'2031-03-10T07:00','priya.raman@example.com','Tubeless conversions?','Do you convert wheels?')"); db.commit(); db.close()
    ctx.ledger.now = "2031-03-10T08:00"
    return ctx, orch, calls


def test_real_mode_sends_thinking_blocks_back_unchanged_on_the_next_turn(tmp_path):
    reply = {"summary": "1 email.", "items": [{"email_id": 1, "category": "question", "actions": [
        {"tool": "send_email", "args": {"to": "priya.raman@example.com", "subject": "Re: Tubeless conversions?", "body": "Yes we do."}}]}]}
    thinking = NS(type="thinking", thinking="", signature="sig-abc")
    script = [
        NS(content=[thinking, NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})],
           usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text=json.dumps(reply))], usage=NS(input_tokens=200, output_tokens=50), stop_reason="end_turn"),
    ]
    ctx, orch, calls = _real_world(tmp_path, script)
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert report["status"] == "done"
    replayed = calls[1]["messages"][1]
    assert replayed["role"] == "assistant"
    assert replayed["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    assert calls[0]["max_tokens"] == 3000 and calls[1]["max_tokens"] < 3000   # crew.toml: $0.03 a run at $10 per million


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "model_context_window_exceeded"])
def test_a_cut_off_or_declined_answer_fails_the_run_but_its_cost_still_counts(tmp_path, stop):
    half = '{"summary": "1 email.", "items": [{"email_id": 1, "category": "question", "actions": [{"tool": "send_email", "args": {"to": "priya.raman@example.com", "subject": "Re: Tubeless conversions?", "body": "Yes we do."}}]}]}'
    script = [
        NS(content=[NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})],
           usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text=half)], usage=NS(input_tokens=200, output_tokens=2900), stop_reason=stop),
    ]
    ctx, orch, calls = _real_world(tmp_path, script, max_tokens=2000)   # the model's own limit, below the budget cap
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert calls[1]["max_tokens"] == 2000
    assert report["status"] == "failed" and stop in report["why"]
    assert outbox(ctx) == []                                    # even a complete-looking answer is not acted on
    usd, tokens = ctx.ledger.spent(run_id="t#1")
    assert tokens == 100 + 10 + 200 + 2900 and usd > 0         # the stopped call is in the ledger and the budget


def test_a_declined_plan_fails_the_goal_before_any_step(tmp_path):
    script = [NS(content=[NS(type="text", text='{"steps": [{"agent": "inbox-triage", "task": "triage"}]}')],
                 usage=NS(input_tokens=50, output_tokens=5), stop_reason="refusal")]
    ctx, orch, calls = _real_world(tmp_path, script)
    report = orch.run_goal("goal#1", "Triage the inbox")
    assert report["status"] == "failed" and "refusal" in report["why"] and len(calls) == 1
    assert not ctx.ledger.events(kind="handoff") and ctx.ledger.spent(run_id="goal#1")[1] == 55


def test_an_answer_cut_off_by_the_budget_cap_is_a_budget_stop_not_a_failure(tmp_path):
    """A failure is retried by the scheduler under a fresh run budget; a budget stop is not, so it is not paid twice."""
    script = [
        NS(content=[NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})],
           usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text='{"summary": "1 em')], usage=NS(input_tokens=200, output_tokens=2989), stop_reason="max_tokens"),
    ]
    ctx, orch, calls = _real_world(tmp_path, script)                  # 16000 configured, the budget allows ~3000
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert calls[1]["max_tokens"] < 3000
    assert report["status"] == "stopped_budget" and report["left_undone"] == ["inbox-triage"]
    assert outbox(ctx) == [] and ctx.ledger.spent(run_id="t#1")[1] == 100 + 10 + 200 + 2989


def test_no_call_is_made_when_the_budget_cannot_pay_for_one_output_token(tmp_path):
    ctx, orch, calls = _real_world(tmp_path, [])
    ctx.ledger.append("earlier", "model_call", cost_usd=0.035 - 0.000005)   # the day has $0.000005 left: half a token
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert calls == [] and report["status"] == "stopped_budget"


def test_a_lesson_call_that_fails_does_not_undo_a_finished_step(tmp_path):
    """The owner denied the reply, the step finished, then the call that asks for the lesson is declined."""
    reply = {"summary": "1 email.", "items": [{"email_id": 1, "category": "complaint", "actions": [
        {"tool": "send_email", "args": {"to": "priya.raman@example.com", "subject": "Re: Tubeless conversions?", "body": "We will refund you."}}]}]}
    script = [
        NS(content=[NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})], usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text=json.dumps(reply))], usage=NS(input_tokens=200, output_tokens=50), stop_reason="end_turn"),
        NS(content=[], usage=NS(input_tokens=80, output_tokens=0), stop_reason="refusal"),
    ]
    ctx, orch, calls = _real_world(tmp_path, script)
    ctx.toolbox.approver = DenyAll()
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert len(calls) == 3                                                  # the lesson call happened and was declined
    assert report["status"] == "done" and report["done"] == ["inbox-triage"]
    assert ctx.ledger.events(kind="email_triaged") and ctx.ledger.events(kind="learn_skipped")
    assert ctx.memory.recall("inbox-triage") == {}


class DenyAll:
    who = "test"

    def decide(self, tool, args):
        return Decision("deny", "no")


def _deny_then(tmp_path, lesson):
    """One triage step whose reply the owner denies, then `lesson` as the model's answer to the lesson call."""
    reply = {"summary": "1 email.", "items": [{"email_id": 1, "category": "complaint", "actions": [
        {"tool": "send_email", "args": {"to": "priya.raman@example.com", "subject": "Re: Tubeless conversions?", "body": "We will refund you."}}]}]}
    script = [
        NS(content=[NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})], usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text=json.dumps(reply))], usage=NS(input_tokens=200, output_tokens=50), stop_reason="end_turn"),
    ] + ([lesson] if lesson else [])
    ctx, orch, calls = _real_world(tmp_path, script)
    ctx.toolbox.approver = DenyAll()
    return ctx, orch, calls


def test_a_budget_stop_in_the_lesson_call_still_counts_the_step_as_done(tmp_path):
    lesson = NS(content=[NS(type="text", text='{"notes": [{"key": "x", "va')], usage=NS(input_tokens=80, output_tokens=2900), stop_reason="max_tokens")
    ctx, orch, calls = _deny_then(tmp_path, lesson)
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}, {"agent": "follow-up", "task": "chase"}])
    assert report["status"] == "stopped_budget"
    assert report["done"] == ["inbox-triage"] and report["left_undone"] == ["follow-up"]
    assert len(ctx.ledger.events(kind="run_end")) == 1


def test_any_error_in_the_lesson_call_is_logged_and_skipped(tmp_path):
    ctx, orch, calls = _deny_then(tmp_path, None)          # no scripted lesson: the fake client raises IndexError
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert report["status"] == "done" and "IndexError" in ctx.ledger.events(kind="learn_skipped")[0]["payload"]["why"]
    assert len(ctx.ledger.events(kind="run_end")) == 1


def test_an_unexpected_error_in_a_step_still_ends_the_run(tmp_path):
    ctx, orch, calls = _real_world(tmp_path, [])            # the first model call fails with an IndexError
    report = orch.run_job("t#1", "2031-03-10T08:00", [{"agent": "inbox-triage", "task": "triage"}])
    assert report["status"] == "failed" and "IndexError" in ctx.ledger.events(kind="run_error")[0]["payload"]["error"]
    assert len(ctx.ledger.events(kind="run_start")) == len(ctx.ledger.events(kind="run_end")) == 1


def test_a_plan_cut_off_by_the_budget_is_a_budget_stop(tmp_path):
    script = [NS(content=[NS(type="text", text='{"steps": [{"age')], usage=NS(input_tokens=50, output_tokens=2990), stop_reason="max_tokens")]
    ctx, orch, calls = _real_world(tmp_path, script)
    report = orch.run_goal("goal#1", "Triage the inbox")
    assert calls[0]["max_tokens"] == 3000 < 16000 and report["status"] == "stopped_budget"
    assert not ctx.ledger.events(kind="handoff")


def test_a_failed_goal_still_reports_the_steps_that_finished(tmp_path):
    """Step 1 sends its email, then step 2's model call is declined: the report must not say nothing was done."""
    plan = {"steps": [{"agent": "inbox-triage", "task": "triage"}, {"agent": "follow-up", "task": "chase"}]}
    reply = {"summary": "1 email.", "items": [{"email_id": 1, "category": "question", "actions": [
        {"tool": "send_email", "args": {"to": "priya.raman@example.com", "subject": "Re: Tubeless conversions?", "body": "Yes we do."}}]}]}
    script = [
        NS(content=[NS(type="text", text=json.dumps(plan))], usage=NS(input_tokens=50, output_tokens=20), stop_reason="end_turn"),
        NS(content=[NS(type="tool_use", id="tu_1", name="list_unread_emails", input={})], usage=NS(input_tokens=100, output_tokens=10), stop_reason="tool_use"),
        NS(content=[NS(type="text", text=json.dumps(reply))], usage=NS(input_tokens=200, output_tokens=50), stop_reason="end_turn"),
        NS(content=[], usage=NS(input_tokens=80, output_tokens=0), stop_reason="refusal"),
    ]
    ctx, orch, calls = _real_world(tmp_path, script)
    db = ctx.sandbox.crm()
    db.execute("INSERT INTO quotes (id, customer, email, item, amount_cents, sent_on, status, last_reply_on) VALUES (7,'Priya Raman','priya.raman@example.com','Wheel truing',4000,'2031-03-01','sent',NULL)"); db.commit(); db.close()
    report = orch.run_goal("goal#1", "Triage, then chase quotes")
    assert len(outbox(ctx)) == 1 and report["status"] == "failed"
    assert report["done"] == ["inbox-triage"] and report["left_undone"] == ["follow-up"]
