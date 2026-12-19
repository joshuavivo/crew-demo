# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.1.0 (unreleased)

First version: a head-of-staff orchestrator, three specialists that follow written skill files, a scheduler with
one catch-up run and retries with backoff, an approval gate on every write (vendored agent-permission-gate), an
append-only SQLite activity log, per-run and per-day cost limits, and per-agent notes. Default mode is a scripted
stand-in for the model; real mode uses the Claude Messages API and has been tested with a fake client only.

### Fixed
- The three acceptance checks no longer raise on an answer of the wrong shape (an item with no `quote_id` or
  `email_id`, a `send_email` with no `args`, `items` or `actions` that are not lists, a body that is not text, a
  briefing with no `counts`). Before, such an answer ended the run as `failed` and the scheduler retried the whole
  job, so the send-back-once path was skipped for exactly the slips a real model makes. Now each is returned as a
  problem and the specialist gets one redo with the reasons. A passed check also guarantees the shape the
  orchestrator reads when it performs actions. Nothing unsafe happened before: no action ran from a failed check.
  The scripted demo never makes these slips, so its transcript is unchanged.
- The memory `notes` table is now append-only in the database, like the ledger: two triggers abort UPDATE and
  DELETE. Before, "rows are only ever added" was a convention of the `Memory` class, and a test cleared the table
  with `DELETE`. The triggers are created if missing, so an existing sandbox file gains them when it is opened.
  The test that needed "day 2 without the notes" now swaps in an empty memory file instead of deleting rows.
- `update_crm` took a `note`, showed it to the approver, and then threw it away. It is now stored in a new nullable
  `note` column on the demo `quotes` table, written in the same UPDATE as the status. A sandbox file made before
  this gains the column the next time it is opened. The demo transcript is unchanged.

### Corrections to the commit history
- Commit eb9556d's message says the budgets drop by the same factor as the rates. They do not; the values in
  `crew.toml` are the ones that hold.
- Early commits contain working notes, removed in ad4889f.
