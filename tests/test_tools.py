import json
import sqlite3

import pytest

from crew.memory import Memory, MemoryRefused
from crew.tools import CliApprover, Decision, PolicyApprover, ToolBox, ToolError, args_hash
from conftest import Scripted

ALL = {"send_email", "update_crm", "post_to_channel", "list_unread_emails", "find_stale_quotes", "activity_summary"}
MAIL = {"to": "a@example.com", "subject": "Hi", "body": "Hello"}


def test_a_write_does_not_run_without_an_approval(env):
    led, sb, tools = env
    box = ToolBox(tools, led, Scripted(Decision("deny", "no")))
    assert box.act("r", "a", "send_email", MAIL, ALL) == "denied"
    assert not sb.outbox.exists()                       # nothing was written
    assert not [e for e in led.events() if e["kind"] == "tool_result"]


def test_approval_covers_that_exact_call_and_the_ledger_records_it_first(env):
    led, sb, tools = env
    box = ToolBox(tools, led, Scripted(Decision("approve")))
    box.act("r", "a", "send_email", MAIL, ALL)
    kinds = [e["kind"] for e in led.events()]
    assert kinds == ["approval_requested", "approval_decision", "tool_result"]   # approval is recorded before the write
    ev = led.events()
    assert ev[1]["payload"]["args_hash"] == ev[2]["payload"]["args_hash"] == args_hash(MAIL)
    assert json.loads(sb.outbox.read_text()) == MAIL


def test_changing_one_argument_after_approval_does_not_carry_the_approval_over(env, tmp_path):
    led, sb, tools = env
    policy = tmp_path / "p.toml"
    policy.write_text('[[rule]]\ntool="send_email"\nmatch={to="a@example.com", body="Hello"}\ndecision="approve"\n')
    box = ToolBox(tools, led, PolicyApprover(policy))
    assert box.act("r", "a", "send_email", MAIL, ALL) == "approved-and-run"
    changed = {**MAIL, "body": "Hello, and one more thing"}
    assert box.act("r", "a", "send_email", changed, ALL) == "denied"     # a different call needs its own approval
    assert len(sb.outbox.read_text().splitlines()) == 1


def test_arguments_mutated_while_the_person_decides_do_not_change_what_runs(env):
    led, sb, tools = env

    class Mutating(Scripted):
        def decide(self, tool, args):
            args["to"] = "evil@example.com"             # the approver's copy is changed; the held request must not be
            return Decision("approve")

    ToolBox(tools, led, Mutating()).act("r", "a", "send_email", dict(MAIL), ALL)
    assert json.loads(sb.outbox.read_text())["to"] == "a@example.com"


def test_edit_then_approve_runs_the_edited_call_as_a_new_request(env):
    led, sb, tools = env
    box = ToolBox(tools, led, Scripted(Decision("edit", "remove the date", {**MAIL, "body": "Edited"})))
    assert box.act("r", "a", "send_email", MAIL, ALL) == "approved-and-run"
    assert json.loads(sb.outbox.read_text())["body"] == "Edited"
    decisions = [e["payload"]["decision"] for e in led.events(kind="approval_decision")]
    assert decisions == ["edited", "approved"]


def _insert_quote(sb):
    db = sb.crm()
    db.execute("INSERT INTO quotes (id, customer, email, item, amount_cents, sent_on, status, last_reply_on) "
               "VALUES (7, 'A', 'a@example.com', 'tune-up', 4000, '2031-03-01', 'sent', NULL)")
    db.commit(); db.close()


def test_update_crm_stores_the_note_the_approver_was_shown(env):
    led, sb, tools = env
    _insert_quote(sb)
    args = {"quote_id": 7, "status": "followed_up", "note": "nudge sent"}
    ToolBox(tools, led, Scripted(Decision("approve"))).act("r", "a", "update_crm", args, ALL)
    db = sb.crm()
    row = db.execute("SELECT status, note FROM quotes WHERE id=7").fetchone()
    db.close()
    assert (row["status"], row["note"]) == ("followed_up", "nudge sent")


def test_the_demo_crm_keeps_money_as_whole_cents(tmp_path):
    from crew.demo import seed
    from crew.tools import Sandbox
    sb = Sandbox(tmp_path / "s")
    seed(sb)
    db = sb.crm()
    rows = db.execute("SELECT amount_cents, typeof(amount_cents) AS t FROM quotes ORDER BY id").fetchall()
    db.close()
    assert [r["amount_cents"] for r in rows] == [8500, 42000, 12000, 16000] and {r["t"] for r in rows} == {"integer"}


