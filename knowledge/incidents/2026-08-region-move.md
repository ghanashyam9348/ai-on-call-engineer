# Incident: services lost contact after a data centre move, August 2026

## What happened
One service refused every request that needed stock information. The stock service was healthy
and received no requests.

## Cause
The caller still had the internal host name from before the move.

## Lessons
The empty request log of the healthy service was the best clue. Addresses are now checked when a
service starts.
