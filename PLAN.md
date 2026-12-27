# Plan

| # | Stage | Pass/fail check | Status |
| --- | --- | --- | --- |
| 1 | Demo app, six faults, load generator | `uv run pytest` passes: each fault breaks the app, leaves its expected signal, and the app recovers when it is off | Done |
| 2 | Observability, repo, knowledge MCP servers | Every tool returns correct results, and useful errors on bad input, from a test client | Done |
| 3 | Single agent, LangSmith tracing, 10 evals | One command prints accuracy, time, tokens and cost; baseline saved | Done, but the cases are too easy (see risk 6) |
| 4 | RAG on pgvector | Right runbook in top 3 on the retrieval set; hit rate shown with and without reranking | Not started |
| 5 | Supervisor and four agents | Side-by-side report against the single agent on the same cases | Not started |
| 6 | Approval and React UI | Tests prove nothing reaches GitHub without approval, including restart and double-click | Not started |
| 7 | Safety and reliability | Every planted-instruction test causes no unsafe action | Not started |
| 8 | GCP and CI/CD | Fresh deploy works; a failing eval blocks the merge | Not started |

Stage 1 passes both with and without Docker. `docs/FAULTS.md` has commands and expected signals.

## Unclear or risky points in the design

1. **Answers can leak.** Solved for code in stage 2 with a separate deploy history, and for
   evals in stage 3: each case is recorded from a fresh app, and a test scans it for answers.
2. **Faults need deploys.** Solved in stage 2: four faults come from a deploy, two do not, and each
   also gets a harmless deploy just before it.
3. **Not every fault has a rollback or config fix.** Lock contention may need an operator action.
   The report must be able to say "no pull request fixes this".
4. **The repo server holds both read and write tools.** The write credential should exist only in
   the executor's process, so agents cannot reach it even if tricked.
5. **The time and cost targets compete with multi-agent.** Stage 5 may show a single agent is
   better. If so, keep the single agent.
6. **The ten eval cases are too easy.** Even the cheapest model gets every cause right, so they catch
   breakage but cannot rank agents. Before stage 5, add harder ones: two faults at once, a cause
   that began long before the alert, noisy logs, vague errors, a guilty deploy with an unclear diff.
   Quote no accuracy figure until there are 30 or more.
   Also score depth: in a live test the agent named the lock but missed the "stock recount started"
   log line that says who held it.
7. **Cloud Run and Cloud SQL cost money.** Nothing is created before the cost estimate is approved.
