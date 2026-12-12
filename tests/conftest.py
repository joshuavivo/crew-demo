import pytest

from crew.ledger import Ledger
from crew.tools import Faults, Sandbox, build_tools


class Scripted:
    """Test approver that returns queued decisions."""
    who = "test-approver"

    def __init__(self, *decisions):
        self.decisions, self.seen = list(decisions), []

    def decide(self, tool, args):
        self.seen.append((tool, args))
        return self.decisions.pop(0)


@pytest.fixture
def env(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    led.now = "2031-03-10T08:00"
    sb = Sandbox(tmp_path / "sb")
    return led, sb, build_tools(sb, led, Faults())


import json
from pathlib import Path
from types import SimpleNamespace as NS

from crew.app import ROOT, build
from crew.demo import EMAILS, QUOTES, seed
from crew.tools import Faults


def world(tmp_path, fixtures=None, faults=None, cfg_path=None, approver=None, model=None, seed_data=True):
    """A full crew in a temp sandbox, scripted model, policy-file approver, demo data."""
    events = []
    ctx, orch, sched = build(tmp_path / "w", listener=events.append, faults=faults, cfg_path=cfg_path,
                             fixtures_path=fixtures, approver=approver, model=model)
    if seed_data:
        seed(ctx.sandbox)
    return ctx, orch, sched, events


def outbox(ctx):
    return [json.loads(l) for l in ctx.sandbox.outbox.read_text().splitlines()] if ctx.sandbox.outbox.exists() else []


def fixtures():
    return json.loads((ROOT / "fixtures" / "script.json").read_text())


TICKS = ("2031-03-10T08:00", "2031-03-10T08:30", "2031-03-10T09:00", "2031-03-10T09:05", "2031-03-10T12:00", "2031-03-11T13:30")
