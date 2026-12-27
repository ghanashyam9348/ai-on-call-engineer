# Runbook: sudden increase in traffic

## Symptoms
Request count is several times higher than at the same hour last week. Every service slows down
together, and queues and pools fill at the same time.

## Diagnose
Check whether the traffic comes from a campaign, a crawler or a client that retries without
waiting. Retries show up as the same order or customer repeated many times.

## Fix
Limit the noisy client first. Then add capacity where the queue is longest. Switch off optional
features before you reject checkouts.
