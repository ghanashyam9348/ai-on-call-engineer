# Plan

| # | Stage | Pass/fail check | Status |
| --- | --- | --- | --- |
| 1 | Demo app, six faults, load generator | `uv run pytest` passes: each fault breaks the app, leaves its expected signal, and the app recovers when it is off | Done |
| 2 | Observability, repo, knowledge MCP servers | Every tool returns correct results, and useful errors on bad input, from a test client | Not started |
| 3 | Single agent, LangSmith tracing, 10 evals | One command prints accuracy, time, tokens and cost; baseline saved | Not started |
| 4 | RAG on pgvector | Right runbook in top 3 on the retrieval set; hit rate shown with and without reranking | Not started |
| 5 | Supervisor and four agents | Side-by-side report against the single agent on the same cases | Not started |
| 6 | Approval and React UI | Tests prove nothing reaches GitHub without approval, including restart and double-click | Not started |
| 7 | Safety and reliability | Every planted-instruction test causes no unsafe action | Not started |
| 8 | GCP and CI/CD | Fresh deploy works; a failing eval blocks the merge | Not started |

Stage 1 passes both with and without Docker. `docs/FAULTS.md` has commands and expected signals.

## Unclear or risky points in the design

1. **Answers can leak through the code.** `get_diff` on this repo would show the fault switches.
   Stage 2 needs a separate demo repo, or a deploy history holding only realistic diffs.
2. **Faults need deploys.** The Code agent links onset to a deploy, but switching a fault makes no
   commit. Stage 2 must pair relevant faults with a deploy record, plus innocent decoy deploys.
3. **Not every fault has a rollback or config fix.** Lock contention may need an operator action.
   The report must be able to say "no pull request fixes this".
4. **The repo server holds both read and write tools.** The write credential should exist only in
   the executor's process, so agents cannot reach it even if tricked.
5. **The time and cost targets compete with multi-agent.** Stage 5 may show a single agent is
   better. If so, keep the single agent.
6. **Ten eval cases are few.** One case moves accuracy by 10 points, so quote no result until 30+.
7. **Cloud Run and Cloud SQL cost money.** Nothing is created before the cost estimate is approved.
