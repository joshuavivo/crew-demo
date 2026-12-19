"""Specialists. Each loads its written skill (skills/<name>/SKILL.md), reasons with the model, and returns a
proposal as JSON. Specialists only read and propose. The orchestrator checks the proposal, then performs
the actions through the approval gate.
"""
import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path

from .model import call_model

MAX_TURNS = 4


class Skill:
    def __init__(self, root, name):
        path = Path(root) / name / "SKILL.md"
        self.text = path.read_text()
        self.sha = hashlib.sha256(self.text.encode()).hexdigest()[:12]
        head = re.match(r"---\n(.*?)\n---\n", self.text, re.S)
        meta = dict(line.split(":", 1) for line in head.group(1).splitlines())
        self.name = meta["name"].strip()
        self.reads = [t.strip() for t in meta["tools"].split(",")]
        self.writes = [t.strip() for t in meta["actions"].split(",")]


def parse_json(text):
    """Models sometimes wrap JSON in a code fence or a sentence. Take the outermost {...} and parse only that."""
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("no JSON object in the model's answer")
    return json.loads(text[a:b + 1])


def yesterday(now):
    return (date.fromisoformat(now[:10]) - timedelta(days=1)).isoformat()


class Specialist:
    def __init__(self, skill, ctx):
        self.skill, self.ctx = skill, ctx
        self.name = skill.name
        self.recalled = []

    def system_prompt(self):
        notes = self.ctx.memory.recall(self.name)
        mem = "\n".join(f"- {v}" for v in notes.values()) or "- (nothing yet)"
        self.recalled = list(notes)
        return (f"{self.skill.text}\n\n## What you remember from earlier runs\n{mem}\n\n"
                "Finish with one JSON object in the Output format and nothing else.")

    def _call(self, run_id, key, system, messages, tools):
        return call_model(self.ctx, run_id, self.name, key, system, messages, tools, key)

    def run(self, run_id, task_key, task, attempt, feedback=None):
        c = self.ctx
        c.ledger.append(run_id, "skill_loaded", self.name, {"skill": self.name, "sha256": self.skill.sha})
        system = self.system_prompt()
        if self.recalled:
            c.ledger.append(run_id, "memory_read", self.name, {"notes": self.recalled})
        text = f"Today is {c.ledger.now}. Task: {task}"
        if feedback:
            text += "\nYour previous answer was rejected by the head of staff: " + "; ".join(feedback)
        messages = [{"role": "user", "content": text}]
        tools = c.toolbox.schemas(self.skill.reads)
        for turn in range(MAX_TURNS):
            resp = self._call(run_id, f"{self.name}|{task_key}|a{attempt}|t{turn}", system, messages, tools)
            uses = [b for b in resp.content if b["type"] == "tool_use"]
            if not uses:
                return parse_json("".join(b["text"] for b in resp.content if b["type"] == "text"))
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for u in uses:
                out = c.toolbox.read(run_id, self.name, u["name"], u["input"], self.skill.reads)
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(out)})
            messages.append({"role": "user", "content": results})
        raise RuntimeError(f"{self.name} did not finish in {MAX_TURNS} turns")

    def learn(self, run_id, task_key, decisions):
        """After a person edited or denied something, ask for the lesson as short notes."""
        system = self.system_prompt() + "\nReturn {\"notes\": [{\"key\": str, \"value\": str}]} with short general lessons only."
        msg = "The owner decided on your proposals: " + json.dumps(decisions, sort_keys=True)
        resp = self._call(run_id, f"{self.name}|{task_key}|learn", system, [{"role": "user", "content": msg}], [])
        return parse_json("".join(b["text"] for b in resp.content if b["type"] == "text")).get("notes", [])


# ---- the checks the head of staff runs on each specialist's proposal (plain Python, not the model) ----

def _words(s):
    return len(s.split())


