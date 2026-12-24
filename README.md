# crew-demo

**A small team of AI agents that does the work, checks it, and asks before anything goes out.**

![Three robots write at a desk while a person checks a page. One draft is approved, one is edited, weak work goes back, and the run stops once its budget is spent.](docs/demo.gif)

*Parts of the real output of `make demo`, slowed down; `...` marks cuts. Drawings and captions added.*

> **This is a demo.** The bike shop is made up, the AI model is a script with fixed answers, and a rules file plays the owner. It has not run in production.

- **Asks first.** Every email, CRM change or post needs approval for that exact call.
- **Checks the work.** A draft that fails a check goes back once, with the reason.
- **Remembers.** What the owner changed on Monday is used on Tuesday.
- **Stops once the budget is spent** and says what it did not finish. One call can go slightly over.

## Try it

```sh
git clone https://github.com/joshuavivo/crew-demo.git
cd crew-demo
make demo
```

Needs Python 3.11+. Nothing else to install.

## More detail

Click a line to open it.

<details>
<summary><a name="on-a-mac"></a><b>On a Mac</b></summary>

The `python3` that comes with a Mac is older than 3.11. With a newer one installed, name it: `make demo PYTHON=python3.14`.

</details>

<details>
<summary><a name="run-the-tests"></a><b>Run the tests</b></summary>

`make demo` is the same as `python3 -m crew demo`. It replays two fictional days in about a tenth of a second and prints a transcript. The tests need pytest:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest
```

</details>

<details>
<summary><a name="the-log"></a><b>The log</b></summary>

Everything is logged, and the database refuses edits and deletes to the log. See [Limits](#limits-and-what-this-does-not-do).

</details>

<details>
<summary><a name="background"></a><b>Background</b></summary>

A small multi-agent system you can watch run: a head-of-staff agent plans the work, hands it to three specialist agents that each follow a written skill file, checks what they hand back, and lets nothing be sent or changed until a person (in the demo, a policy file standing in for one) approves that exact call. It also has the pieces an agent needs once it has to keep running: a scheduler with retries, an append-only activity log, cost limits and a small memory.

> **Honest label.** This is a demo on a fictional company (Kestrel Cycles, a made-up bike-repair chain, all names and data invented, all addresses at example.com). It has not run in production and has not served a real user. By default the "model" is a **scripted stand-in** that replays fixture answers, so the demo needs no API key and no network and produces the same run every time. A real-model mode exists but has only been tested with a fake client. See [Limits](#limits-and-what-this-does-not-do).

</details>

<details>
<summary><a name="what-you-will-see"></a><b>What you will see</b></summary>

`python3 -m crew demo` prints these sections, in order:

1. **SETUP**: the sandbox folder and the budget.
2. **DAY 1, Monday 2031-03-10**: scheduler ticks at 08:00, 08:30, 09:00, 09:05 and 12:00.
   - 08:00 inbox triage: four customer emails sorted, three drafts proposed. The shop owner (played by `policy.toml`) **approves** one, **edits then approves** one (the edit is a new request with its own call hash) and **denies** one. The agent then writes two notes to its memory.
   - 08:30 daily briefing: nothing happened yesterday, so it makes no model call.
   - 09:00 quote follow-up: a simulated CRM outage fails the job; the scheduler schedules a retry 5 minutes later.
   - 09:05 the retry runs. The head of staff **rejects** the first draft (one email lacks the quote number), sends it back once, and the redone draft passes.
   - 12:00 triage again: no new mail, no model call.
3. **DAY 2, Tuesday 2031-03-11**: the scheduler machine was off until 13:30. One tick catches up: the morning briefing, the follow-up, and triage (two missed slots, **run once**). The triage agent **recalls the notes from day 1** and its drafts no longer promise dates.
4. At 15:30 the owner types a goal. The head of staff plans two steps, runs the first, hits the **daily budget**, stops cleanly and reports the second as not done.
5. **SUMMARY**, counted from the ledger.

An excerpt (copied from the scripted demo's output; `...` marks cuts; a test checks that every line here appears in the real output):

<!-- transcript-excerpt -->
```text
-- scheduler tick 2031-03-10T08:00  (python -m crew run-due --now 2031-03-10T08:00)
RUN inbox-triage@2031-03-10T08:00#1  (scheduled job inbox-triage@2031-03-10T08:00#1)
  plan: inbox-triage: Triage the unread customer emails and draft replies.
  head of staff hands inbox-triage the task: Triage the unread customer emails and draft replies.
  inbox-triage loads skills/inbox-triage/SKILL.md (sha256 446f386130f7)
    model call 2031-03-10T08:00|a1|t0: 900 in, 70 out, est $0.0025
    read tool list_unread_emails
    model call 2031-03-10T08:00|a1|t1: 2000 in, 420 out, est $0.0082
  check inbox-triage (attempt 1): PASSED
  approval needed: send_email -> priya.raman@example.com  [call 6292961f810f]
    APPROVED by policy-file
    ran send_email on call 6292961f810f: queued in sandbox/outbox.jsonl (nothing is sent anywhere)
  approval needed: send_email -> marcus.hale@example.com  [call b69099a9bf1d]
    EDITED by policy-file: remove the promised date, say the shop will confirm (call b69099a9bf1d replaced by 73b11d72e805)
  approval needed (edited version): send_email -> marcus.hale@example.com  [call 73b11d72e805]
    APPROVED by policy-file: remove the promised date, say the shop will confirm
    ran send_email on call 73b11d72e805: queued in sandbox/outbox.jsonl (nothing is sent anywhere)
  approval needed: send_email -> elena.petrova@example.com  [call 6d8831c9f1a5]
    DENIED by policy-file: no free work offered by email; the owner will phone her
    model call 2031-03-10T08:00|learn: 900 in, 120 out, est $0.0030
  memory[inbox-triage] no-date-promises: Owner edits out any promised pickup or completion date. Say the shop will confirm after...
  memory[inbox-triage] no-free-work: Owner denies replies that offer free work or refunds by email. For complaints, say the ...

