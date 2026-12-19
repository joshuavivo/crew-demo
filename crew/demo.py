"""Replays two fictional days at Kestrel Cycles (a made-up bike-repair chain) in scripted mode."""
import shutil
from pathlib import Path

from .app import ROOT, build
from .tools import Faults
from .transcript import render

QUOTES = [  # id, customer, email, item, amount in cents, sent_on, status, last_reply_on
    (101, "Hana Brooks", "hana.brooks@example.com", "wheel true and brake service", 8500, "2031-03-05", "sent", None),
    (102, "Omar Lindqvist", "omar.l@example.com", "e-bike battery replacement", 42000, "2031-03-06", "sent", None),
    (103, "Tess Okafor", "tess.okafor@example.com", "full tune-up", 12000, "2031-03-08", "sent", None),
    (104, "Jonas Weber", "jonas.weber@example.com", "new saddle and fit", 16000, "2031-03-04", "sent", "2031-03-07"),
]
EMAILS = [  # id, received_at, sender, subject, body
    (1, "2031-03-10T07:15", "priya.raman@example.com", "Tubeless conversions?",
     "Hi, do you convert road wheels to tubeless, and roughly how long does it take? Thanks, Priya"),
    (2, "2031-03-10T07:30", "marcus.hale@example.com", "Is my bike ready?",
     "Dropped my commuter off last week for the gear overhaul. Any idea when I can collect it? Marcus"),
    (3, "2031-03-10T07:40", "elena.petrova@example.com", "Chain snapped after tune-up",
     "My chain snapped two days after your tune-up and I was stuck miles from home. I expected better. Elena"),
    (4, "2031-03-10T07:50", "promo@example.com", "WIN a free cruise",
     "Congratulations, you have been selected for a free holiday cruise. Click here to claim your prize now."),
    (5, "2031-03-11T07:30", "sam.whitfield@example.com", "Rear derailleur",
     "Hello, has the rear derailleur on my gravel bike been sorted yet? Sam"),
    (6, "2031-03-11T07:45", "lena.fischer@example.com", "Saturday opening hours",
     "Are the shops open on Saturday afternoons? Lena"),
    (7, "2031-03-11T15:00", "ben.adeyemi@example.com", "Gift cards",
     "Do you sell gift cards for the Shop 2 location? Ben"),
    (8, "2031-03-11T15:10", "ines.moreau@example.com", "Rear light",
     "The rear light I bought last month stopped charging. Can you look at it? Ines"),
]


def seed(sandbox):
    db = sandbox.crm()
    db.executemany("INSERT INTO quotes (id, customer, email, item, amount_cents, sent_on, status, last_reply_on) VALUES (?,?,?,?,?,?,?,?)", QUOTES)
    db.executemany("INSERT INTO emails VALUES (?,?,?,?,?)", EMAILS)
    db.commit()
    db.close()


def summary(ledger):
    ev = ledger.events()
    n = lambda kind, **m: sum(1 for e in ev if e["kind"] == kind and all(e["payload"].get(k) == v for k, v in m.items()))
    usd, tokens = ledger.spent()
    edited = n('approval_decision', decision='edited')
    return [f"approvals: {n('approval_decision', decision='approved') - edited} approved as drafted, {edited} edited then approved, "
            f"{n('approval_decision', decision='denied')} denied",
            f"rejected-and-redone steps: {n('step_redo')}",
            f"job attempts that failed and were retried: {n('job_attempt')}",
            f"missed jobs caught up once: {n('catch_up')}",
            f"budget stops: {n('budget_stop')}",
            f"notes written: {n('memory_write')}, recalled in later runs: {n('memory_read')}",
            f"ledger rows: {len(ev)}; model calls: {n('model_call')}; {tokens} tokens, est ${usd:.4f} in total"]


def run_demo(root=None, out=print):
    root = Path(root or ROOT / "sandbox" / "demo")
    if root.exists():
        shutil.rmtree(root)   # the demo's own scratch folder, rebuilt on every run
    def listener(e):
        for line in render(e):
            out(line)
    faults = Faults({"find_stale_quotes": 1})
    ctx, orch, sched = build(root, listener=listener, faults=faults)
    seed(ctx.sandbox)
    led = ctx.ledger

    def tick(now):
        out(f"\n-- scheduler tick {now}  (python -m crew run-due --now {now})")
        if not sched.run_due(now):
            out("  nothing due")

    out("== SETUP: fictional company Kestrel Cycles (3 shops). Scripted model, sandbox folder, no network ==")
    out(f"  sandbox: sandbox/demo (CRM, outbox, channel log, ledger, memory). Daily budget ${ctx.cfg['budget']['per_day_usd']}, per-run ${ctx.cfg['budget']['per_run_usd']}")
    out("\n== DAY 1, Monday 2031-03-10 ==")
    for now in ("2031-03-10T08:00", "2031-03-10T08:30", "2031-03-10T09:00", "2031-03-10T09:05", "2031-03-10T12:00"):
        tick(now)
    out("\n== DAY 2, Tuesday 2031-03-11 (the scheduler machine was off from Monday 12:00 until 13:30) ==")
    tick("2031-03-11T13:30")
    led.now = "2031-03-11T15:30"
    out("\n-- owner types a goal at 15:30  (python -m crew run --goal \"...\" --now 2031-03-11T15:30)")
    orch.run_goal("goal@2031-03-11T15:30", "Triage anything new in the inbox, then give me a briefing on where we stand.")
    out("\n== SUMMARY (counted from the ledger) ==")
    for line in summary(led):
        out("  " + line)
    out(f"  read the whole run back with: python -m crew log --db sandbox/demo/ledger.db")
    led.close()
    return root
