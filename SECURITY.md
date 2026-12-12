# Security

This is a demo on fictional data. It touches only a local `sandbox/` folder, opens no network connection in its default mode, and has not been reviewed or run in production. Do not point it at real customer data or real outbound channels without reading what follows.

## What the approval gate does

- Every write tool (`send_email`, `update_crm`, `post_to_channel`) is held until a person, or the policy file standing in for one, decides on that exact call.
- What runs is the arguments the gate holds for that request, once. Changing an argument afterwards, or asking for a call with different arguments, creates a different request that needs its own decision.
- A denied request has no effect and cannot be approved later. An edit closes the original request and opens a new one.
- Text inside an email or a tool result is never interpreted as a decision. Approval is a method on an object the agent code is not handed.
- Every request, decision (with who and why) and result is appended to the ledger with a hash of the arguments.

## What it does not protect against

- **Same-process access.** The agent loop and the gate share one Python process. Code that runs in it, for example a compromised dependency, can call the gate directly. For a real boundary the approver belongs in a separate process.
- **Wrong read/write labels.** The gate trusts each tool's label. A tool marked read-only that writes would run without approval.
- **Reads that leak.** The gate controls changes, not what a read can reveal or what text reaches the model. A hostile email can still influence a draft; it cannot approve it.
- **Approval fatigue and bad judgment.** A person who approves everything is not a control. The policy file in the demo approves most things by design.
- **A weak notes guard.** Memory refuses text that overlaps a stored email body, but a paraphrase would pass.
- **A tamperable ledger.** SQLite triggers refuse UPDATE and DELETE, so ordinary code cannot edit history. Anyone with write access to the file can drop the triggers or replace the file. There are no signatures or hash chains.
- **Real credentials.** There are none in the repo. In real mode the API key is read from the environment by the SDK; keep it out of the repo and the sandbox.

## Reporting a problem

Use "Report a vulnerability" under the Security tab of the repository on GitHub (private advisory). Please do not open a public issue for a security problem. If that button is missing, open an issue that says only that you have a security report, with no details.
