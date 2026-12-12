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
