# Faults (stage 1)

For people only. Agents must never see this file: it holds the answers.

Start the app, then in a second terminal run `on`, the load command, and `off`:

```
uv run python -m demo_app.faultctl on NAME
uv run python -m demo_app.load --rps 5 --seconds 20
uv run python -m demo_app.faultctl off NAME
```

Switching a fault also adds to the deploy history in `var/shop`. The slow gateway and the lock have
no guilty deploy, and every fault gets a harmless "Tune health check interval" deploy as a decoy.

Measured on Windows without Docker on 27 Dec 2026, 100 orders each. Healthy: 100% ok, p95 0.07s.
Docker gave the same pattern.

| Fault | Orders ok | Status codes | What to look for |
| --- | --- | --- | --- |
| `orders-connection-leak` | 5% | 503 | orders log "could not get a database connection from the pool"; metric `db.client.connection.count` (used) stays at 10 |
| `orders-wrong-payments-url` | 0% | 502 | orders log "cannot connect to payments" with port 8099; payments gets no requests |
| `payments-missing-rate` | 67% | 502 | payments log "unhandled error" with `KeyError: 'EUR'`; only EUR orders fail |
| `payments-slow-gateway` | 0% | 504 | payments log "card network responded slowly" (about 4s); orders log "payments timed out" |
| `inventory-lock-contention` | 0% | 502, 504 | inventory log "database lock wait timed out", after "stock recount started" |
| `inventory-memory-leak` | 58%, then falling | 502 | metric `process.memory.usage` climbs past 300 MB, then "memory usage above limit" |

A wrong URL takes about 2s to fail on Windows; Linux normally refuses the connection at once.

Files: `var/telemetry/logs/<service>.jsonl` and `var/telemetry/metrics/<service>.jsonl`.
