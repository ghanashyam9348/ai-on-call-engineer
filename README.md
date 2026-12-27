# AI On-Call Engineer

Investigates a production alert, names the likely root cause with evidence, and proposes a fix that
a person approves. See [the design](docs/DESIGN.md) and [the plan](PLAN.md).

**Status:** stage 2 of 8. The demo app and the tools for reading it work; there is no agent yet.

## Run the demo app

Needs [uv](https://docs.astral.sh/uv/). Docker is optional.

```
uv sync
uv run python -m demo_app.local
```

With Docker, use `docker compose up --build` instead. Then, in a second terminal:

```
uv run python -m demo_app.load --rps 5 --seconds 20
uv run python -m demo_app.faultctl list
```

[docs/FAULTS.md](docs/FAULTS.md) shows how to break it. Run the tests with `uv run pytest`.

## Try the agent's tools

Three MCP servers read the app: `observability`, `repo` and `knowledge`. Call them by hand:

```
uv run python -m mcp_servers.call observability
uv run python -m mcp_servers.call observability search_logs last=10m min_severity=WARNING
uv run python -m mcp_servers.call observability query_metrics last=10m service=orders metric=error_rate
uv run python -m mcp_servers.call repo list_deploys last=1h
uv run python -m mcp_servers.call repo get_diff commit=HASH
uv run python -m mcp_servers.call knowledge search_knowledge "query=lock timeout"
```
