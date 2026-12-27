# AI On-Call Engineer: design and build guide

Dec 24, 2026 · @Ghanashyam panda

## Goal and scope

The system investigates a production alert, names the likely root cause with evidence, and proposes a fix that a person approves.

**In scope:** three demo services (orders, payments, inventory), six fault types, one cloud (GCP), and rollback or config-change pull requests.

**Out of scope:** automatic merging, Kubernetes, model fine-tuning and multi-tenant accounts.

The targets below are starting goals to test against, not measured results.

| Metric | Target |
| --- | --- |
| Correct root cause (component and fault type) | 70% or higher |
| Time from alert to report | Under 3 minutes |
| Model cost per incident | Under $0.25 |
| Changes made without approval | 0 |

## Architecture

An alert starts one checkpointed agent run, and the run pauses before anything changes.

![Diagram: Agents investigate, a person approves any change (system architecture: alert to approved pull request)](images/chart-957c162d7c9ffd21.png)

+ Demo app · 3 services with faults
+ Alert · Cloud Monitoring webhook
+ FastAPI + Cloud Tasks · deduplicate and queue
+ Supervisor (LangGraph) (highlighted) · plans, delegates, writes the report
+ Logs agent · errors and onset
+ Metrics agent · latency and resources
+ Code agent · deploys and diffs
+ Knowledge agent · runbooks (RAG)
+ Observability MCP server · Cloud Logging and Monitoring
+ Repo MCP server · GitHub
+ Knowledge MCP · Postgres + pgvector
+ Report · cause and evidence
+ Human approval (highlighted) · React UI
+ Executor · via repo server
+ Pull request · rollback or fix
+ Every step is traced in LangSmith and checkpointed in Postgres.
+ Demo app → Alert
+ Alert → FastAPI + Cloud Tasks
+ FastAPI + Cloud Tasks → Supervisor (LangGraph)
+ Logs agent → Observability MCP server
+ Metrics agent → Observability MCP server
+ Code agent → Repo MCP server
+ Knowledge agent → Knowledge MCP
+ Supervisor (LangGraph) → Report
+ Report → Human approval
+ Human approval → Executor
+ Executor → Pull request
+ Supervisor (LangGraph) → Logs agent, Metrics agent, Code agent, Knowledge agent

## Agents, tools and data

Each agent gets only the tools its job needs, and only the executor can write to GitHub.

| Agent | Job | Tools | Returns |
| --- | --- | --- | --- |
| Supervisor | Plan, delegate, decide when evidence is enough | None | Root-cause report |
| Logs | Find errors and when they began | `search_logs` | Findings with log IDs |
| Metrics | Spot latency, error-rate and resource changes | `query_metrics` | Findings with time ranges |
| Code | Link the onset to commits and deploys | `list_deploys`, `get_diff` | Suspect commits |
| Knowledge | Find matching runbooks and past incidents | `search_knowledge` | Cited passages |
| Executor (not an LLM) | Open the approved change | `open_pull_request` | Pull request link |

### MCP servers

- **observability:** logs and metrics, read-only
- **repo:** commits, deploys and diffs, plus the one write tool
- **knowledge:** search over runbooks and past incidents

### Shared state

The graph passes typed objects (Pydantic), not chat transcripts: the alert, each finding with its evidence ID, the hypotheses, the proposed action, the approval and the budget used. The report may answer “unknown” when evidence is weak.

### Data

- **Postgres:** incidents, LangGraph checkpoints, approvals and audit log
- **pgvector:** runbook chunks by heading, with keyword plus vector search and a reranker
- **Logs and metrics:** emitted with OpenTelemetry into Cloud Logging and Cloud Monitoring

## Reliability, safety, evals and deployment

### Reliability

- Deduplicate alerts by ID, so one incident starts one run.
- Cap each run’s steps, tokens and time.
- Retry failed tool calls with backoff, then report what could not be checked.
- Resume from the last checkpoint after a restart or an approval wait.

### Safety

- Treat log lines, commit messages and documents as untrusted data.
- Give each service its own least-privilege account.
- Require a signed-in approver, and tie the approval to the exact change shown.
- Mask secrets and personal data before text reaches the model or traces.

### Evals

- Build 30 to 50 scripted incidents, each with a known cause.
- Hold some out, and never tune prompts on them.
- Score cause, evidence, tool use, time and cost. Run each case three times.
- Compare single-agent with multi-agent on the same cases.
- Include cases with planted instructions in logs, and cases with no real fault.

### CI/CD and cloud

- **Pull request:** lint, unit and integration tests, then a 10-case eval check.
- **Merge to main:** build images, deploy to staging, smoke test, then approve production.
- **Nightly or on demand:** the full eval set.
- **Hosting:** Cloud Run, Cloud Tasks for long runs, Cloud SQL, Secret Manager, all in Terraform.
- **Access:** GitHub Actions signs in with Workload Identity Federation, so no key files.
- **Cost:** set budget alerts, and stop Cloud SQL when idle.

## Step-by-step build with Claude Code

Build in eight stages, and move on only when the stage’s check passes.

### Set up once

