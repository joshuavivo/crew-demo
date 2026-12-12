"""A tiny scheduler. Jobs live in a TOML table with a cron-like time. `run_due(now)` is safe to call as often
as you like, and a whole fictional day can be replayed by calling it with chosen timestamps.

All scheduler state is rows in the ledger (nothing is updated), so catch-up and retry survive a restart:

* a slot that was missed during downtime is run once, newest slot only, and the older ones are logged as collapsed;
* a failed run is retried with exponential backoff up to `retries` attempts, then reported as gave_up;
* a newer slot always fires, even if an older slot of the same job was still failing (the old one is closed as superseded).
"""
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

FMT = "%Y-%m-%dT%H:%M"
SETTLED = {"done", "gave_up", "superseded", "stopped_budget", "collapsed"}
LOOKBACK = timedelta(days=7)


def _field(spec, lo, hi):
    out = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/")
            step = int(s)
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-"))
        else:
            a = b = int(part)
        out |= set(range(a, b + 1, step))
    return out


class Cron:
    """Five fields: minute hour day-of-month month day-of-week (0=Sunday). Day-of-month and month must be *."""

    def __init__(self, expr):
        f = expr.split()
        if len(f) != 5 or f[2] != "*" or f[3] != "*":
            raise ValueError(f"unsupported cron {expr!r}: five fields, day-of-month and month must be *")
        self.minute, self.hour, self.dow = _field(f[0], 0, 59), _field(f[1], 0, 23), {d % 7 for d in _field(f[4], 0, 7)}

    def matches(self, t):
        return t.minute in self.minute and t.hour in self.hour and (t.isoweekday() % 7) in self.dow

    def slots(self, after, upto):
        """Scheduled times t with after < t <= upto, oldest first."""
        t = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        out = []
        while t <= upto:
            if self.matches(t):
                out.append(t)
            t += timedelta(minutes=1)
        return out


def load_jobs(path):
    jobs = tomllib.loads(Path(path).read_text())["job"]
    for j in jobs:
        Cron(j["cron"])   # fail early on a bad expression
    return jobs


class Scheduler:
    def __init__(self, jobs, orchestrator, ledger):
        self.jobs, self.orch, self.ledger = jobs, orchestrator, ledger

    def _events(self, kind, job):
        return [e["payload"] for e in self.ledger.events(kind=kind) if e["payload"].get("job") == job]

    def run_due(self, now):
        """Run whatever is due at `now`. Returns a list of (job, slot, attempt, status)."""
        led = self.ledger
        led.now = now
        t_now = datetime.strptime(now, FMT)
        starts = [e for e in led.events(kind="scheduler_start")]
        if not starts:
            led.append("scheduler", "scheduler_start", "scheduler", {})
            starts = [led.events(kind="scheduler_start")[0]]
        t_start = datetime.strptime(starts[0]["ts"], FMT)
        results = []
        due = []
        for j in self.jobs:
            settled = [datetime.strptime(p["slot"], FMT) for p in self._events("job_slot", j["name"]) if p["status"] in SETTLED]
            lo = max([t_start - timedelta(minutes=1), t_now - LOOKBACK] + settled)
            slots = Cron(j["cron"]).slots(lo, t_now)
            if slots:
                due.append((slots[-1], j, slots[:-1]))
        for slot_t, j, older in sorted(due, key=lambda d: (d[0], d[1]["name"])):
            r = self._run_slot(j, slot_t.strftime(FMT), [s.strftime(FMT) for s in older], now)
            if r:
                results.append(r)
        return results

    def _run_slot(self, job, slot, older, now):
        led, name = self.ledger, job["name"]
        attempts = [p for p in self._events("job_attempt", name) if p["slot"] == slot]
        tried = {p["slot"] for p in self._events("job_attempt", name)}
        for s in older:   # slots we never got to are closed, never run late; one that was still failing is "superseded"
            led.append("scheduler", "job_slot", "scheduler", {"job": name, "slot": s, "status": "superseded" if s in tried else "collapsed", "into": slot})
        if attempts:
            last = attempts[-1]
            if now < last["retry_at"]:
                led.append("scheduler", "job_wait", "scheduler", {"job": name, "slot": slot, "retry_at": last["retry_at"]})
                return None
            n = last["attempt"] + 1
        else:
            n = 1
            if older:
                led.append("scheduler", "catch_up", "scheduler", {"job": name, "ran_slot": slot, "missed_slots": older})
        run_id = f"{name}@{slot}#{n}"
        report = self.orch.run_job(run_id, slot, [{"agent": job["agent"], "task": job["task"]}])
        status = report["status"]
        if status == "failed":
            if n >= job.get("retries", 3):
                led.append("scheduler", "job_slot", "scheduler", {"job": name, "slot": slot, "status": "gave_up", "attempts": n, "error": report["why"]})
            else:
                wait = job.get("backoff_minutes", 5) * 2 ** (n - 1)
                retry_at = (datetime.strptime(now, FMT) + timedelta(minutes=wait)).strftime(FMT)
                led.append("scheduler", "job_attempt", "scheduler", {"job": name, "slot": slot, "attempt": n, "status": "failed", "retry_at": retry_at, "error": report["why"]})
        else:
            led.append("scheduler", "job_slot", "scheduler", {"job": name, "slot": slot, "status": "done" if status == "done" else status, "attempts": n})
        return (name, slot, n, status)
