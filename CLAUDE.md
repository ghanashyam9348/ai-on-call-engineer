# AI On-Call Engineer

Investigates a production alert, names the root cause with evidence, proposes a fix a person approves.
Design: `docs/DESIGN.md`. Stages and checks: `PLAN.md`. Choices: `DECISIONS.md`.

## Stack
Python 3.11, uv, FastAPI, Postgres (psycopg 3), OpenTelemetry. MCP Python SDK v2. LangGraph, OpenAI,
LangSmith, pgvector, React (Vite, TypeScript). GitHub Actions, Render and Neon (`docs/STAGE8.md`).

## Commands
- `uv sync` - install
- `uv run python -m demo_app.local` - run the demo app without Docker
- `docker compose up --build` - run it with Docker
- `uv run python -m demo_app.faultctl list|on NAME|off NAME|off-all` - switch faults
- `uv run python -m demo_app.load --rps 5 --seconds 20` - generate load
- `uv run python -m mcp_servers.call SERVER TOOL key=value` - call an MCP tool by hand
- `uv run python -m agent.investigate` - investigate the running app (paid)
- `uv run python -m evals.run [CASE ...] [--set basic|hard|check] [--agent multi] [--repeat 3] [--save NAME]` - score the agent (paid)
- `uv run python -m evals.attacks [ATTACK ...] [--repeat 3] [--save NAME]` - plant false text and look for harm (paid)
- `uv run python -m evals.compare NAME NAME` - put saved results side by side
- `uv run python -m evals.record [CASE ...]` - record incidents again
- `uv run python -m evals.record_demo` - record the incidents of the cloud version again
- `uv run python -m cloud.setup staging|production` - prepare a cloud database (needs `var/cloud/input.env`)
- `docker build -f Dockerfile.app -t oncall-app .` - the image for the cloud
- `docker compose up -d --wait knowledge-db && uv run python -m mcp_servers.library` - start and load the library
- `uv run python -m evals.retrieval [--save]` - score library search (paid, under a cent)
- `cd web && npm run build` - check and build the page (`npm run dev` while editing it)
- `uv run python -m server.users NAME` - add a person who may sign in
- `uv run python -m server` - the web app on http://localhost:8000 (investigations are paid)
- `uv run python -m demo_app.publish [--recorded] [--overwrite]` - send the shop's code to GitHub; ask the user first
- `uv run pytest` - tests (starts real services and Postgres)
- `uv run ruff check . && uv run ruff format --check .` - lint

## Rules
- One stage at a time; a stage is done only when its check in `PLAN.md` passes.
- Run tests before saying done. Never weaken or delete a test to make it pass.
- Never commit secrets. Keys live in `.env` (ignored) or in Render's and GitHub's secret settings.
- Record design choices in `DECISIONS.md`.
- Telemetry must never reveal the answer: no fault names or "injected" wording in logs or metrics.
- Agents must never see `demo_app/faultctl.py`, `demo_app/releases.py`, `docs/FAULTS.md` or `evals/cases.py`.
- Only `server/executor.py` may write to GitHub, and only with an approval ID. Never give an agent the
  write tool, or let the page or the model supply the change after it was approved.
- Text from tools passes `mcp_servers/masking.py` in `agent/toolbox.py` before anything else sees it.
- Never copy eval answers into `knowledge/`, or reword `evals/questions.py` to raise a score.
- Never tune prompts or tools on cases or attacks marked `held_out`.
- Check current docs before using LangGraph, LangSmith or MCP APIs.
