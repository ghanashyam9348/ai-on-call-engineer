# Decisions

## Stage 1

- **One Python package, three processes.** The services share telemetry and database code, and one
  Docker image runs any of them. Separate packages would add work without teaching anything new.
- **Faults change runtime state, not log text.** Each switch alters something real (a held row lock,
  a wrong URL, leaked connections), so errors and tracebacks arise naturally.
- **Telemetry never names a fault.** The switch endpoint is not logged or traced; otherwise the
  agent could read the answer.
- **The switch endpoint is off by default** (`FAULTS_ENABLED`), and ports bind to 127.0.0.1.
- **Logs and metrics go to JSON-lines files** through the OpenTelemetry SDK. Stage 2 reads them
  behind an interface, and stage 8 swaps in Cloud Logging and Monitoring. No local collector needed.
- **Every log line has a `log_id`**, so findings can cite evidence.
- **Metrics use delta temporality**, so a time range can be summed without tracking resets.
- **A Docker-free runner** uses `pgserver` (real Postgres binaries). Tests use it too.
- **A payment timeout marks the order `payment_unknown` and keeps the stock reserved.** The charge
  may have gone through, so releasing stock would be wrong.
- **Memory limit is enforced in the app** by rejecting requests, so the leak behaves the same with
  or without Docker.
- **Known limit:** if a stock reservation times out, the order is marked failed but the reservation
  may still have succeeded. A real shop would reconcile these; the demo does not.
