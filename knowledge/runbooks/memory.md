# Runbook: a process runs out of memory

## Symptoms
Memory rises without coming back down, then the process is killed or starts refusing work to
protect itself. Restarting helps for a while and the rise begins again.

## Tell growth from a spike
Plot memory against the number of requests handled. Growth in step with requests means something
is kept for each request, such as an unlimited cache. A single jump means one unusually large
request or batch.

## Fix
For steady growth, undo the change that introduced the retained data, and give any cache a size
limit. For a jump, limit request size. Raising the memory limit only delays the next failure.
