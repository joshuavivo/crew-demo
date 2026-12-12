"""The head of staff. Plans, hands work to specialists, checks each result against its acceptance rule
(and sends it back once if it fails), then performs the approved actions and writes a short report.

A specialist only proposes. Nothing is sent, changed or posted until the proposal passed the check and
a person approved that exact call.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from .agents import CHECKS, Skill, Specialist, has_work, parse_json
from .memory import MemoryRefused
from .model import BudgetExceeded, Meter, ScriptMiss, call_model, text_of
from .tools import ToolBox, ToolError


class StepFailed(Exception):
    pass


@dataclass
class Context:
    """Everything a run needs, built once per process."""
    cfg: dict
    ledger: object
    model: object
    meter: Meter
    toolbox: ToolBox
    memory: object
    tools: dict
    sandbox: object
    skills_dir: Path


class Orchestrator:
    def __init__(self, ctx):
        self.ctx = ctx
        names = sorted(p.name for p in Path(ctx.skills_dir).iterdir() if (p / "SKILL.md").exists())
        self.agents = {n: Specialist(Skill(ctx.skills_dir, n), ctx) for n in names}

    # -- entry points --

    def run_job(self, run_id, task_key, steps):
        """steps: [{"agent": str, "task": str}] from the schedule table."""
        return self._run(run_id, task_key, steps, f"scheduled job {run_id}")

    def run_goal(self, run_id, goal):
        led = self.ctx.ledger
        led.append(run_id, "run_start", "orchestrator", {"goal": goal})
        try:
            self.ctx.meter.check(run_id)
            system = ("You are the head of staff. Plan which specialist handles each step. Specialists: "
                      + ", ".join(self.agents) + '. Return {"steps": [{"agent": str, "task": str}]}.')
            resp = self._plan_call(run_id, system, goal)
            steps = parse_json(text_of(resp))["steps"]
            unknown = [s["agent"] for s in steps if s["agent"] not in self.agents]
            if unknown:
                raise StepFailed(f"plan names unknown specialists {unknown}")
        except BudgetExceeded as e:
            return self._stopped(run_id, e, [], [])
        except Exception as e:
            return self._failed(run_id, e)
        return self._run(run_id, f"goal-{led.now}", steps, goal, started=True)

    def _plan_call(self, run_id, system, goal):
        return call_model(self.ctx, run_id, "orchestrator", "plan", system, [{"role": "user", "content": goal}], [],
                          f"orchestrator|{run_id}|plan")

    # -- the run --

    def _run(self, run_id, task_key, steps, why, started=False):
        c, led = self.ctx, self.ctx.ledger
        if not started:
            led.append(run_id, "run_start", "orchestrator", {"why": why})
        led.append(run_id, "plan", "orchestrator", {"steps": [f"{s['agent']}: {s['task']}" for s in steps]})
        done = []
        for n, step in enumerate(steps):
            try:
                c.meter.check(run_id)
                agent = self._step(run_id, task_key, step)
            except BudgetExceeded as e:
                return self._stopped(run_id, e, done, [s["agent"] for s in steps[n:]])
            except ScriptMiss:              # a hole in the demo's fixtures is a bug in the demo: stop loudly
                raise
            except Exception as e:          # any other error ends the run as failed, so it still gets its run_end
                return self._failed(run_id, e, done, [s["agent"] for s in steps[n:]])
            done.append(step["agent"])      # the step's actions ran: it is done whatever the lesson call does
            if agent:
                try:
                    self._learn(run_id, task_key, agent)
                except BudgetExceeded as e:
                    return self._stopped(run_id, e, done, [s["agent"] for s in steps[n + 1:]])
        return self._finish(run_id, "done", done, [], "all steps done")

    def _step(self, run_id, task_key, step):
        c, led = self.ctx, self.ctx.ledger
        name = step["agent"]
        agent = self.agents[name]
        led.append(run_id, "handoff", "orchestrator", {"to": name, "task": step["task"]})
        if not has_work(name, c):
            led.append(run_id, "step_skipped", name, {"reason": "nothing to do, no model call made"})
            return None
        feedback = None
        for attempt in (1, 2):
            out = agent.run(run_id, task_key, step["task"], attempt, feedback)
            problems = CHECKS[name](out, c)
            led.append(run_id, "check", name, {"attempt": attempt, "passed": not problems, "problems": problems})
            if not problems:
                break
            if attempt == 1:
                led.append(run_id, "step_redo", name, {"why": problems})
                feedback = problems
        else:
            raise StepFailed(f"{name} failed its acceptance rule twice: {problems}")
        for item in out.get("items", []):
            for a in item.get("actions", []):
                c.toolbox.act(run_id, name, a["tool"], a["args"], agent.skill.writes)
            if "email_id" in item:   # marked only after its actions finished, so a retry does not redo it
                led.append(run_id, "email_triaged", name, {"email_id": item["email_id"]})
        led.append(run_id, "step_done", name, {"summary": out.get("summary", "")})
        return agent

    def _learn(self, run_id, task_key, agent):
        """Ask for lessons after an edit or denial. The step is already done: any error in the lesson call is logged
        as learn_skipped and the run goes on. A budget stop still stops the run, after this step."""
        try:
            self._learn_notes(run_id, task_key, agent)
        except (BudgetExceeded, ScriptMiss):
            raise
        except Exception as e:
            self.ctx.ledger.append(run_id, "learn_skipped", agent.name, {"why": f"{type(e).__name__}: {e}"})

    def _learn_notes(self, run_id, task_key, agent):
        led = self.ctx.ledger
        decisions = [e["payload"] for e in led.events(run_id=run_id, kind="approval_decision")
                     if e["agent"] == agent.name and e["payload"]["decision"] in ("edited", "denied")]
        if not decisions:
            return
        asked = [{k: d.get(k) for k in ("tool", "decision", "reason")} for d in decisions]
        for note in agent.learn(run_id, task_key, asked):
            try:
                self.ctx.memory.remember(agent.name, note["key"], note["value"], led.now[:10], self.ctx.sandbox.email_bodies())
                led.append(run_id, "memory_write", agent.name, {"key": note["key"], "value": note["value"]})
            except MemoryRefused as e:
                led.append(run_id, "memory_refused", agent.name, {"key": note["key"], "why": str(e)})

    # -- endings: every run_start gets exactly one run_end --

    def _stopped(self, run_id, e, done, undone):
        self.ctx.ledger.append(run_id, "budget_stop", "orchestrator", {"scope": e.scope, "spent": round(e.spent, 4), "limit": e.limit, "undone": undone})
        return self._finish(run_id, "stopped_budget", done, undone, str(e))

    def _failed(self, run_id, e, done=(), undone=()):
        self.ctx.ledger.append(run_id, "run_error", "orchestrator", {"error": f"{type(e).__name__}: {e}"})
        return self._finish(run_id, "failed", list(done), list(undone), str(e))

    def _finish(self, run_id, status, done, undone, why):
        led = self.ctx.ledger
        usd, tokens = led.spent(run_id=run_id)
        report = {"status": status, "done": done, "left_undone": undone, "why": why, "cost_usd": round(usd, 4), "tokens": tokens}
        led.append(run_id, "report", "orchestrator", report)
        led.append(run_id, "run_end", "orchestrator", {"status": status})
        return report