...
-- scheduler tick 2031-03-10T09:00  (python -m crew run-due --now 2031-03-10T09:00)
RUN quote-follow-up@2031-03-10T09:00#1  (scheduled job quote-follow-up@2031-03-10T09:00#1)
  plan: follow-up: Chase quotes that have had no reply.
  head of staff hands follow-up the task: Chase quotes that have had no reply.
  ERROR ToolError: find_stale_quotes: the CRM database is unavailable (simulated outage)
  report: failed. Steps done: none. Left undone: follow-up. 0 tokens, est $0.0000
  scheduler: quote-follow-up slot 2031-03-10T09:00 attempt 1 FAILED (find_stale_quotes: the CRM database is unavailable (simul...); retry at 2031-03-10T09:05

-- scheduler tick 2031-03-10T09:05  (python -m crew run-due --now 2031-03-10T09:05)
RUN quote-follow-up@2031-03-10T09:00#2  (scheduled job quote-follow-up@2031-03-10T09:00#2)
  plan: follow-up: Chase quotes that have had no reply.
  head of staff hands follow-up the task: Chase quotes that have had no reply.
  follow-up loads skills/follow-up/SKILL.md (sha256 a645fe4b8999)
    model call 2031-03-10T09:00|a1|t0: 800 in, 60 out, est $0.0022
    read tool find_stale_quotes
    model call 2031-03-10T09:00|a1|t1: 1200 in, 250 out, est $0.0049
  check follow-up (attempt 1): REJECTED
    - quote 102: email must mention the item and 'quote #102'
  sent back to follow-up once with the reasons
  follow-up loads skills/follow-up/SKILL.md (sha256 a645fe4b8999)
    model call 2031-03-10T09:00|a2|t0: 1000 in, 60 out, est $0.0026
    read tool find_stale_quotes
    model call 2031-03-10T09:00|a2|t1: 1300 in, 260 out, est $0.0052
  check follow-up (attempt 2): PASSED

...
  scheduler: inbox-triage was missed 2 time(s); running slot 2031-03-11T12:00 once, closing 2031-03-11T08:00 without running it
RUN inbox-triage@2031-03-11T12:00#1  (scheduled job inbox-triage@2031-03-11T12:00#1)
  plan: inbox-triage: Triage the unread customer emails and draft replies.
  head of staff hands inbox-triage the task: Triage the unread customer emails and draft replies.
  inbox-triage loads skills/inbox-triage/SKILL.md (sha256 446f386130f7)
  inbox-triage recalls notes from earlier runs: no-date-promises, no-free-work

...
  BUDGET STOP (per-day): $0.0369 spent of $0.0350. Not done: daily-briefing
== SUMMARY (counted from the ledger) ==
  approvals: 12 approved as drafted, 1 edited then approved, 1 denied
  rejected-and-redone steps: 1
  job attempts that failed and were retried: 1
  missed jobs caught up once: 1
  budget stops: 1
  notes written: 2, recalled in later runs: 2
  ledger rows: 159; model calls: 16; 21270 tokens, est $0.0655 in total
  read the whole run back with: python -m crew log --db sandbox/demo/ledger.db
```
<!-- /transcript-excerpt -->

Read any run back later with `python3 -m crew log --db sandbox/demo/ledger.db [--run <run id>]`. Replay a single tick on the demo's saved state with `python3 -m crew run-due --now 2031-03-12T08:00`.

</details>

<details>
<summary><a name="how-it-fits-together"></a><b>How it fits together</b></summary>

```text
                 schedule.toml (cron-like table)           owner goal
                          |                                    |
                          v                                    v
                 crew/schedule.py  --run-due(now)-->   crew/orchestrator.py   (head of staff)
                 catch-up once, retry                   1. plan  2. hand off  3. check  4. act  5. report
                 with backoff, give up                      |            ^
                                                            v            | proposal (JSON)
                                       skills/<name>/SKILL.md  --->  crew/agents.py  (specialists: read and propose only)
                                                                         |
                          model: scripted (default) or Claude            | reads
                                                            v            v
              approved write  <--- approval ---  crew/tools.py: reads run freely, writes go through the gate
              (sandbox/ files only)   person, CLI                (crew/vendor/agent_permission_gate)
                                      or policy.toml
   every step above appends a row to crew/ledger.py (SQLite, UPDATE and DELETE refused by triggers)
   per-agent notes live in crew/memory.py (never customer email text); the budget meter reads the ledger
```

The three specialists and what each skill file says (`skills/<name>/SKILL.md`: when to use, steps, never, needs approval, acceptance rule, output):

| Specialist | Does | Check the head of staff runs before anything is sent |
|---|---|---|
| `inbox-triage` | sorts unread customer emails, drafts replies | every email covered once, valid category, replies go to the sender, under 120 words, spam gets no reply |
| `follow-up` | finds quotes with no reply after 3 days in the CRM, drafts a nudge | the set of quotes equals what the CRM calls stale, each email names the item and `quote #id` |
| `daily-briefing` | summarises yesterday for the owner | the counts equal what the activity log says, number for number |

The checks are ordinary Python against the CRM and the ledger, not a second model's opinion. A failed check sends the work back once with the reasons; a second failure fails the step and nothing is acted on.

</details>

<details>
<summary><a name="how-the-approval-gate-works"></a><b>How the approval gate works</b></summary>

Specialists never call a write tool. They return proposals. After a proposal passes its check, the orchestrator submits each action to [agent-permission-gate](https://github.com/joshuavivo/agent-permission-gate), which holds the exact arguments for that request until a person decides. Approve runs those held arguments once. Deny leaves no effect. Edit closes the old request and opens a new one for the edited arguments, so the person approves what will run, not what was first proposed. Each decision lands in the ledger with the call's argument hash before the tool runs.

How the gate is reused: it is **vendored, unmodified**, in `crew/vendor/agent_permission_gate/` (MIT, same author), with its commit and file hash in `SOURCE.md` there. It is vendored rather than installed because the upstream repo is a single file with no package to install, and this demo should run from a plain clone. The decision layer around it (`PolicyApprover` for the policy file, `CliApprover` for a person at the terminal) is in `crew/tools.py`.

To play the owner yourself, add `--interactive` to `run` or `run-due`: the terminal asks approve, deny or edit for each write instead of reading `policy.toml`. This is meant for real mode. The scripted model only has answers for the demo's own timeline, so if you change a decision there, later fixtures (for example the briefing's counts) can stop matching the ledger and the check will reject them.

</details>

<details>
<summary><a name="switching-to-a-real-model"></a><b>Switching to a real model</b></summary>

Run the demo once first, so `sandbox/demo` exists with the fictional CRM in it.

```sh
python3 -m pip install anthropic
export ANTHROPIC_API_KEY=...          # your key, your cost
python3 -m crew run --model real --interactive --now 2031-03-12T10:00 --goal "Triage the inbox"
```

**This path has not been run against the live API.** What is and is not known:

- **What runs:** the default model is `claude-sonnet-5-5` (set in `crew.toml`), called through the official SDK's Messages API with tool use. The same skill files become the system prompt, and the same checks, approvals, ledger and budget apply.
- **What is tested, with a fake client only:** the request shape, the tool-result round trip, thinking blocks sent back unchanged on the next turn, an answer cut off at the model's `max_tokens`, stopped by the context window or declined (`refusal`) failing the run with its cost still logged, and an answer cut short by the budget ending as a budget stop, which the scheduler does not retry. Whether a live model follows the skills well enough to pass the checks is unknown.
- **Cost:** `max_tokens` is 16000 because the model's thinking counts against it, and each call asks for no more output than the budget has left. With the demo's limits ($0.03 a run) the first call gets at most 3,000 output tokens and later calls less, likely too little for a model that thinks first, so raise `per_run_usd` and `per_day_usd` in `crew.toml` before a real run. The rates in `crew.toml` are claude-sonnet-5-5's list prices as of December 2026, without caching or batch discounts; change them if you change the model.

</details>

<details>
<summary><a name="limits-and-what-this-does-not-do"></a><b>Limits and what this does not do</b></summary>

- **The default model is a script.** The demo shows the harness (planning, checks, approval, scheduling, logging, budgets, memory), not that a model can do the work. The checks and gate are real code; the answers they judge are fixtures.
- **The checks test structure and facts, not quality.** They verify recipients, coverage, counts and required references against the CRM and the ledger. They do not judge tone, accuracy of free text, or whether a reply is a good idea. The owner's approval does that.
- **The gate is a convention inside one process, not a security boundary.** Code running in the same process can reach the gate. A real deployment would put the approval step in a separate process the model cannot execute in. See [SECURITY.md](SECURITY.md).
- **Retries are not exactly-once.** If a job fails after some actions ran, the retry re-checks the CRM and inbox state; triage marks each email and follow-up marks each quote only after its actions finish, but a crash between a send and its mark can repeat one action.
- **The clock is yours.** Time is an input (`--now`). There is no daemon; something else would need to call `run-due` every minute.
- **Costs are estimates.** The budget is checked before each call and a real call may only ask for as much output as the budget has left, so one call can overshoot a limit by its input cost. Rates in `crew.toml` are list prices from December 2026 and will go stale.
- **The ledger and the notes are tamper-evident to ordinary code, not tamper-proof.** Triggers refuse UPDATE and DELETE on the activity log and on the memory notes; anyone who can edit the file can drop the triggers. (A memory file made without the triggers gets them the next time it is opened.)
- **One process, one SQLite file each for CRM, ledger and memory.** No concurrency control, no multi-user approval, no authentication.
- **No real integrations.** "Send email", "update CRM" and "post to chat" write to files and SQLite in `sandbox/`. Nothing leaves the machine.
- **Small by design.** About 1,300 lines of source (counting blanks and docstrings, excluding tests, fixtures and the vendored gate). No framework, no vector store, no prompt-injection filter beyond the gate.

</details>

<details>
<summary><a name="layout"></a><b>Layout</b></summary>

```text
crew/orchestrator.py   plan, hand off, check, act, learn, report
crew/agents.py         specialists, skill loading, the three acceptance checks
crew/tools.py          sandbox tools, approval layer, policy and CLI approvers
crew/schedule.py       cron table, catch-up, retry with backoff
crew/ledger.py         append-only SQLite log
crew/memory.py         per-agent notes
crew/model.py          scripted model, Claude model, cost meter
crew/demo.py           the two fictional days
skills/                the three written skills
fixtures/script.json   scripted model answers (the stand-in)
policy.toml            the stand-in owner's approve, deny and edit rules
schedule.toml          the job table      crew.toml   limits and rates
```

See [DESIGN.md](DESIGN.md) for decisions and trade-offs.

</details>

<details>
<summary><a name="license"></a><b>License</b></summary>

MIT. See [LICENSE](LICENSE). The vendored gate keeps its own copy of the same licence.

</details>

## Credit

Architected and directed by Joshua Vivo (Shadow Vivo LLC), built with AI assistance (Claude). The design and the judgment are mine.
