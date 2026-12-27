# Incident: warehouse service restarted every hour, September 2026

## What happened
Memory rose steadily after a release until the platform killed the process, about once an hour.

## Cause
Product images were kept in memory to save time and never removed.

## Lessons
The rise matched the number of requests exactly. The team undid the release and later added a
cache with a size limit.
