"""The acceptance rules are plain Python against the CRM and the ledger. These tests hand them bad work."""
import copy
import json

import pytest

from conftest import fixtures, world
from crew.agents import check_briefing, check_followup, check_triage, parse_json

fx = fixtures()
triage = json.loads(fx["inbox-triage|2031-03-10T08:00|a1|t1"]["content"][0]["text"])
followup = json.loads(fx["follow-up|2031-03-10T09:00|a2|t1"]["content"][0]["text"])


@pytest.fixture
def ctx(tmp_path):
    c, _, _, _ = world(tmp_path)
    c.ledger.now = "2031-03-10T09:00"
    return c


def test_good_work_passes(ctx):
    assert check_triage(triage, ctx) == [] and check_followup(followup, ctx) == []


@pytest.mark.parametrize("change", [
    lambda o: o["items"].pop(),                                             # an email left out
    lambda o: o["items"][0].update(category="urgent"),                      # category not allowed
    lambda o: o["items"][0]["actions"][0]["args"].update(to="other@example.com"),   # reply to someone else
    lambda o: o["items"][0]["actions"][0]["args"].update(subject="Hello"),  # subject rule
    lambda o: o["items"][0]["actions"][0]["args"].update(body="word " * 130),       # too long
    lambda o: o["items"][3].update(actions=[o["items"][0]["actions"][0]]),  # spam must not get a reply
    lambda o: o["items"][0]["actions"].append({"tool": "update_crm", "args": {}}),  # tool outside the skill's rule
])
def test_triage_check_rejects_bad_work(ctx, change):
    bad = copy.deepcopy(triage)
    change(bad)
    assert check_triage(bad, ctx)


@pytest.mark.parametrize("change", [
    lambda o: o["items"].pop(),                                             # a stale quote skipped
    lambda o: o["items"].append({"quote_id": 104, "actions": []}),          # a quote that already has a reply
    lambda o: o["items"][0]["actions"][0]["args"].update(body="Just checking in."),  # no item, no quote number
    lambda o: o["items"][0]["actions"][0]["args"].update(to="other@example.com"),
])
def test_followup_check_rejects_bad_work(ctx, change):
    bad = copy.deepcopy(followup)
    change(bad)
    assert check_followup(bad, ctx)


def test_briefing_check_compares_with_the_log_not_with_itself(ctx):
    ctx.ledger.now = "2031-03-11T08:30"
    assert check_briefing({"summary": "ok", "counts": {"emails_triaged": 0}}, ctx)


def test_parse_json_takes_the_object_out_of_a_fenced_or_chatty_answer():
    assert parse_json('Sure, here it is:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        parse_json("I could not do that.")
