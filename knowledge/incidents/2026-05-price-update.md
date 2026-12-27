# Incident: customers could not reserve items during a price update, May 2026

## What happened
Reservations failed for twenty-five minutes, but the product pages kept loading.

## Cause
Someone updated prices for the whole catalogue in one transaction and left the console open
without committing. Every reservation waited for those rows.

## Lessons
Ending the abandoned session fixed it within seconds. Admin sessions now close after five idle
minutes.
