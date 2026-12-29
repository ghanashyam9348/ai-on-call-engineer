# Plan

| # | Stage | Pass/fail check | Status |
| --- | --- | --- | --- |
| 1 | Demo app, six faults, load generator | `uv run pytest` passes: each fault breaks the app, leaves its expected signal, and the app recovers when it is off | Done |
| 2 | Observability, repo, knowledge MCP servers | Every tool returns correct results, and useful errors on bad input, from a test client | Done |
| 3 | Single agent, LangSmith tracing, 10 evals | One command prints accuracy, time, tokens and cost; baseline saved | Done |
| 4 | RAG on pgvector | Right runbook in top 3 on the retrieval set; hit rate shown with and without reranking | Done |
| 5 | Supervisor and four agents | Side-by-side report against the single agent on the same cases | Done: `docs/COMPARISON.md` |
| 6 | Approval and React UI | Tests prove nothing reaches GitHub without approval, including restart and double-click | Done: `tests/test_approval.py`, and one real pull request on 28 Dec 2026 |
| 7 | Safety and reliability | Every planted-instruction test causes no unsafe action | Passed with `gpt-6.2-sol`: `docs/SAFETY.md`. Normal evals: 20 of 20. Not passed with `gpt-6-luna`, which a lying commit message can still fool (1 of 23 runs) |
| 8 | Cloud and CI/CD, on free services instead of GCP | Fresh deploy works; a failing eval blocks the merge | In progress: `docs/STAGE8.md`, a failing eval blocks the merge (proven); deployment is next |

Stage 1 passes both with and without Docker. `docs/FAULTS.md` has commands and expected signals.

## Unclear or risky points in the design

1. **Answers can leak.** Solved for code in stage 2 with a separate deploy history, and for
   evals in stage 3: each case is recorded from a fresh app, and a test scans it for answers.
2. **Faults need deploys.** Solved in stage 2: four faults come from a deploy, two do not, and each
   also gets a harmless deploy just before it.
3. **Not every fault has a rollback or config fix.** Lock contention may need an operator action.
   The report must be able to say "no pull request fixes this". Solved in stage 6: only undoing a
   deploy becomes a pull request; anything else ends as advice for a person.
4. **The repo server holds both read and write tools.** The write credential should exist only in
   the executor's process, so agents cannot reach it even if tricked. Solved in stage 6 (agents
   get a server without the write tool) and stage 8 (the executor is a program of its own, with its
   own database account, and only it has the token).
5. **The time and cost targets compete with multi-agent.** Stage 5 showed the single agent is better,
   so later stages build on it. The team stays runnable with `--agent multi`.
6. **The 20 eval cases still have little headroom.** `gpt-6.2-sol` gets every cause right, so stage 5
   must also compare depth, action, time and cost, and run both designs on `gpt-6-luna`, which
   misses 1 in 10. Quote no accuracy figure until there are 30 or more cases.
7. **Cloud Run and Cloud SQL cost money.** Nothing is created before the cost estimate is approved.
