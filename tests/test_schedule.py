from datetime import datetime

from crew.ledger import Ledger
from crew.schedule import Cron, Scheduler

JOB = {"name": "j", "cron": "0 9 * * 1-5", "agent": "a", "task": "t", "retries": 3, "backoff_minutes": 5}


class Stub:
    """Stands in for the orchestrator: returns scripted statuses and records every run."""

    def __init__(self, *statuses):
        self.statuses, self.runs = list(statuses), []

    def run_job(self, run_id, slot, steps):
        self.runs.append((run_id, slot))
        s = self.statuses.pop(0) if self.statuses else "done"
        return {"status": s, "why": "boom", "done": [], "left_undone": []}


def make(tmp_path, *statuses, job=JOB):
    led = Ledger(tmp_path / "l.db")
    stub = Stub(*statuses)
    return Scheduler([job], stub, led), stub, led


def test_cron_matches_weekdays_and_lists():
    c = Cron("0 8,12 * * 1-5")
    slots = c.slots(datetime(2031, 3, 7, 0, 0), datetime(2031, 3, 11, 23, 59))   # Fri to Tue
    assert [s.strftime("%a %H") for s in slots] == ["Fri 08", "Fri 12", "Mon 08", "Mon 12", "Tue 08", "Tue 12"]


def test_nothing_runs_before_the_first_slot_and_a_slot_runs_once(tmp_path):
    s, stub, _ = make(tmp_path)
    assert s.run_due("2031-03-10T08:59") == []
    assert s.run_due("2031-03-10T09:00") == [("j", "2031-03-10T09:00", 1, "done")]
    assert s.run_due("2031-03-10T09:01") == [] and s.run_due("2031-03-10T09:30") == []
    assert len(stub.runs) == 1


def test_catch_up_after_downtime_runs_the_job_once_not_once_per_missed_slot(tmp_path):
    job = {**JOB, "cron": "0 8,12 * * *"}
    s, stub, led = make(tmp_path, job=job)
    s.run_due("2031-03-10T08:00")
    s.run_due("2031-03-12T13:00")                      # down for two days: 5 slots missed
    assert [r[1] for r in stub.runs] == ["2031-03-10T08:00", "2031-03-12T12:00"]
    assert len(led.events(kind="catch_up")) == 1
    assert len(led.events(kind="catch_up")[0]["payload"]["missed_slots"]) == 4
    assert s.run_due("2031-03-12T13:05") == []         # and not again


def test_a_failed_job_is_retried_with_backoff_then_gives_up_at_the_limit(tmp_path):
    s, stub, led = make(tmp_path, "failed", "failed", "failed", "failed")
    s.run_due("2031-03-10T09:00")                       # attempt 1 fails, retry at 09:05
    assert s.run_due("2031-03-10T09:04") == [] and len(stub.runs) == 1
    s.run_due("2031-03-10T09:05")                       # attempt 2 fails, backoff doubles: retry at 09:15
    assert [e["payload"]["retry_at"] for e in led.events(kind="job_attempt")] == ["2031-03-10T09:05", "2031-03-10T09:15"]
    s.run_due("2031-03-10T09:14"); assert len(stub.runs) == 2
    s.run_due("2031-03-10T09:15")                       # attempt 3 fails: limit reached
    gave_up = [e for e in led.events(kind="job_slot") if e["payload"]["status"] == "gave_up"]
    assert len(gave_up) == 1 and gave_up[0]["payload"]["attempts"] == 3 and gave_up[0]["payload"]["error"] == "boom"
    s.run_due("2031-03-10T10:00"); s.run_due("2031-03-10T23:00")
    assert len(stub.runs) == 3                          # no fourth attempt for that slot


def test_the_next_days_job_still_fires_after_a_job_gave_up_or_is_still_failing(tmp_path):
    s, stub, led = make(tmp_path, "failed")            # day 1: fails once, retry pending, never retried
    s.run_due("2031-03-10T09:00")
    s.run_due("2031-03-11T09:00")                       # day 2 slot arrives: old slot closed, new slot runs
    assert [r[1] for r in stub.runs] == ["2031-03-10T09:00", "2031-03-11T09:00"]
    assert [e["payload"]["status"] for e in led.events(kind="job_slot")] == ["superseded", "done"]


def test_stopped_by_budget_is_settled_and_not_retried(tmp_path):
    s, stub, _ = make(tmp_path, "stopped_budget")
    s.run_due("2031-03-10T09:00"); s.run_due("2031-03-10T09:10"); s.run_due("2031-03-10T10:00")
    assert len(stub.runs) == 1