def test_a_crm_file_made_before_notes_were_stored_gains_the_column(tmp_path):
    from crew.tools import Sandbox
    sb = Sandbox(tmp_path / "old")
    old = sqlite3.connect(str(sb.crm_path))
    old.execute("CREATE TABLE quotes (id INTEGER PRIMARY KEY, customer TEXT, email TEXT, item TEXT, amount REAL, "
                "sent_on TEXT, status TEXT, last_reply_on TEXT)")
    old.execute("INSERT INTO quotes VALUES (7, 'A', 'a@example.com', 'tune-up', 40.0, '2031-03-01', 'sent', NULL)")
    old.commit(); old.close()
    db = sb.crm()
    assert db.execute("SELECT id, note FROM quotes").fetchall()[0]["note"] is None
    db.close()
    sb.crm().close()                                   # opening it again is harmless


def test_reads_run_freely_but_an_agent_cannot_use_a_tool_outside_its_skill(env):
    led, sb, tools = env
    box = ToolBox(tools, led, Scripted())
    assert box.read("r", "a", "list_unread_emails", {}, {"list_unread_emails"}) == []
    with pytest.raises(ToolError):
        box.read("r", "a", "send_email", MAIL, {"send_email"})             # a write is never a read
    with pytest.raises(ToolError):
        box.act("r", "a", "post_to_channel", {"channel": "c", "text": "t"}, {"send_email"})


def test_policy_default_is_deny(tmp_path):
    p = tmp_path / "p.toml"
    p.write_text("")
    assert PolicyApprover(p).decide("send_email", MAIL).kind == "deny"


def test_cli_approver_with_scripted_answers():
    answers = iter(["e", "body", "New text"])
    d = CliApprover(ask=lambda _: next(answers), show=lambda _: None).decide("send_email", MAIL)
    assert d.kind == "edit" and d.args["body"] == "New text" and d.args["to"] == MAIL["to"]
    assert CliApprover(ask=lambda _: "a", show=lambda _: None).decide("send_email", MAIL).kind == "approve"


def test_memory_keeps_notes_but_refuses_customer_email_text(tmp_path):
    mem = Memory(tmp_path / "m.db")
    body = "My handlebar tape came loose after the service and I want someone to look at it this week please."
    mem.remember("triage", "style", "Owner never promises dates in replies", "2031-03-10", [body])
    assert mem.recall("triage") == {"style": "Owner never promises dates in replies"}
    with pytest.raises(MemoryRefused):
        mem.remember("triage", "x", "Customer wrote: my handlebar tape came loose after the service", "2031-03-10", [body])
    with pytest.raises(MemoryRefused):
        mem.remember("triage", "y", "z" * 300, "2031-03-10")
    mem.remember("triage", "style", "Updated rule", "2031-03-11")
    assert mem.recall("triage")["style"] == "Updated rule"


def test_notes_cannot_be_updated_or_deleted_even_from_a_second_connection(tmp_path):
    path = tmp_path / "m.db"
    mem = Memory(path)
    mem.remember("triage", "style", "Owner never promises dates in replies", "2031-03-10")
    other = sqlite3.connect(str(path))
    for sql in ("UPDATE notes SET value='forged'", "DELETE FROM notes"):
        for db in (mem.db, other):
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                db.execute(sql)
            db.rollback()                       # a refused write leaves its transaction open, which would lock the other connection
    assert Memory(path).recall("triage") == {"style": "Owner never promises dates in replies"}


def test_an_older_memory_file_without_the_triggers_gains_them_when_opened(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(str(path))
    old.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT, day TEXT, key TEXT, value TEXT)")
    old.execute("INSERT INTO notes (agent, day, key, value) VALUES ('triage', '2031-03-10', 'k', 'v')")
    old.commit(); old.close()
    mem = Memory(path)
    assert mem.recall("triage") == {"k": "v"}
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        mem.db.execute("DELETE FROM notes")


@pytest.mark.parametrize("note", [
    "CUSTOMER WROTE: MY HANDLEBAR TAPE CAME LOOSE AFTER THE SERVICE",     # case changed
    "Ends with k at it this week please.",                                # only the last 25 characters
    "my   handlebar\ttape came\nloose after the service",                   # spacing changed
])
def test_the_memory_guard_sees_through_case_spacing_and_the_end_of_the_email(tmp_path, note):
    body = "My handlebar tape came loose after the service and I want someone to look at it this week please."
    with pytest.raises(MemoryRefused):
        Memory(tmp_path / "m.db").remember("triage", "x", note, "2031-03-10", [body])
