# Runbook: slow database statements

## Symptoms
One endpoint becomes gradually slower as its table grows, or suddenly after statistics change.
Processor use on the database is high. Statements finish, but late.

## Diagnose
Look at the plan of the slowest statement. A full scan of a large table points to a missing
index. A sudden plan change points to stale statistics.

## Fix
Add the index without blocking writes, or refresh statistics. Do not add an index during peak
traffic unless it can be built online.
