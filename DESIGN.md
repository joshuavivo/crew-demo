# Design

This explains why the demo is shaped the way it is, what was traded away, and the objections a sceptical reader is likely to raise. It is reasoning written after the build, not a record of what was tried.

## What it is for

To show, on fictional data and in five minutes, the parts of an agent system that matter after the first demo: who decides what, what is checked, what is written down, what it costs, and what happens when a job fails or the machine is off. It is deliberately not a framework and not a model benchmark.

## Decisions

**Specialists propose, the orchestrator acts.** A specialist returns JSON (a summary plus the actions it wants). The head of staff checks that proposal first, and only then submits the actions through the gate. The alternative, letting a specialist call write tools during its loop, means a rejected-and-redone step could already have sent something. Cost: a specialist cannot react to the result of its own write inside one run.

**The model sits behind one function.** `complete(system, messages, tools, key) -> Response` is the only seam. The scripted model and the Claude model return the same shape, so every other line of code is identical in both modes. Messages use the Messages API block format (text, tool_use, tool_result) so the real path needs no translation layer in the agent loop.

**Scripted by default, with variants where it matters.** Fixtures are keyed by `agent|task|attempt|turn`. A fixture may have variants chosen by whether a string appears in the system prompt. That is used once, for memory: the day-2 draft is different when the day-1 notes are in the prompt, and a test deletes the notes to show the other branch. It makes "memory reaches the prompt" falsifiable, but it is still a script.

**Skills are the system prompt, not documentation.** Each `SKILL.md` has a small header (`tools:` the reads it may use, `actions:` the writes it may propose) and plain sections. The header is enforced by the tool box, the body is what the model reads, and its hash is logged on every load, so a run records which version of a skill it followed.

**Checks are plain Python against ground truth.** Triage is checked against the unread list, follow-up against the CRM's own stale query, the briefing against the activity log. A model cannot talk its way past them. They are narrow on purpose; see objection 2.

**The gate is reused, not reimplemented.** The approval semantics (held request, exact arguments, used once, edit means new request) come from agent-permission-gate, vendored unmodified because the upstream repo is one file with no installable package. The layer on top decides who approves.

**All scheduler state is ledger rows.** Settled slots, attempts and retry times are events. There is no mutable "last run" value to corrupt, and the same log answers "why did this run". Cost: the scheduler reads events to know its state, which is fine at demo scale and would want an index at any other.

**Time is an input.** `run_due(now)` never reads the machine clock, and the ledger stamps rows with the replay clock. That is what makes a two-day replay byte-identical, and it is also why there is no daemon.

**Catch-up runs the newest slot once.** For a job that sweeps "whatever is unread", running every missed slot would repeat the same work N times. The older slots are logged as collapsed. Not every job is like that (a job that must run for each date would need the opposite); this table only has sweeping jobs.

**Budgets read the ledger.** Estimated dollars come from usage numbers times the rates in `crew.toml`; per-run and per-day totals are sums over ledger rows. The check runs before each model call, so a stop is always between calls and the ledger stays consistent (every run has one start and one end). In real mode each call also asks for no more output than the budget has left, so a call can overshoot only by its input cost.

**Memory is notes, not transcripts.** Short facts per agent, latest row per key wins; like the ledger, the table refuses UPDATE and DELETE with triggers, so a correction is a newer row. The "no customer email text" rule is code: a note sharing a 25-character run with any stored email body is refused.

## Objections, and the honest answers

**1. "The scripted model makes this a puppet show."** Partly true, and the README says so first. What is real: the checks (they reject bad work; `tests/test_checks.py` hands them wrong recipients, missing quotes and false counts), the gate, the ledger, the scheduler, the budget and the memory plumbing. What is scripted: the model's answers. The demo therefore shows the harness, not that a model can do the job. Done: the label is at the top of the README, and the real-model class exists and is tested with a fake client. Not done: a live run, which needs a key and would cost money.

**2. "The orchestrator's check is trivial."** It is narrow, not trivial. It tests facts the system can verify (recipient, coverage, counts, a required reference, length) and nothing about tone or wisdom. A reply that is polite, correct on those points and wrong in substance passes; the owner's approval is the backstop for that. Done: tests cover seven kinds of bad triage output and four of bad follow-up output, plus fifteen wrong shapes of an answer for each (a missing id, args that is not an object, text where a list belongs) and eight for the briefing, which are rejected and sent back like any other bad work. Not done: any model-graded quality check, deliberately, because a second model's opinion is harder to trust than a deterministic rule.

**3. "The approval gate lives in the same process as the agent."** True. The agent code never receives an approve method, but a Python process can reach any object in it. That is a convention, not a boundary, and the gate's own README says the same. A real deployment would put the approver in another process or service. Not done here; stated in SECURITY.md.

**4. "Retries can repeat side effects."** True in one window: if a job fails after an email was approved and sent but before the CRM row or the triaged marker was written, the retry can propose it again. Mitigations present: each email is marked triaged, and each quote marked followed_up, right after its own actions. Not done: idempotency keys on the write tools. Listed under Limits.

**5. "The real-model path is untested."** Mostly true. It is tested with a fake client for request shape, tool-result round trip, JSON extraction and the full job loop, and it has not touched the live API. Unknown until someone runs it: whether a live model follows the skills closely enough to pass the checks, how often it needs the redo, and what a run costs. Done: JSON is extracted from fenced or chatty answers instead of failing the job; thinking blocks are kept and sent back unchanged; an answer that stops at `max_tokens`, the context window or `refusal` fails the run instead of being acted on, and its cost is logged first; an answer cut short by the budget cap is a budget stop, so the scheduler does not pay for it again; and a failed lesson call after a finished step is logged and skipped instead of failing the run. Not done: a live trial.

**Smaller ones.** The memory guard is a substring heuristic, so a paraphrase of an email would pass. The ledger triggers stop ordinary code, not someone who edits the file. Rates in `crew.toml` are one model's list prices on one date, so they go stale. The demo's calendar is in 2031 so nobody mistakes it for real data.

## What was left out on purpose

No framework, no vector store, no background daemon, no web UI, no real email or CRM connectors, no tool-use protocol beyond plain Python functions behind the gate, no multi-user approvals, no prompt-injection detection (the gate makes injected text irrelevant to approval but does not stop a bad draft being proposed).
