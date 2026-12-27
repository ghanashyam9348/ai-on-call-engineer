# Incident: repeated night alerts with no customer impact, November 2026

## What happened
The error rate alert fired nine times in one week, always between two and four at night. No
customer reported a problem.

## Cause
At night there were so few requests that one customer typing a wrong product code pushed the
rate over the limit.

## Lessons
The rule now needs at least fifty requests and ignores customer mistakes.
