"""The acceptance rules are plain Python against the CRM and the ledger. These tests hand them bad work."""
import copy
import json

import pytest

from conftest import fixtures, world
from crew.agents import check_briefing, check_followup, check_triage, parse_json

fx = fixtures()
triage = json.loads(fx["inbox-triage|2031-03-10T08:00|a1|t1"]["content"][0]["text"])
followup = json.loads(fx["follow-up|2031-03-10T09:00|a2|t1"]["content"][0]["text"])
briefing = json.loads(fx["daily-briefing|2031-03-11T08:30|a1|t1"]["content"][0]["text"])


def SHAPE_SLIPS(id_key):
    """Valid JSON of the wrong shape, the slips a real model makes. The checks must return problems for each, not raise."""
    def drop(o):
        del o["items"][0][id_key]
    return [
        drop,                                                                           # the id is missing
        lambda o: o["items"][0].update({id_key: str(o["items"][0][id_key])}),           # the id is text
        lambda o: o["items"][0].update({id_key: [o["items"][0][id_key]]}),              # the id is a list (unhashable)
        lambda o: o["items"][0]["actions"][0].pop("args"),                              # an email action without args
        lambda o: o["items"][0]["actions"][0].update(args="to: someone"),               # args is not an object
        lambda o: o["items"][0]["actions"][0].pop("tool"),                              # an action without a tool
        lambda o: o.update(items={"a": 1}),                                             # items is not a list
        lambda o: o.update(items=None),
        lambda o: o["items"].append("just text"),                                       # an item is not an object
        lambda o: o["items"][0].update(actions={"tool": "send_email"}),                 # actions is not a list
        lambda o: o["items"][0]["actions"].append("send it"),                           # an action is not an object
        lambda o: o["items"][0]["actions"][0]["args"].update(body=["a", "list"]),       # body is not text
        lambda o: o["items"][0]["actions"][0]["args"].update(to=None),                  # to is not text
        lambda o: o["items"][0]["actions"][0]["args"].update(subject=42),               # subject is not text
        lambda o: o["items"][0]["actions"][0]["args"].pop("subject"),                   # subject is missing
    ]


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
] + SHAPE_SLIPS("email_id"))
def test_triage_check_rejects_bad_work(ctx, change):
    bad = copy.deepcopy(triage)
    change(bad)
    assert check_triage(bad, ctx)


@pytest.mark.parametrize("change", [
    lambda o: o["items"].pop(),                                             # a stale quote skipped
    lambda o: o["items"].append({"quote_id": 104, "actions": []}),          # a quote that already has a reply
    lambda o: o["items"][0]["actions"][0]["args"].update(body="Just checking in."),  # no item, no quote number
    lambda o: o["items"][0]["actions"][0]["args"].update(to="other@example.com"),
] + SHAPE_SLIPS("quote_id"))
def test_followup_check_rejects_bad_work(ctx, change):
    bad = copy.deepcopy(followup)
    change(bad)
    assert check_followup(bad, ctx)


def test_checks_reject_an_answer_that_is_not_an_object(ctx):
    for check in (check_triage, check_followup, check_briefing):
        assert check([], ctx) and check("text", ctx) and check(None, ctx)


@pytest.mark.parametrize("change", [
    lambda o: o.pop("counts"),                                              # counts missing
    lambda o: o.update(counts=[1, 2, 3]),                                   # counts is not an object
    lambda o: o.update(counts=None),
    lambda o: o.update(summary=["not", "text"]),                            # summary is not text
    lambda o: o.update(items="none"),                                       # items is not a list
    lambda o: o["items"][0]["actions"][0].pop("args"),                      # the channel post has no args
    lambda o: o["items"][0]["actions"][0].update(args=None),
    lambda o: o["items"].append(7),
])
def test_briefing_check_rejects_the_wrong_shape_without_raising(ctx, change):
    ctx.ledger.now = "2031-03-11T08:30"
    bad = copy.deepcopy(briefing)
    change(bad)
    assert check_briefing(bad, ctx)


def test_briefing_check_compares_with_the_log_not_with_itself(ctx):
    ctx.ledger.now = "2031-03-11T08:30"
    assert check_briefing({"summary": "ok", "counts": {"emails_triaged": 0}}, ctx)


def test_parse_json_takes_the_object_out_of_a_fenced_or_chatty_answer():
    assert parse_json('Sure, here it is:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        parse_json("I could not do that.")
