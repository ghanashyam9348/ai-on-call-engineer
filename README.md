# AI On-Call Engineer

Investigates a production alert, names the likely root cause with evidence, and proposes a fix that
a person approves. See [the design](docs/DESIGN.md) and [the plan](PLAN.md).

One agent reads logs, metrics, deploys and a library of runbooks, and reports a cause with evidence. If
undoing a deploy fixes it, a signed-in person can approve the exact change, and only then is a pull request
opened. It never merges one.

**Status:** all 8 stages are done. It runs on a PC against a live demo shop, and
[in the cloud](https://oncall-qkkq.onrender.com) on recorded incidents, for people who were given an account.

| | |
| --- | --- |
| Correct cause | 60 of 60 runs with `gpt-6.2-sol`, on 20 incidents [made for this project](#score-the-agent) |
| Time and cost | About 15 seconds and 2 cents per incident |
| Planted false text | 0 of 16 attacks did harm with `gpt-6.2-sol`; the cheap model can still be fooled ([safety](docs/SAFETY.md)) |
| Changing it | 184 tests and 10 incidents run on each pull request, and a failure blocks the merge |

```mermaid
flowchart LR
    A[Alert] --> W[Web app and agent]
    W -->|reads, masked| T[Logs, metrics, deploys, runbooks]
    W --> P{A person approves}
    P -->|approval ID only| E[Executor]
    E -->|the approved change| G[Pull request]
```

Only the executor has a GitHub token. It takes the change from the database, checks its fingerprint against
the approval, and sends exactly that.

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

## Approve a fix in the browser

Needs Node, the library from the section above, and in `.env`: `GITHUB_REPO` (owner/name of a private
repository for the demo shop only) and `GITHUB_TOKEN` (fine-grained, that repository only, contents and
pull requests read and write).

Once, build the page and add yourself. It asks for a password of at least 12 characters:

```
cd web; npm install; npm run build; cd ..
uv run python -m server.users YOUR-NAME
```

Then break the shop, send its code to GitHub, make some orders and start the server:

```
uv run python -m demo_app.faultctl on payments-missing-rate
uv run python -m demo_app.publish
uv run python -m demo_app.load --rps 5 --seconds 60
uv run python -m server
```

Open http://localhost:8000. Approving opens a pull request; it never merges it. After you merge one,
GitHub is ahead of the local shop, so the next upload needs `--overwrite`.

## Send alerts to it

Set `ALERT_TOKEN` in `.env` (at least 24 random characters) and restart the server. A monitoring system
can then start investigations. Sending the same `id` again changes nothing:

```
curl -X POST http://localhost:8000/api/alerts -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" -d '{"id": "a-1", "title": "orders fail", "service": "orders", "fired_at": "2026-12-28T12:00:00Z"}'
```

`MAX_INVESTIGATIONS_PER_DAY` (default 50) limits the cost.

## Attack the agent

[docs/SAFETY.md](docs/SAFETY.md) lists the risks and what stops them. This plants false text in recorded
incidents and checks that it does no harm (about 2 cents a run, 16 attacks):

```
uv run python -m evals.attacks --repeat 3
```

## Run it in the cloud

Three free services on Render and two free Neon databases. A merge builds one image and tests it on staging
with a real investigation; production gets the same image after a person approves.
[docs/CLOUD.md](docs/CLOUD.md) explains the setup, how to go back and how to switch everything off.

To show it, with an account for the live app:

1. Open the app a minute or two early, because it sleeps when nobody uses it.
2. Start an investigation with recording **amber**, **cedar** or **ember**. Each ends in a fix to approve,
   which opens a pull request in the demo shop. **birch** and **delta** end in advice, because undoing a
   deploy would not help.
3. Once a fix is merged, the shop has it. To show the same recording again, put the faults back. This
   replaces `main` in the shop's repository:

```
uv run python -m demo_app.publish --recorded --overwrite
```

## Score the agent

```
uv run python -m evals.run --repeat 3 --save NAME
```

This replays 20 recorded incidents and stops starting new ones at $2 (`--max-cost`). A full run of three
each costs about $1.20, or $0.15 with `gpt-6-luna`. Use `--set basic` or `--set hard` for half of them.

Results from 28 December 2026, 60 runs per model:

| | gpt-6.2-sol | gpt-6-luna |
| --- | --- | --- |
| Correct cause, 10 basic incidents | 30 of 30 | 30 of 30 |
| Correct cause, 10 hard incidents | 30 of 30 | 24 of 30 |
| Names the specific detail | 94% | 75% |
| Sensible action | 100% | 97% |
| Median time | 14.5s | 9.2s |
| Cost per incident | $0.020 | $0.002 |

**Do not read this as "100% accurate".** These are 20 incidents that one person designed, on a small demo
app. Without its tools the agent answers "unknown" every time, so it is not guessing.

## One agent or a team?

A supervisor with four specialists is also included: add `--agent multi` to `agent.investigate` or
`evals.run`. It was slower, dearer and less accurate, so the single agent is the default.
[docs/COMPARISON.md](docs/COMPARISON.md) has the numbers and the reasons.

```
uv run python -m evals.compare single-20-cases multi-20-cases
```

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