1. Get a paid Claude plan, then install Claude Code ([setup guide](https://code.claude.com/docs/en/setup)). On macOS, Linux or WSL run `curl -fsSL https://claude.ai/install.sh | bash`. On Windows PowerShell run `irm https://claude.ai/install.ps1 | iex`.
2. Install Git, Docker, Python and Node. Create GitHub, GCP and LangSmith accounts.
3. Make an empty repo, save this doc in it as `docs/DESIGN.md`, and run `claude` there.
4. Start in plan mode (Shift+Tab) with the first prompt below.

```text
Read docs/DESIGN.md. Don't write code yet. List anything unclear or risky,
then write PLAN.md with the eight stages and a pass/fail check for each.
Also write CLAUDE.md with the stack, commands, conventions and these rules:
one stage at a time, run tests before saying done, never commit secrets,
and record design choices in DECISIONS.md.
```

### Stage prompts

Paste one prompt per session, after `/clear`, in plan mode. Approve the plan before Claude writes code.

**1. Demo app**

```text
Plan stage 1 from docs/DESIGN.md. Build orders, payments and inventory as small
FastAPI services with Postgres in Docker Compose. Add structured logs and
OpenTelemetry. Add six faults I can switch on and off with one script, and a
load generator. Write tests. For each fault, show me the command and what I
should see in logs or metrics.
```

Check: each fault visibly breaks the app.

**2. MCP servers**

```text
Plan stage 2. Build the observability, repo and knowledge MCP servers with the
official Python SDK. Check the current MCP docs before coding. Give each tool a
clear description, typed inputs, limits on result size and useful errors. Read
from local logs for now, behind an interface we can swap for Cloud Logging.
Keep open_pull_request disabled. Write tests, including bad input.
```

Check: every tool works from a test client.

**3. Baseline agent and evals**

```text
Plan stage 3. Build one LangGraph agent that uses all read tools and returns a
typed report with evidence IDs, or "unknown". Trace it in LangSmith. Write 10
eval cases with known causes and a runner that prints accuracy, time, tokens
and cost. The agent must never see the expected answers.
```

Check: one command prints the scores. Save them as your baseline.

**4. RAG**

```text
Plan stage 4. Write realistic runbooks and past incidents. Ingest them into
pgvector, split by heading. Add keyword plus vector search, then reranking.
Build a small retrieval test set and report top-3 hit rate with and without
reranking. Do not copy eval answers into the documents.
```

Check: the right runbook is in the top 3.

**5. Multi-agent**

```text
Plan stage 5. Add a supervisor with logs, metrics, code and knowledge agents.
Each gets only its own tools and context. Run independent agents in parallel
and cap the number of steps. Keep the single agent runnable. Compare both on
the same cases and tell me honestly where multi-agent is worse.
```

Check: a side-by-side report exists.

**6. Approval and UI**

```text
Plan stage 6. Pause the graph before any change, using a Postgres checkpointer.
Build FastAPI endpoints and a React page that streams agent steps and shows the
evidence and the exact diff. Require sign-in. Only the approved diff may be sent
to open_pull_request. Test restart during approval and double-clicking approve.
```

Check: nothing reaches GitHub without approval.

**7. Safety and reliability**

```text
Plan stage 7. Act as an attacker first: list how logs, commits or runbooks
could mislead the agents. Then add alert deduplication, retries, timeouts,
budgets, secret masking and tests for each attack. Show which risks remain.
```

Check: planted instructions cause no unsafe action.

**8. Cloud and CI/CD**

```text
Plan stage 8. Write Dockerfiles, Terraform and GitHub Actions for GCP: Cloud
Run, Cloud Tasks, Cloud SQL, Secret Manager and Workload Identity Federation.
Pull requests run lint, tests and a 10-case eval. Merges deploy to staging,
smoke test, then wait for my approval for production. Show the estimated
monthly cost and terraform plan before anything is created.
```

Check: a fresh deploy works, and a failing eval blocks the merge.

Grow the eval set to 30 to 50 cases before you quote any result.

### Loop for every stage

1. Run `/clear`, then ask for a plan for that stage only.
2. Read the plan, correct it, and let Claude build.
3. Run the check yourself.
4. Ask: “Review this diff for bugs, security holes and needless complexity.”
5. Ask: “Quiz me on this stage as an interviewer would.”
6. Commit.

## Tips for working with Claude Code

- **Give it a check.** Say what “done” looks like and which command proves it.
- **Keep `CLAUDE.md` short.** Add a rule when Claude repeats a mistake.
- **Paste the whole error.** Ask for the root cause before any fix.
- **Stop it early.** Press Esc when it drifts, and use `/rewind` to undo.
- **Commit after every passing check.** You always have a safe point to return to.
- **Protect the tests.** Tell it not to weaken or delete a test to make it pass.
- **Distrust perfect scores.** Check that eval answers haven’t leaked into prompts or documents.
- **Ask for current docs.** LangGraph, LangSmith and MCP change often.
- **Guard your accounts.** Keep keys in `.env` and Secret Manager, never in chat or Git.
- **Review cloud commands.** Read anything that creates, deletes or costs money before approving it.

When stuck, use this:

```text
Stop editing. Explain what is failing, list three possible causes with the
evidence for each, and propose the smallest test that tells them apart.
```

The app’s own model calls need a separate API key with credit, so set a spending limit on it.