def _shape_problems(out, id_key=None):
    """A model can answer with valid JSON of the wrong shape: a missing key, a list where an object belongs, a number
    where text belongs. Such an answer is rejected with the reasons like any other bad work, never allowed to raise,
    so it takes the send-back-once path. After this returns [], the rest of the checks and the orchestrator can
    rely on: items is a list of objects (each with a whole-number `id_key` if one is asked for), actions is a list
    of objects with a text `tool` and an object `args`, and a send_email has text to, subject and body."""
    if not isinstance(out, dict):
        return ["the answer is not a JSON object"]
    items = out.get("items", [])
    if not isinstance(items, list):
        return ["items must be a list"]
    problems = []
    for n, i in enumerate(items):
        if not isinstance(i, dict):
            problems.append(f"item {n}: not an object")
            continue
        if id_key and type(i.get(id_key)) is not int:
            problems.append(f"item {n}: {id_key} is missing or not a whole number")
        actions = i.get("actions", [])
        if not isinstance(actions, list):
            problems.append(f"item {n}: actions must be a list")
            continue
        for m, a in enumerate(actions):
            where = f"item {n} action {m}"
            if not isinstance(a, dict):
                problems.append(f"{where}: not an object")
            elif not isinstance(a.get("tool"), str):
                problems.append(f"{where}: tool is missing or not text")
            elif not isinstance(a.get("args"), dict):
                problems.append(f"{where}: args is missing or not an object")
            elif a["tool"] == "send_email":
                for field in ("to", "subject", "body"):
                    if not isinstance(a["args"].get(field), str):
                        problems.append(f"{where}: send_email {field} is missing or not text")
    return problems


def _email_problems(a, to, label):
    out = []
    if a.get("tool") != "send_email":
        return out
    args = a["args"]   # present: _shape_problems ran first
    if args.get("to") != to:
        out.append(f"{label}: reply goes to {args.get('to')!r}, not the customer on record")
    if not args.get("subject", "").startswith("Re:") and label.startswith("email"):
        out.append(f"{label}: subject must start with 'Re:'")
    if not args.get("body", "").strip() or _words(args["body"]) > 120:
        out.append(f"{label}: body empty or over 120 words")
    return out


def check_triage(out, ctx):
    problems = _shape_problems(out, "email_id")
    if problems:
        return problems
    unread = {e["id"]: e for e in ctx.tools["list_unread_emails"]["fn"]()}
    items = out.get("items", [])
    ids = [i["email_id"] for i in items]
    if sorted(ids, key=str) != sorted(unread, key=str):
        problems.append(f"emails covered {sorted(ids, key=str)} but unread are {sorted(unread)}")
    for i in items:
        e = unread.get(i["email_id"])
        if not isinstance(i.get("category"), str) or i["category"] not in {"question", "repair-status", "complaint", "spam"}:
            problems.append(f"email {i.get('email_id')}: bad category {i.get('category')!r}")
        if e and i.get("category") == "spam" and i.get("actions"):
            problems.append(f"email {e['id']}: spam must not get a reply")
        for a in i.get("actions", []):
            if e and a.get("tool") != "send_email":
                problems.append(f"email {e['id']}: only send_email is allowed")
            elif e:
                problems += _email_problems(a, e["sender"], f"email {e['id']}")
    return problems


def check_followup(out, ctx):
    problems = _shape_problems(out, "quote_id")
    if problems:
        return problems
    stale = {q["id"]: q for q in ctx.tools["find_stale_quotes"]["fn"](ctx.cfg["stale"]["days"])}
    items = out.get("items", [])
    ids = sorted(i["quote_id"] for i in items)
    if ids != sorted(stale):
        problems.append(f"quotes chased {ids} but stale quotes are {sorted(stale)}")
    for i in items:
        q = stale.get(i["quote_id"])
        for a in i.get("actions", []):
            if q and a.get("tool") == "send_email":
                problems += _email_problems(a, q["email"], f"quote {q['id']}")
                body = a["args"].get("body", "")
                if f"quote #{q['id']}" not in body or q["item"].lower() not in body.lower():
                    problems.append(f"quote {q['id']}: email must mention the item and 'quote #{q['id']}'")
            elif q and a.get("tool") != "update_crm":
                problems.append(f"quote {q['id']}: only send_email and update_crm are allowed")
    return problems


def check_briefing(out, ctx):
    problems = _shape_problems(out)
    if problems:
        return problems
    truth = ctx.tools["activity_summary"]["fn"](yesterday(ctx.ledger.now))
    truth.pop("day")
    if out.get("counts") != truth:
        problems.append(f"counts {out.get('counts')} do not match the activity log {truth}")
    if not isinstance(out.get("summary", ""), str):
        problems.append("summary must be text")
    elif _words(out.get("summary", "")) > 60:
        problems.append("summary over 60 words")
    return problems


CHECKS = {"inbox-triage": check_triage, "follow-up": check_followup, "daily-briefing": check_briefing}


def has_work(name, ctx):
    """Cheap pre-check so an agent with nothing to do costs nothing (no model call)."""
    t = ctx.tools
    if name == "inbox-triage":
        return bool(t["list_unread_emails"]["fn"]())
    if name == "follow-up":
        return bool(t["find_stale_quotes"]["fn"](ctx.cfg["stale"]["days"]))
    s = t["activity_summary"]["fn"](yesterday(ctx.ledger.now))
    return any(v for k, v in s.items() if k != "day")
