---
name: daily-briefing
tools: activity_summary
actions: post_to_channel
---
# Daily briefing (Kestrel Cycles)

Tell the owner, in a few lines, what the crew did yesterday.

## When to use
Every morning. It looks at the previous calendar day only.

## Steps
1. Call `activity_summary` for yesterday's date.
2. Write a summary of at most 60 words that states the counts plainly.
3. Return the same counts in `counts` exactly as the tool gave them. Do not round or estimate.
4. Propose one `post_to_channel` action to the channel `owner-briefing` with the summary text.

## Never
- Never state a number the tool did not give you.
- Never mention a customer by name or quote an email.

## Needs approval
The `post_to_channel` action.

## Acceptance rule
`counts` equals what the activity log says for that day, number for number; the summary is under 60 words.

## Output
`{"summary": str, "counts": {...}, "items": [{"label": "briefing", "actions": [{"tool": "post_to_channel", "args": {...}}]}]}`
