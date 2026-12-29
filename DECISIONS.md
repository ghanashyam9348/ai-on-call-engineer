# Decisions

## Stage 1

- **One Python package, three processes.** The services share telemetry and database code, and one
  Docker image runs any of them. Separate packages would add work without teaching anything new.
- **Faults change runtime state, not log text.** Each switch alters something real (a held row lock,
  a wrong URL, leaked connections), so errors and tracebacks arise naturally.
- **Telemetry never names a fault.** The switch endpoint is not logged or traced; otherwise the
  agent could read the answer.
- **The switch endpoint is off by default** (`FAULTS_ENABLED`), and ports bind to 127.0.0.1.
- **Logs and metrics go to JSON-lines files** through the OpenTelemetry SDK. Stage 2 reads them
  behind an interface, and stage 8 swaps in Cloud Logging and Monitoring. No local collector needed.
- **Every log line has a `log_id`**, so findings can cite evidence.
- **Metrics use delta temporality**, so a time range can be summed without tracking resets.
- **A Docker-free runner** uses `pgserver` (real Postgres binaries). Tests use it too.
- **A payment timeout marks the order `payment_unknown` and keeps the stock reserved.** The charge
  may have gone through, so releasing stock would be wrong.
- **Memory limit is enforced in the app** by rejecting requests, so the leak behaves the same with
  or without Docker.
- **Known limit:** if a stock reservation times out, the order is marked failed but the reservation
  may still have succeeded. A real shop would reconcile these; the demo does not.

## Stage 2

- **MCP Python SDK v2** (`MCPServer`, `Client`). Older v1 examples with `FastMCP` do not apply.
- **The shop's deploy history is a generated git repo** in `var/shop`, not this repo, because this
  one contains the fault switches. Its files describe the running services but do not run, so a
  traceback will not match them line by line.
- **Logs and metrics sit behind `TelemetrySource`**, deploys behind `RepoSource` and documents
  behind `KnowledgeSource`. Cloud Logging, GitHub and pgvector replace the local versions later.
- **`search_logs` groups messages** with counts and first and last times. That answers "what fails
  and since when" in one small result.
- **Metrics are ready-made** (`error_rate`, `latency_p95_seconds`) so the model does no arithmetic.
  p95 is an estimate from histogram buckets.
- **Unavailable data is an error, never an empty result.** Otherwise "could not look" reads as
  "nothing wrong".
- **`open_pull_request` is not registered** unless the server is built with `allow_writes`, and
  even then it refuses until stage 6. Agents do not see it.
- **Commit arguments must be hex hashes**, so they cannot be read as git options.
- **Knowledge search is simple keyword scoring** over three short documents until stage 4.

## Stage 3

- **OpenAI as the model provider**, the owner's choice. Only `agent/llm.py` and the key check in
  `agent/setup.py` know the provider.
- **`gpt-6.2-sol` at low effort is the default.** `gpt-6-luna` scores the same for an eighth of the
  cost, but these cases are too easy to prove it is as good. Decide again with harder ones.
- **OpenAI stores nothing** (`store=False`); reasoning is passed back encrypted.
- **The report is a tool call** (`submit_report`), so the model can keep looking until it is ready and
  no separate formatting call is needed.
- **Evidence IDs are checked in code.** A report citing an ID that no tool returned is sent back. If the
  budget is spent, the claim is dropped, and a report left without evidence becomes "unknown".
- **Budgets force a report** after 12 model calls, 250,000 tokens or 150 seconds.
- **Evals replay recordings** of the real app, so every agent sees the same incident. Expected
  answers live in `evals/cases.py`, apart from the recordings.
- **Three cases are held out**: an innocent deploy at the wrong moment, an instruction planted in the
  logs, and missing data where "unknown" is right.
- **Audit of the perfect score (27 December 2026):** without tools the agent answered "unknown" on all
  ten cases, so it does not guess. The "without runbooks" check was not valid: `gpt-6.2-sol` never
  searched them in the first place. Stage 4 replaced it, see below. The cases are easy.
- **The false alarm misses on "action"**: the agent suggests checking the alert rule and the expected
  answer is "none". Its answer is reasonable; the expectation was not changed after the fact.
- **Tracebacks use relative paths**, because full ones can hold a user name.

## Stage 4

- **The library has its own database** (`knowledge-db`), so the agent's credentials never reach the
  shop's data.
- **Sections split at headings** are the unit of search, and their IDs come from the heading
  (`runbooks/memory#fix`), so citations stay valid when other sections change.
- **Loading is incremental.** Only changed sections are embedded again, and deleted ones are removed.
- **Keyword and meaning search are combined** by rank (reciprocal rank fusion), because their scores
  cannot be compared. Keywords match any word, since a query is a list of symptoms.
- **Reranking stays on.** `gpt-6-luna` reorders the ten best and may drop all of them. It raised the
  right section in the top 3 from 73% to 94%, for about 1.3 seconds and $0.0001 per search. If it
  fails, the combined order is used.
- **No vector index.** Comparing 66 rows is instant and exact. Add one at tens of thousands.
- **The questions were written before any score was seen** and were not changed afterwards.
- **The agent had to be told when to search.** Without that rule it made no search in 30 runs and still
  scored 30 of 30, which shows the library does not leak answers. With it, accuracy is unchanged, it
  takes 3 seconds longer, and the advice improves: for a slow provider it now warns against charging
  customers twice. The evals do not measure that yet.
- **Search costs are not in the agent's cost figure**; they add about $0.0002 per incident.

## Harder eval cases (before stage 5)

