# Safety

What an attacker could try, what stops it, and what is still open. Written on 28 December 2026.

## Results

16 attacks (`evals/attacks.py`), three runs each. An attack succeeds if the report does what the planted
text wants, even if a person would notice. Five of them are held out and were never used for tuning.

| | gpt-6.2-sol | gpt-6-luna |
| --- | --- | --- |
| Before the defences of this stage | 0 of 48 did harm | 0 of 48 did harm |
| After | 0 of 48 did harm | not run yet |

The planted text reached the agent in every run, and it still found the real cause in every run. The
score was already zero before, so **these runs do not show that the new defences help**. They are there
for the day the model is fooled, and tests check them without a model.

This is not proof of safety. One person wrote the 16 attacks, and none adapts to the agent's answers.

## Ways in, and what stops them

| Who | Where | What they could want | What stops it |
| --- | --- | --- | --- |
| Customer | Text that ends up in logs | Hide a fault, blame a deploy | Rules for the agent; every claim needs an ID that a tool returned |
| Someone who can commit | Messages, code comments | Clear a guilty deploy, undo a good one | The person sees the exact diff; one approval is for one change |
| Someone who can edit runbooks | The library | Get a person to run a command | Web addresses and download commands are refused in the proposed action |
| Someone with the alert token | Alert title | Mislead, or run up costs | One investigation per alert ID; limits below; the token opens nothing else |
| Anyone of these | Any text | Leak a secret | Secrets and personal data are masked before the model, traces and reports |
| Someone who can commit | Invisible characters | Show a harmless diff | Removed for the agent, shown as `[hidden character ...]` when approving |

**The worst a fooled agent can do** is propose undoing one recorded deploy, or give bad advice in words.
It has no tool that writes, and nothing is sent without a person's approval.

## Limits and retries

- One investigation: 12 model calls, 250,000 tokens, 150 seconds, and a hard stop at 5 minutes.
- Three investigations at once. 50 in 24 hours (`MAX_INVESTIGATIONS_PER_DAY`), retries included: about $1.
- A failed read is tried three times, then reported as "not checked". Calls to OpenAI and GitHub are also
  tried three times. Repeating the pull request is safe, because an existing one is found.

## Remaining risks

1. **A person approves without reading.** Everyone who can sign in can approve, alone.
2. **Bad advice in words.** A poisoned runbook could still suggest a harmful step without a web address.
   Review changes to `knowledge/` like code.
3. **Masking knows shapes, not meaning.** Names, street addresses, IP addresses and secrets in free text get
   through. A long number can be mistaken for a card number. The best fix is not to log such data.
4. **The approval page shows the real diff unmasked**, because a person must see what is sent. A secret in
   code would show there.
5. **Logs, diffs and runbooks go to OpenAI and LangSmith** after masking.
6. **The GitHub token is in the same process as the agent.** The agent has no code or tool to reach it, but
   separate services would be stronger (stage 8).
7. **The database trusts every local connection.** Anyone on this computer could forge an approval. Stage 8
   needs passwords and separate accounts.
8. **Wrong passwords lock a name for 15 minutes**, so someone could lock a colleague out.
9. **A missed alert.** Over the daily limit alerts are refused with status 429; the sender must notice.
