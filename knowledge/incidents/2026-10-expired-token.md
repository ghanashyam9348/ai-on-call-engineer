# Incident: all card payments refused at midnight, October 2026

## What happened
From exactly 00:00 every payment was refused with status 401. No release had happened that day.

## Cause
The access token for the card processor had expired.

## Lessons
The exact hour and the missing release pointed to an expiry. Token dates are now monitored.
