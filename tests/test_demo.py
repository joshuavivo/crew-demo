import socket
import subprocess
import sys
import time

import pytest

from crew.__main__ import main
from crew.app import ROOT
from crew.demo import run_demo
from crew.ledger import Ledger


def transcript(root):
    lines = []
    run_demo(root, out=lines.append)
    return "\n".join(lines) + "\n"


def test_a_scripted_run_is_identical_every_time_in_transcript_and_in_ledger(tmp_path):
    a, b = transcript(tmp_path / "a"), transcript(tmp_path / "b")
    assert a == b
    rows = lambda p: [r for r in Ledger(p / "ledger.db").db.execute("SELECT * FROM events ORDER BY id")]
    assert rows(tmp_path / "a") == rows(tmp_path / "b")


def test_the_command_line_demo_is_byte_identical_across_two_processes():
    run = lambda: subprocess.run([sys.executable, "-m", "crew", "demo"], cwd=ROOT, capture_output=True, check=True).stdout
    assert run() == run()


def test_demo_needs_no_network_and_is_fast(tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the demo tried to open a network socket")
    monkeypatch.setattr(socket, "socket", refuse)
    t = time.monotonic()
    transcript(tmp_path / "x")
    assert time.monotonic() - t < 10


def test_transcript_shows_every_behaviour_the_readme_promises(tmp_path):
    t = transcript(tmp_path / "x")
    for needle in ("== DAY 1", "== DAY 2", "plan:", "hands inbox-triage", "REJECTED", "sent back to follow-up once",
                   "APPROVED by", "DENIED by", "EDITED by", "(edited version)", "FAILED (find_stale_quotes",
                   "was missed 2 time(s); running slot 2031-03-11T12:00 once", "BUDGET STOP", "left undone: daily-briefing",
                   "recalls notes from earlier runs: no-date-promises", "== SUMMARY"):
        assert needle in t, needle


def test_everything_the_demo_writes_stays_in_its_sandbox_folder(tmp_path):
    root = tmp_path / "x"
    transcript(root)
    assert sorted(p.name for p in root.iterdir()) == ["channel.log", "crm.db", "ledger.db", "memory.db", "outbox.jsonl"]
    assert "@example.com" in (root / "outbox.jsonl").read_text()


def test_run_due_and_log_commands_work_on_the_state_the_demo_left_behind(tmp_path, capsys):
    root = tmp_path / "x"
    transcript(root)
    capsys.readouterr()
    assert main(["run-due", "--now", "2031-03-12T08:00", "--sandbox", str(root)]) == 0
    out = capsys.readouterr().out
    assert "nothing to do, no model call made" in out and "1 job(s) ran" in out
    assert main(["log", "--db", str(root / "ledger.db"), "--run", "goal@2031-03-11T15:30"]) == 0
    assert "budget_stop" in capsys.readouterr().out
