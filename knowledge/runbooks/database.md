# Database problems

## Requests wait for a connection
Requests fail after about two seconds with a pool error. Compare connections in use with the pool
maximum. If use stays at the maximum while traffic is normal, connections are held and not given
back. If traffic is far above normal, the pool is simply too small. Restarting frees connections
for a short time but does not fix a leak. Look for a recent change to database code.

## Statements wait for a lock
Errors mention a lock timeout. Another session holds rows this service needs. Look for a batch job
or a manual session that started just before the errors. Ending that session clears the problem.
Changing application code or raising the timeout does not.
