# AI On-Call Engineer

Investigates a production alert, names the likely root cause with evidence, and proposes a fix that
a person approves. See [the design](docs/DESIGN.md) and [the plan](PLAN.md).

**Status:** stage 4 of 8. One agent investigates alerts, consults a library of runbooks, and reports a
cause with evidence. It cannot change anything yet.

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

## Run the agent

Put `OPENAI_API_KEY` in `.env`, and `LANGSMITH_API_KEY` too if you want traces. Logs, metrics and
diffs of the demo app are sent to both services.

Start the library of runbooks and load it (repeat the second command after editing `knowledge/`):

```
docker compose up -d --wait knowledge-db
uv run python -m mcp_servers.library
```

With the app running and a fault switched on, send some load, then:

```
uv run python -m agent.investigate
```

Set `AGENT_MODEL` to `gpt-6.2-sol` (default), `gpt-6.1-terra` or `gpt-6-luna`, and `AGENT_EFFORT` to
change how long it reasons.

## Score the agent

```
uv run python -m evals.run --repeat 3 --save NAME
```

This replays ten recorded incidents and stops starting new ones at $2 (`--max-cost`). Stage 3 baseline
from 27 December 2026, three runs per case:

| | gpt-6.2-sol | gpt-6-luna |
| --- | --- | --- |
| Correct cause | 30 of 30 | 30 of 30 |
| Sensible action | 90% | 97% |
| Median time | 10.6s | 7.1s |
| Cost per incident | $0.017 | $0.002 |

**Do not read this as "100% accurate".** The cases are too easy to tell models apart. Without its tools
the agent answers "unknown" every time, so it is not guessing.

With the library in use, `gpt-6.2-sol` keeps 30 of 30 at 13.9s and $0.019 per incident.

## Score the library search

`uv run python -m evals.retrieval` asks 33 questions that have an answer and 5 that do not. Results from
28 December 2026 on 66 sections:

| Search | Right document in top 3 | Right section in top 3 | Section first | Time |
| --- | --- | --- | --- | --- |
| Keyword | 52% | 46% | 18% | 14 ms |
| Meaning | 76% | 73% | 55% | 387 ms |
| Both combined | 79% | 73% | 46% | 395 ms |
| **Combined, then reranked** | **97%** | **94%** | **85%** | 1784 ms |

One person wrote both the documents and the questions, so expect lower numbers on real ones. For
questions that nothing answers, the search still returns something about half the time.
