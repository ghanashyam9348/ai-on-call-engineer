# Runbook: no disk space left

## Symptoms
Writes fail while reads continue. The database may switch to read-only mode. Errors mention that
no space is left on the device.

## Fix
Remove old log files and temporary files first. Extend the volume if the growth is real data.
Never delete database files by hand.

## Prevent it
Rotate logs by size and alert at eighty percent.
