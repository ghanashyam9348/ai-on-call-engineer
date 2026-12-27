# Runbook: statements blocked by locks

## Symptoms
Writes to one table fail after a fixed wait while reads still work. Errors mention a lock
timeout. Processor use is low because sessions are waiting, not working.

## Find the blocker
List sessions that are open but idle inside a transaction, and sort them by age. Scheduled jobs,
data repairs and forgotten admin consoles are the usual owners. The service log often shows a
job starting just before the first timeout.

## Fix
Ask the owner to finish, or end the blocking session. Rolling back application code does not
release the lock. Afterwards, have jobs take rows in small batches.
