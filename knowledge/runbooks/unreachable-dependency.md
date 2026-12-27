# Runbook: a service cannot be reached

## Symptoms
Calls fail at once or while connecting, before any request is sent. The target shows no matching
requests in its own logs.

## Diagnose
First check that the target is healthy from another caller. If it is healthy and idle, the
caller is using a wrong host or port, or a firewall blocks it. Compare the address in the error
message with the target's real address and with the caller's last working configuration.

## Fix
Correct the address in configuration or undo the configuration change. If the address is right,
check name resolution and network rules. Do not restart the healthy target.
