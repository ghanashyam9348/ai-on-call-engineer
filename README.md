# AI On-Call Engineer

Investigates a production alert, names the likely root cause with evidence, and proposes a fix that
a person approves. See [the design](docs/DESIGN.md) and [the plan](PLAN.md).

**Status:** stage 1 of 8. The demo app and its faults work; there is no agent yet.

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