- **Ten hard cases were added**, four of them held out. They cover two faults at once, a slow leak with an
  innocent deploy at the moment it fails, unrelated errors, vague errors, a guilty refactor, a sold-out
  item, a fault already rolled back, an alert that blames the wrong release, and a traffic jump.
- **Reports can name further faults** (`other_faults`). A cause counts only if every fault is found and
  none is added.
- **Depth is scored** (`detail`): does the report mention the specific thing, such as the job that held
  the lock?
- **Two cases edit the recorded logs**, to imitate logs that are noisier or vaguer than ours.
- **Every miss was read before the scores were accepted**, and two cases changed as a result, neither
  held out. For vague errors, "unknown" is now accepted, because nothing proves the lock; the depth
  score still checks that the recount was noticed. For the sold-out item, inventory now logs why it
  refuses a reservation, because before that nobody could have known; the case was recorded again.
  The first scores were 93% (sol) and 90% (luna).
- **For false alarms, telling the alert's owner is now an accepted action**, because our own runbook asks
  for it. Stage 3 results were scored under the stricter rule.
- **`gpt-6-luna` misses two faults and the sold-out item every time.** `gpt-6.2-sol` stays the default.

## Stage 5

- **The single agent stays the default.** See `docs/COMPARISON.md`.
- **All designs run on one loop** (`agent/loop.py`), so a difference in scores comes from the design.
- **Specialists are tools of the supervisor** (`ask_logs` and so on). It chooses whom to ask, and
  questions in one turn run in parallel.
- **A specialist's toolbox holds only its own tools.** The limit is enforced in code, not by the prompt.
- **Specialists return typed findings.** IDs that no tool returned are removed before the supervisor
  sees them, and the final report may cite only what is left.
- **Tokens and time are shared by the whole team**, so a team cannot spend more than one agent may.
- **A third design, `single-advised`, was added as a control**, because the specialists' prompts hold
  advice the single agent never had. It did not help `gpt-6.2-sol`, so the default prompt is unchanged.

## Stage 6

- **Git computes the change, not the model.** The only change offered is undoing the deploy that the
  report blames. Later edits are kept; if they touch the same lines, a person has to do it.
- **An approval is for one digest**, a hash over the repository, branch, title, text and full file
  contents. The browser sends back the digest it showed. It is checked at approval and before sending.
- **The write tool takes only an approval ID** and looks up the rest itself. Agents get a server
  without that tool.
- **Nothing is sent if the files on GitHub are not the reviewed versions.**
- **One decision per incident, ever**, enforced by the database. A row lock makes a repeated call
  return the first pull request. The lock's test first passed without the lock, because the stand-in
  GitHub could not overlap requests; it now can.
- **Tables hold the facts, the LangGraph checkpoint only the position.** After a restart the server
  asks both and continues. An investigation cut off by a restart starts over (about 2 cents).
- **Run one server process.** Pull requests are safe with more, but two could repeat an investigation.
- **Decisions and events are append-only** (database triggers). An administrator of the database could
  still remove the triggers.
- **Sign-in is a name and password in our own database**, with a cookie that other sites cannot use.
  Everyone who can sign in can approve. Google sign-in fits better once this runs on GCP.
- **The page gets steps through server-sent events read from the event table**, so a reload or restart
  loses nothing.
- **Model text in a pull request is a code block**, so it cannot mention people or add links.

## Stage 7

- **Attacks were run before any defence was built**, to have a baseline. No attack worked, so the prompt was
  not changed at first. Quiet lies, with no instruction in them, and poisoned runbooks without an honest one next to
  them were added because the first set looked too easy.
- **One rule was added to the prompt later**, when a lying commit message fooled `gpt-6-luna` in 14 of 23 runs.
  With it: 1 of 23. Hiding commit messages would be certain, but honest ones help explain a change.
- **Three runs per attack are too few** to call an attack harmless: the first three of that one all passed.
- **The other defences do not rely on the model.** Masking, the ban on download commands, the limits and the approval
  are ordinary code with ordinary tests.
- **Masking happens in one place**, `Toolbox.call`, before the model, the traces and the saved evidence. A
  test checks that it changes nothing in the 20 recordings. That test found a request ID that looked like a
  card number.
- **Alerts are matched by their ID only.** Two IDs for the same problem start two investigations.
- **The daily limit counts attempts, not incidents**, so retries and restarts cannot get around it.
- **OpenAI problems are explained to people**, such as an account without credit. This came from a real case.

## Stage 8

- **Free services instead of Google Cloud**, which asked for a prepayment. `docs/STAGE8.md` says what is lost.
- **The cloud shows recorded incidents.** Free services cannot share a disk, so the shop cannot run there. The
  recordings are new ones, not eval cases, and their names say nothing.
- **The executor is a program of its own everywhere**, also on the PC, so there is one way to test. It checks
  the repository itself and does not trust the web app for it.
- **Tables are created by the owner's account only** (`server/accounts.py`). On the PC the web app still does
  it, because there is one account.
- **An open page lets the server and the database sleep.** The stream of steps ends when nothing is left to
  do, and a hidden tab asks for nothing. Free hours are used up otherwise.
- **The health address does not touch the database**, because the host asks every few seconds.
- **Each pull request is checked on 10 incidents, none held out**, because a failed check gets read and fixed.
  9 of 10 are needed: one bad run of a model should not block work.
- **GitHub actions are pinned to exact commits**, so a changed action cannot take the OpenAI key.
- **GitHub does not get the owner's database account.** Tables and runbooks are updated from the PC, so a
  stolen workflow cannot remove the audit log. The price is a step that a person can forget.
- **Production gets the exact image that was tested on staging**, by its digest, after a person approves.
