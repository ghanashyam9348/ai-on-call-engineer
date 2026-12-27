# Incident: checkout errors during the spring sale, March 2026

## What happened
Orders failed for eighteen minutes with errors about waiting for a database connection. Traffic
was six times the normal level.

## Cause
The pool was too small for the sale. Connections were returned correctly and use fell as soon as
traffic did. There was no fault in the code.

## Lessons
The team first suspected the release from that morning and lost ten minutes undoing it.
Comparing connections with traffic would have shown overload at once.
