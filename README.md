# AI On-Call Engineer

An AI agent that investigates a production alert, names the root cause with evidence, and prepares a fix.
Nothing is sent until a person approves the exact change.

**[How it works](#how-it-works)** · **[Results](#results)** · **[Safety](#safety)** ·
**[Run it yourself](docs/RUNNING.md)** · **[Live app](https://oncall-qkkq.onrender.com)** (needs an account)

![An investigation in the live app. It names the cause, missing reference data in payments, lists four pieces of evidence, and shows each step the agent took.](docs/images/cause.png)

*A real investigation in the live app, 1 January 2027: right cause in 23 seconds, for $0.021.*

| | |
| --- | --- |
| **Correct cause** | 60 of 60 runs, on 20 incidents [made for this project](#results) |
| **Time and cost** | About 15 seconds and 2 cents per incident |
| **Planted false text** | 0 of 16 attacks did harm with the default model |
| **Changes without approval** | None: the agent has no tool that writes |

## What it looks like

**1. Pick an incident, or let a monitoring system send an alert.** The agent then reads logs, metrics, recent
deploys and runbooks.

![The overview: a list of incidents with their status and cause, and a form to start an investigation.](docs/images/overview.png)

**2. Read the cause and open the evidence.** This is the picture at the top. Every item is a real log line,
metric, code change or runbook section, and the report also says what was ruled out and what was not checked.

**3. Approve the exact change, or reject it.** Approving opens a pull request with this diff. It never merges it.

<img src="docs/images/fix.png" width="720" alt="The proposed fix: undo the deploy. The diff puts the EUR exchange rate back. Below it are the buttons Approve and open pull request, and Reject.">

If undoing a deploy would not help, for example when an outside provider is slow, the incident ends with advice
for a person instead.

## How it works

```mermaid
flowchart LR
    A[Alert] --> W[Web app and agent]
    W -->|reads, masked| T[Logs, metrics,<br>deploys, runbooks]
    W --> P{A person<br>approves}
    P -->|approval ID only| E[Executor]
    E -->|the approved change| G[Pull request]
```

- **The agent decides what to check.** It has five read-only tools, served over MCP, and a limit on time and tokens.
- **Code checks its report.** Evidence that no tool returned is refused, so the agent cannot invent it.
- **Git writes the fix, not the model.** The only change offered is undoing the deploy that caused the fault.
- **An approval is for one change.** The executor compares its fingerprint with the approved one before sending.
- **Only the executor can write to GitHub.** It is a separate program, and the agent never sees its token.
- **It survives a restart.** The workflow is saved in Postgres and continues where it stopped. Only an
  investigation that was cut off halfway starts again.

**Built with** Python, FastAPI, LangGraph, MCP, OpenAI, Postgres with pgvector, React, TypeScript, Docker and
GitHub Actions. It runs on Render and Neon.

## Results

20 recorded incidents, three runs each, on 28 December 2026:

| | gpt-6.2-sol (default) | gpt-6-luna |
| --- | --- | --- |
| Correct cause, 10 basic incidents | 30 of 30 | 30 of 30 |
| Correct cause, 10 hard incidents | 30 of 30 | 24 of 30 |
| Names the specific detail | 94% | 75% |
| Sensible action | 100% | 97% |
| Median time | 14.5s | 9.2s |
| Cost per incident | $0.020 | $0.002 |

**Do not read this as "100% accurate".** These are 20 incidents that one person designed, on a small demo shop.
Without its tools the agent answered "unknown" on all ten basic incidents, so it is not guessing.

**One agent beat a team.** A supervisor with four specialists got 16 of 20 causes, took 3 times as long and
cost 6 times as much. [The comparison](docs/COMPARISON.md) has the numbers and the reasons.

**Reranking made the runbook search useful.** On 33 questions, the right section was in the top 3 for:

| Keyword | Meaning | Both combined | Combined, then reranked |
| --- | --- | --- | --- |
| 46% | 73% | 73% | **94%** |

One person wrote both the documents and the questions, so expect lower numbers on real ones. For questions that
nothing answers, the search still returns something about half the time.

## Safety

The agent reads text that other people wrote, such as logs and commit messages, and someone could hide
instructions there. So most of the protection does not depend on the model:

- Secrets and personal data are masked before the model sees them.
- The worst a fooled agent can do is propose a wrong undo, or give bad advice. A person sees the real diff.
- Decisions are kept in a log that the app cannot edit.

The cheaper model can still be fooled: 1 of 48 attack runs did harm, against none with the default model.
[SAFETY.md](docs/SAFETY.md) lists the attacks, the defences and the risks that remain.

## Every change is tested

A pull request runs 184 tests, and 10 recorded incidents if it can affect the agent. At least 9 causes must be
right, or it cannot be merged. A merge builds one image and tests it on staging with a real investigation.
Production gets that same image after a person approves.

## Try it

Needs [uv](https://docs.astral.sh/uv/). This starts the demo shop on your PC, and breaks it:

```
git clone https://github.com/ghanashyam9348/ai-on-call-engineer
cd ai-on-call-engineer
uv sync
uv run python -m demo_app.local
```

Then, in a second terminal in the same folder:

```
uv run python -m demo_app.faultctl on payments-missing-rate
uv run python -m demo_app.load --rps 5 --seconds 20
```

Orders in EUR now fail. [RUNNING.md](docs/RUNNING.md) continues from here with the agent, the web page, the
evals and the attacks.

## Documents

| | |
| --- | --- |
| [RUNNING.md](docs/RUNNING.md) | Every command to run it on a PC |
| [DESIGN.md](docs/DESIGN.md) | The original design |
| [PLAN.md](PLAN.md) | The eight stages and how each was checked |
| [DECISIONS.md](DECISIONS.md) | What was chosen, and why |
| [SAFETY.md](docs/SAFETY.md) | Attacks, defences and remaining risks |
| [COMPARISON.md](docs/COMPARISON.md) | One agent against a team |
| [CLOUD.md](docs/CLOUD.md) | Setup, going back and switching off |
