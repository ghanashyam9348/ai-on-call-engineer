# Runbook: database connection pool is full

## Symptoms
Requests wait and then fail with an error about getting a connection from the pool. The database
itself looks healthy and is not busy. Response times sit just above the pool's waiting limit.

## Tell a leak from overload
Compare connections in use with the number of requests. In a leak, use climbs step by step and
stays at the maximum even when traffic is light. In overload, use follows traffic and drops when
traffic drops. If neither fits, look for slow statements that hold connections for a long time.

## Fix
For a leak, undo the change that stopped returning connections; restarting only buys time. For
overload, limit incoming requests first, then consider a larger pool. Check the database's own
connection limit before raising any pool.
