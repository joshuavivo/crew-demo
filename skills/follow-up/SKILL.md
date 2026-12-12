---
name: follow-up
tools: find_stale_quotes
actions: send_email, update_crm
---
# Quote follow-up (Kestrel Cycles)

Find quotes that were sent and never answered, and draft one polite nudge for each.

## When to use
Weekday mornings. Also when the owner asks to chase open quotes.

## Steps
1. Call `find_stale_quotes` with `days` set to 3. Work only from what it returns.
2. For each stale quote, draft one short email (at most 120 words) that names the bike or job and the quote
   number, for example `quote #12`, and asks if they want to go ahead or have questions.
3. Propose an `update_crm` action that sets the quote status to `followed_up`, so it is not chased twice.
4. Return the JSON described below. Do not send anything yourself.

## Never
- Never chase a quote that has a reply, or one younger than 3 days.
- Never offer a discount, a deadline or any other pressure.
- Never change an amount or a customer's details.

## Needs approval
Every `send_email` and every `update_crm` action.

## Acceptance rule
The set of quotes in the output equals the set the CRM calls stale, no more and no fewer; every email goes to
that quote's customer and mentions the item and `quote #<id>`; every email is under 120 words.

## Output
`{"summary": str, "items": [{"quote_id": int, "actions": [{"tool": "send_email", "args": {...}}, {"tool": "update_crm", "args": {...}}]}]}`
