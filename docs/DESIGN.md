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
