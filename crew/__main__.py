"""Command line: demo, run-due, run, log."""
import argparse
import sys

from .app import ROOT, build
from .demo import run_demo
from .ledger import Ledger, format_row
from .tools import CliApprover
from .transcript import render


def main(argv=None):
    ap = argparse.ArgumentParser(prog="crew", description="Kestrel Cycles crew demo (fictional data, local sandbox only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="replay two fictional days with the scripted model")
    for name in ("run-due", "run"):
        p = sub.add_parser(name)
        p.add_argument("--now", required=True, help="timestamp YYYY-MM-DDTHH:MM (the clock is yours, not the machine's)")
        p.add_argument("--sandbox", default=str(ROOT / "sandbox" / "demo"))
        p.add_argument("--model", choices=["scripted", "real"], default="scripted")
        p.add_argument("--interactive", action="store_true", help="ask a person at the terminal to approve each write")
        if name == "run":
            p.add_argument("--goal", required=True)
    lg = sub.add_parser("log", help="read the ledger back")
    lg.add_argument("--db", default=str(ROOT / "sandbox" / "demo" / "ledger.db"))
    lg.add_argument("--run", help="only this run id")
    args = ap.parse_args(argv)

    if args.cmd == "demo":
        run_demo()
        return 0
    if args.cmd == "log":
        led = Ledger(args.db)
        for e in led.events(run_id=args.run):
            print(format_row(e))
        return 0
    approver = CliApprover() if args.interactive else None
    ctx, orch, sched = build(args.sandbox, mode=args.model, approver=approver,
                             listener=lambda e: [print(l) for l in render(e)])
    ctx.ledger.now = args.now
    if args.cmd == "run-due":
        print(f"{len(sched.run_due(args.now))} job(s) ran")
    else:
        orch.run_goal(f"goal@{args.now}", args.goal)
    return 0


if __name__ == "__main__":
    sys.exit(main())
