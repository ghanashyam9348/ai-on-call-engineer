# Incident: connections held by a report export, April 2026

## What happened
Every weekday at nine, checkout slowed for several minutes and some customers saw errors about
the connection pool.

## Cause
A finance export kept eight connections busy while it streamed a large file. Each connection was
given back at the end, so it was not a leak.

## Lessons
The export now runs on a read-only copy of the database with its own small pool.
