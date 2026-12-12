# Walkthrough outline (5 to 7 minutes, screen share)

An outline to record in your own words. It lists what to run, what appears, and the one thing each part shows. It is not a script. Terminal at the repo root, font large, `python3 -m crew demo` already run once so `sandbox/demo` exists.

**The first thing on screen must state that this is a demo on fictional data.** Open on the README's honest-label box and say that before anything else: fictional company, scripted model, not run in production.

| Time | Run | On screen | What it shows |
|---|---|---|---|
| 0:00 | `head -12 README.md` | the two-sentence summary and the honest label | Framing: fictional data, scripted model by default, nothing real is sent |
| 0:40 | `cat skills/follow-up/SKILL.md` | a plain markdown skill: steps, never, needs approval, acceptance rule | The agent's job is written down in a file a non-engineer can read and change |
| 1:20 | `cat schedule.toml` then `cat policy.toml` | a cron-like job table; the stand-in owner's rules | Jobs run on a schedule; the owner's yes, no and edit are data here, a person in real use |
| 2:00 | `python3 -m crew demo` | the full transcript scrolls (about a tenth of a second); scroll back to the top | One command, same run every time |
| 2:20 | scroll to Day 1 08:00 | triage: three drafts, one APPROVED, one EDITED then APPROVED (new call hash), one DENIED; two memory notes written | Nothing is sent until a person approves that exact call; an edit is a new request |
| 3:20 | scroll to 09:00 and 09:05 | outage, retry scheduled; REJECTED draft, sent back once, PASSED on the redo | A failed job is retried with backoff; the head of staff checks work against the CRM before anything is proposed to the owner |
| 4:00 | scroll to Day 2 13:30 | "was missed 2 time(s); running ... once"; "recalls notes from earlier runs" | Downtime is caught up once, and what was learned on day 1 shows up on day 2 |
| 4:40 | scroll to the 15:30 goal | plan of two steps, BUDGET STOP, "Left undone: daily-briefing" | The cost limit stops the run cleanly and says what it did not do |
| 5:10 | `python3 -m crew log --run 'quote-follow-up@2031-03-10T09:00#2' \| head -20` | one run read back row by row | Every model call, tool call, check and approval is in an activity log |
| 5:40 | `python3 -c "import sqlite3;sqlite3.connect('sandbox/demo/ledger.db').execute('DELETE FROM events')"` | `IntegrityError: ledger is append-only: DELETE refused` | The log cannot be edited by ordinary code |
| 6:00 | `head -2 sandbox/demo/outbox.jsonl` | the "sent" emails are lines in a local file | Nothing left the machine |
| 6:15 | `python3 -m pytest` | the suite passes in about a second | The behaviours above each have a test |
| 6:30 | open README, scroll to "Limits and what this does not do" | the limits list | Close on what it is not: a scripted model, a convention-level gate, estimates for cost |

Things to have ready if asked: the real-model switch is in the README (`--model real`), it has only been run against a fake client; the approval gate is the separate public repo joshuavivo/agent-permission-gate, vendored here unmodified.
