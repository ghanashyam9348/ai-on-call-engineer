# Runbook: a downstream call is slow

## Symptoms
The caller reports timeouts while the target reports successful but long requests. The error
rate rises only where the caller's time limit is shorter than the target's response time.

## Find the slow step
Follow one trace from start to end and note which step takes the time. If the time is spent
inside another company's system, check that company's status page.

## Fix
For an outside provider, open a support ticket with sample request times. Undoing your own
releases does not help. Meanwhile, queue the work or tell customers about the delay. Shorten
time limits only if a retry is safe.
