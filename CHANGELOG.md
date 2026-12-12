# Changelog

All notable changes to this project are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## 0.1.0 (unreleased)

First version: a head-of-staff orchestrator, three specialists that follow written skill files, a scheduler with
one catch-up run and retries with backoff, an approval gate on every write (vendored agent-permission-gate), an
append-only SQLite activity log, per-run and per-day cost limits, and per-agent notes. Default mode is a scripted
stand-in for the model; real mode uses the Claude Messages API and has been tested with a fake client only.
