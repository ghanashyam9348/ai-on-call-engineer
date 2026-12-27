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

## Stage 2

- **MCP Python SDK v2** (`MCPServer`, `Client`). Older v1 examples with `FastMCP` do not apply.
- **The shop's deploy history is a generated git repo** in `var/shop`, not this repo, because this
  one contains the fault switches. Its files describe the running services but do not run, so a
  traceback will not match them line by line.
- **Logs and metrics sit behind `TelemetrySource`**, deploys behind `RepoSource` and documents
  behind `KnowledgeSource`. Cloud Logging, GitHub and pgvector replace the local versions later.
- **`search_logs` groups messages** with counts and first and last times. That answers "what fails
  and since when" in one small result.
- **Metrics are ready-made** (`error_rate`, `latency_p95_seconds`) so the model does no arithmetic.
  p95 is an estimate from histogram buckets.
- **Unavailable data is an error, never an empty result.** Otherwise "could not look" reads as
  "nothing wrong".
- **`open_pull_request` is not registered** unless the server is built with `allow_writes`, and
  even then it refuses until stage 6. Agents do not see it.
- **Commit arguments must be hex hashes**, so they cannot be read as git options.
- **Knowledge search is simple keyword scoring** over three short documents until stage 4.
