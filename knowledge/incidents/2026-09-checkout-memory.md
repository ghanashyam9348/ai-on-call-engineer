# Incident: warehouse service rejected requests, September 2026

## What happened
Memory rose steadily for forty minutes after a release, then the service rejected requests to
protect itself. Restarting helped for less than an hour.

## Cause and fix
A new in-memory lookup kept every entry and had no size limit. The team rolled the release back
and later added a limit. Memory growing in step with request count was the deciding clue.
