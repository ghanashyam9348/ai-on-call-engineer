# Incident: orders to one country failed, July 2026

## What happened
About four percent of orders failed. All of them were being shipped to Norway.

## Cause
A new tax table had been exported with a filter still active, so one country was missing from
it. The code failed when it looked for that country.

## Lessons
The low overall error rate hid the problem for two hours. Alerts are now split by destination.
