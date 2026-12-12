# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.1.0 (unreleased)

First version: a head-of-staff orchestrator, three specialists that follow written skill files, a scheduler with
one catch-up run and retries with backoff, an approval gate on every write (vendored agent-permission-gate), an
append-only SQLite activity log, per-run and per-day cost limits, and per-agent notes. Default mode is a scripted
stand-in for the model; real mode uses the Claude Messages API and has been tested with a fake client only.

### Corrections to the commit history
- Commit eb9556d says the budgets "drop by the same factor" as the rates. They do not: the rates went down by a
  third (x0.667), and the budgets went from 0.04 to 0.03 a run (x0.75) and 0.05 to 0.035 a day (x0.70). They were
  chosen so the demo stops at the same point, and it does: only the dollar figures in its transcript changed. That
  commit's "with the date it was read" also overstates it: `crew.toml` gives the month, December 2026.
- Commits before ad4889f contain a build log and a screen-recording outline. They were working notes, not part of the
  demo, and ad4889f took them out of the tree. The history is kept as it happened rather than rewritten.
