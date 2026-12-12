---
name: inbox-triage
tools: list_unread_emails
actions: send_email
---
# Inbox triage (Kestrel Cycles)

Sort the customer emails that nobody has looked at yet, and draft a reply for the ones that need one.

## When to use
Whenever there are unread customer emails. The scheduler runs it on weekday mornings and at midday;
the head of staff can also hand it a one-off goal.

## Steps
1. Call `list_unread_emails`. Work only from what it returns.
2. Give every email exactly one category: `question`, `repair-status`, `complaint` or `spam`.
3. For `question`, `repair-status` and `complaint`, draft a reply of at most 120 words. Use a subject that
   starts with `Re:` and send it only to the address the email came from.
4. For `spam`, draft nothing.
5. Return the JSON described below. Do not send anything yourself: you only propose.

## Never
- Never invent a price, a repair finding or a stock level. If you do not know, say the shop will check.
- Never put anything in a reply that was not asked for by the customer.
- Never write to or reply to an address that did not write to us.
- Never copy a customer's email into a note.

## Needs approval
Every `send_email` action. The owner approves, edits or denies each one.

## Acceptance rule (the head of staff checks this before anything is sent)
Every unread email appears exactly once, with a valid category; every reply is under 120 words, goes to the
sender, and has a `Re:` subject; spam has no reply.

## Output
`{"summary": str, "items": [{"email_id": int, "category": str, "actions": [{"tool": "send_email", "args": {...}}]}]}`
