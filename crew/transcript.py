"""Turns ledger rows into the readable transcript. The transcript is a view of the ledger, nothing more."""


def _short(v, n=70):
    v = str(v).replace("\n", " ")
    return v if len(v) <= n else v[: n - 3] + "..."


def render(e):
    p, a, k = e["payload"], e["agent"], e["kind"]
    if k == "run_start":
        return [f"RUN {e['run_id']}  ({p.get('why') or 'goal: ' + p.get('goal', '')})"]
    if k == "plan":
        return ["  plan: " + " | ".join(p["steps"])]
    if k == "handoff":
        return [f"  head of staff hands {p['to']} the task: {_short(p['task'])}"]
    if k == "step_skipped":
        return [f"  {a}: {p['reason']}"]
    if k == "skill_loaded":
        return [f"  {a} loads skills/{p['skill']}/SKILL.md (sha256 {p['sha256']})"]
    if k == "memory_read":
        return [f"  {a} recalls notes from earlier runs: {', '.join(p['notes'])}"]
    if k == "model_call":
        return [f"    model call {p['step'].split('|', 1)[1] if '|' in p['step'] else p['step']}: {e['tokens_in']} in, {e['tokens_out']} out, est ${e['cost_usd']:.4f}"]
    if k == "tool_call":
        return [f"    read tool {p['tool']}"]
    if k == "check":
        if p["passed"]:
            return [f"  check {a} (attempt {p['attempt']}): PASSED"]
        return [f"  check {a} (attempt {p['attempt']}): REJECTED"] + [f"    - {x}" for x in p["problems"]]
    if k == "step_redo":
        return [f"  sent back to {a} once with the reasons"]
    if k == "approval_requested":
        tag = " (edited version)" if p.get("edited") else ""
        args = p["args"]
        what = args.get("to") or args.get("channel") or f"quote {args.get('quote_id')}"
        return [f"  approval needed{tag}: {p['tool']} -> {what}  [call {p['args_hash']}]"]
    if k == "approval_decision":
        d = p["decision"].upper()
        why = f": {p['reason']}" if p.get("reason") else ""
        extra = f" (call {p['old_hash']} replaced by {p['new_hash']})" if d == "EDITED" else ""
        return [f"    {d} by {p['by']}{why}{extra}"]
    if k == "tool_result":
        return [f"    ran {p['tool']} on call {p['args_hash']}: {p['result']}"]
    if k == "tool_failed":
        return [f"    FAILED {p['tool']}: {p['error']}"]
    if k == "memory_write":
        return [f"  memory[{a}] {p['key']}: {_short(p['value'], 90)}"]
    if k == "memory_refused":
        return [f"  memory[{a}] refused {p['key']}: {p['why']}"]
    if k == "learn_skipped":
        return [f"  memory[{a}] no lesson saved: {p['why']}"]
    if k == "run_error":
        return [f"  ERROR {p['error']}"]
    if k == "budget_stop":
        return [f"  BUDGET STOP ({p['scope']}): ${p['spent']:.4f} spent of ${p['limit']:.4f}. Not done: {', '.join(p['undone']) or 'nothing'}"]
    if k == "report":
        return [f"  report: {p['status']}. Steps done: {', '.join(p['done']) or 'none'}. Left undone: {', '.join(p['left_undone']) or 'none'}. "
                f"{p['tokens']} tokens, est ${p['cost_usd']:.4f}"]
    if k == "catch_up":
        return [f"  scheduler: {p['job']} was missed {len(p['missed_slots']) + 1} time(s); running slot {p['ran_slot']} once, "
                f"closing {', '.join(p['missed_slots'])} without running it"]
    if k == "job_attempt":
        return [f"  scheduler: {p['job']} slot {p['slot']} attempt {p['attempt']} FAILED ({_short(p['error'], 60)}); retry at {p['retry_at']}"]
    if k == "job_wait":
        return [f"  scheduler: {p['job']} slot {p['slot']} waiting for its retry time {p['retry_at']}"]
    if k == "job_slot":
        if p["status"] == "collapsed":
            return []
        return [f"  scheduler: {p['job']} slot {p['slot']} settled as {p['status']}"]
    return []
