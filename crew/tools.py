"""Tools. Reads run freely. Every write goes through the permission gate and waits for a person.

All "writes" land in a local sandbox folder (a SQLite file and two text files). Nothing here talks to
a network: "send email" appends a line to outbox.jsonl.
"""
import copy
import hashlib
import json
import sqlite3
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .vendor.agent_permission_gate.gate import Gate, Rejected


class ToolError(Exception):
    """A tool failed (for example the demo CRM is unavailable). The job fails and may be retried."""


def args_hash(args):
    return hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()[:12]


@dataclass
class Faults:
    """Demo switch: make a named tool fail N times, to show retries."""
    remaining: dict = field(default_factory=dict)

    def trip(self, name):
        if self.remaining.get(name, 0) > 0:
            self.remaining[name] -= 1
            raise ToolError(f"{name}: the CRM database is unavailable (simulated outage)")


class Sandbox:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.crm_path = self.root / "crm.db"
        self.outbox = self.root / "outbox.jsonl"
        self.channel = self.root / "channel.log"

    def crm(self):
        db = sqlite3.connect(str(self.crm_path))
        db.row_factory = sqlite3.Row
        db.executescript(
            "CREATE TABLE IF NOT EXISTS quotes (id INTEGER PRIMARY KEY, customer TEXT, email TEXT, item TEXT, "
            "amount_cents INTEGER, sent_on TEXT, status TEXT, last_reply_on TEXT);"
            "CREATE TABLE IF NOT EXISTS emails (id INTEGER PRIMARY KEY, received_at TEXT, sender TEXT, "
            "subject TEXT, body TEXT);")
        if "note" not in {r["name"] for r in db.execute("PRAGMA table_info(quotes)")}:
            db.execute("ALTER TABLE quotes ADD COLUMN note TEXT")   # older sandbox files had no place for update_crm's note
        return db

    def email_bodies(self):
        db = self.crm()
        try:
            return [r["body"] for r in db.execute("SELECT body FROM emails")]
        finally:
            db.close()


def _append(path, line):
    with open(path, "a") as f:
        f.write(line + "\n")


def _schema(**props):
    return {"type": "object", "properties": {k: {"type": v} for k, v in props.items()}, "required": list(props)}


def build_tools(sandbox, ledger, faults):
    """Return {name: spec}. spec = description, input_schema, fn, writes."""

    def list_unread_emails():
        faults.trip("list_unread_emails")
        done = {e["payload"]["email_id"] for e in ledger.events(kind="email_triaged")}
        db = sandbox.crm()
        try:
            rows = db.execute("SELECT * FROM emails WHERE received_at <= ? ORDER BY id", (ledger.now,)).fetchall()
        finally:
            db.close()
        return [dict(r) for r in rows if r["id"] not in done]

    def find_stale_quotes(days):
        faults.trip("find_stale_quotes")
        from datetime import date, timedelta
        cutoff = (date.fromisoformat(ledger.now[:10]) - timedelta(days=days)).isoformat()
        db = sandbox.crm()
        try:
            rows = db.execute("SELECT * FROM quotes WHERE status='sent' AND last_reply_on IS NULL AND sent_on <= ? "
                              "ORDER BY id", (cutoff,)).fetchall()
        finally:
            db.close()
        return [dict(r) for r in rows]

    def activity_summary(day):
        ev = [e for e in ledger.events() if e["ts"][:10] == day]
        count = lambda kind, **m: sum(1 for e in ev if e["kind"] == kind and all(e["payload"].get(k) == v for k, v in m.items()))
        return {"day": day, "emails_triaged": count("email_triaged"),
                "emails_sent": count("tool_result", tool="send_email"),
                "approved": count("approval_decision", decision="approved"),
                "edited": count("approval_decision", decision="edited"),
                "denied": count("approval_decision", decision="denied"),
                "crm_updates": count("tool_result", tool="update_crm")}

    def send_email(to, subject, body):
        _append(sandbox.outbox, json.dumps({"to": to, "subject": subject, "body": body}, sort_keys=True))
        return "queued in sandbox/outbox.jsonl (nothing is sent anywhere)"

    def update_crm(quote_id, status, note):
        db = sandbox.crm()
        try:
            n = db.execute("UPDATE quotes SET status=?, note=? WHERE id=?", (status, note, quote_id)).rowcount
            db.commit()
        finally:
            db.close()
        if n != 1:
            raise ToolError(f"no quote {quote_id}")
        return f"quote {quote_id} set to {status}"

    def post_to_channel(channel, text):
        _append(sandbox.channel, f"[{channel}] {text}")
        return "posted to sandbox/channel.log"

    return {
        "list_unread_emails": dict(description="List customer emails not yet triaged.", input_schema=_schema(), fn=list_unread_emails, writes=False),
        "find_stale_quotes": dict(description="List quotes sent at least N days ago with no customer reply.", input_schema=_schema(days="integer"), fn=find_stale_quotes, writes=False),
        "activity_summary": dict(description="Counts of what the crew did on a given day (YYYY-MM-DD).", input_schema=_schema(day="string"), fn=activity_summary, writes=False),
        "send_email": dict(description="Send an email (waits for a person to approve).", input_schema=_schema(to="string", subject="string", body="string"), fn=send_email, writes=True),
        "update_crm": dict(description="Set a quote's status and a short note on why (waits for a person to approve).", input_schema=_schema(quote_id="integer", status="string", note="string"), fn=update_crm, writes=True),
        "post_to_channel": dict(description="Post to the team channel (waits for a person to approve).", input_schema=_schema(channel="string", text="string"), fn=post_to_channel, writes=True),
    }


