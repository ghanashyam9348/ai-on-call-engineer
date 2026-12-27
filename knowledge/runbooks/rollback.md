# Runbook: roll back a release

## When to roll back
Roll back when errors began right after a release and its change explains them. Do not roll back
only because a release happened recently: a harmless one is often close to an incident by
chance.

## Steps
Open a pull request that reverts the change, get it approved, and deploy it. Watch the error
rate for ten minutes. Check first whether the release changed the database structure, because
older code may not work with the new structure.

## After the rollback
Keep the reverted change, write a test that would have caught the problem, and release it again
later.