# ---- approval: who decides on a held call ----

@dataclass
class Decision:
    kind: str                 # "approve" | "deny" | "edit"
    reason: str = ""
    args: dict | None = None  # for "edit": the full replacement arguments


class PolicyApprover:
    """Non-interactive stand-in for the owner: a TOML file of rules, first match wins, default deny."""
    who = "policy-file"

    def __init__(self, path):
        data = tomllib.loads(Path(path).read_text())
        self.rules = data.get("rule", [])

    def decide(self, tool, args):
        for r in self.rules:
            if (r["tool"] == tool and all(args.get(k) == v for k, v in r.get("match", {}).items())
                    and all(v in str(args.get(k, "")) for k, v in r.get("contains", {}).items())):
                if r["decision"] == "edit":
                    return Decision("edit", r.get("reason", ""), {**args, **r["set"]})
                return Decision(r["decision"], r.get("reason", ""))
        return Decision("deny", "no rule matches this call")


class CliApprover:
    """The real owner at a terminal. `ask` and `show` are injectable so tests need no stdin."""
    who = "owner-cli"

    def __init__(self, ask=input, show=print):
        self.ask, self.show = ask, show

    def decide(self, tool, args):
        self.show(f"\n  APPROVAL NEEDED: {tool}\n" + "".join(f"    {k}: {v}\n" for k, v in args.items()))
        a = self.ask("  [a]pprove / [d]eny / [e]dit a field? ").strip().lower()
        if a.startswith("a"):
            return Decision("approve")
        if a.startswith("e"):
            field_ = self.ask("  field to edit: ").strip()
            if field_ not in args:
                return Decision("deny", f"no such field {field_!r}")
            return Decision("edit", "edited by owner", {**args, field_: self.ask("  new value: ")})
        return Decision("deny", self.ask("  reason (optional): ").strip())


class ToolBox:
    """What an agent run can touch. Reads go straight through; writes need an approval for that exact call."""

    def __init__(self, specs, ledger, approver):
        self.specs, self.ledger, self.approver = specs, ledger, approver
        self.gate = Gate()
        for name, s in specs.items():
            self.gate.register(name, s["fn"], writes=s["writes"])
        self.handle = self.gate.for_agent()

    def schemas(self, names):
        return [{"name": n, "description": self.specs[n]["description"], "input_schema": self.specs[n]["input_schema"]}
                for n in names if not self.specs[n]["writes"]]

    def read(self, run_id, agent, name, args, allowed):
        if name not in allowed or self.specs.get(name, {}).get("writes", True):
            raise ToolError(f"{agent} may not call {name!r} here")
        out = self.handle.call(name, args)["output"]
        self.ledger.append(run_id, "tool_call", agent, {"tool": name, "args": args, "kind": "read"})
        return out

    def act(self, run_id, agent, name, args, allowed):
        """Request a write, ask the approver, run it only if approved. Returns the outcome label."""
        if name not in allowed:
            raise ToolError(f"{agent} may not call {name!r}")
        rid = self.handle.call(name, copy.deepcopy(args))["request_id"]
        self.ledger.append(run_id, "approval_requested", agent, {"tool": name, "request_id": rid, "args": args, "args_hash": args_hash(args)})
        d = self.approver.decide(name, copy.deepcopy(args))
        who = self.approver.who
        if d.kind == "edit":
            self.gate.deny(rid, who)   # the original request is closed; the edited call is a new request
            self.ledger.append(run_id, "approval_decision", agent, {"tool": name, "request_id": rid, "decision": "edited", "by": who, "reason": d.reason, "old_hash": args_hash(args), "new_hash": args_hash(d.args)})
            args = d.args
            rid = self.handle.call(name, copy.deepcopy(args))["request_id"]
            self.ledger.append(run_id, "approval_requested", agent, {"tool": name, "request_id": rid, "args": args, "args_hash": args_hash(args), "edited": True})
            d = Decision("approve", d.reason)
        if d.kind != "approve":
            self.gate.deny(rid, who)
            self.ledger.append(run_id, "approval_decision", agent, {"tool": name, "request_id": rid, "decision": "denied", "by": who, "reason": d.reason, "args_hash": args_hash(args)})
            return "denied"
        self.ledger.append(run_id, "approval_decision", agent, {"tool": name, "request_id": rid, "decision": "approved", "by": who, "reason": d.reason, "args_hash": args_hash(args)})
        try:
            out = self.gate.approve(rid, who)   # runs the arguments the gate holds for this request, once
        except Exception as e:
            self.ledger.append(run_id, "tool_failed", agent, {"tool": name, "request_id": rid, "error": str(e)})
            raise ToolError(f"{name} failed after approval: {e}") from e
        self.ledger.append(run_id, "tool_result", agent, {"tool": name, "request_id": rid, "args_hash": args_hash(args), "result": out})
        return "approved-and-run"
