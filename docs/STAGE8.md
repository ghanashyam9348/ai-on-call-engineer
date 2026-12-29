# Stage 8 plan: cloud and CI/CD

Approved on 28 December 2026: public repository, email address hidden. All steps are done.

**Done means:** a fresh deploy works, and a failing eval blocks the merge.

## What changes from the design

The design names Google Cloud. Its sign-up asked for a prepayment, so this plan uses free services.

| Design | Now | Lost |
| --- | --- | --- |
| Cloud Run | Render, free plan | Always-on service; it sleeps after 15 minutes |
| Cloud SQL | Neon, free plan | Nothing that matters for a demo |
| Cloud Tasks | The workflow we have, saved in Postgres | Retries by an outside queue |
| Secret Manager | Render's and GitHub's secret settings | A central store with its own access log |
| Terraform | `render.yaml` and scripts | One tool for everything |
| Workload Identity Federation | Render deploy hooks, kept as GitHub secrets | Sign-in without stored secrets |
| Cloud Logging as the agent's source | Recorded incidents | Investigating a live system in the cloud |

## What runs where

| Part | Where | Can reach |
| --- | --- | --- |
| Production web app and agent | Render service 1 | OpenAI, its own database |
| Executor | Render service 2 | GitHub, the production database |
| Staging web app and agent | Render service 3 | OpenAI, the staging database; never GitHub |
| Production and staging databases | Two Neon projects | - |
| Images | GitHub Container Registry | - |

The three services share 750 free hours a month. One service running all month uses 744, so they must be
allowed to sleep.

## The demo in the cloud

Render services cannot share a disk, and four more processes would not fit in 512 MB. So the cloud
investigates **recorded incidents**: a person picks one, and the agent works on the saved logs, metrics and
deploys with the real model. The live shop stays on the PC.

- About five incidents, recorded for this, with neutral names. The eval cases are not used, so nobody can
  look up their answers in the page.
- At least one ends in a rollback that can be approved and becomes a real pull request.
- Afterwards the shop's repository has the fix. Showing it again needs a reset, `demo_app.publish --overwrite`.

## Steps

Each ends with passing tests and a commit. Steps 1 to 4 need no cloud account.

1. **Cloud settings.** Host, port and allowed host names from settings; HTTPS cookies behind Render's proxy;
   a health address. Local defaults stay as they are.
2. **Database rights.** Separate accounts for setup, web app and executor. The web app cannot switch off the
   append-only rules. The executor can only read approvals and save the pull request's address. Connections
   survive Neon going to sleep, and an open page stops asking the database once an incident is finished.
3. **Executor as its own service.** It accepts an approval ID and a secret token, nothing else. The GitHub
   token leaves the web app. On the PC both still start with one command.
4. **Recorded incidents, and an image for the app.** The image runs without administrator rights and holds no
   secrets, eval answers or fault scripts. Measured with 512 MB of memory and a tenth of a CPU.
5. **Checks on every pull request.** Lint, all tests and the page build, then 10 incidents with
   `gpt-6.2-sol`. The merge is blocked if fewer than 9 causes are right or a run breaks. The ten are not
   held-out cases. The paid part is skipped when nothing that affects the agent changed.
   *Proof: a pull request that spoils the agent's prompt on purpose cannot be merged.* Done on 28 December
   2026, pull request 1. One bad line in the prompt was not enough: the agent trusted the data and got 10 of
   10. Told to answer without looking at data it got 0 of 10, and the merge was blocked. So the check
   catches worse answers, not every bad instruction.
6. **Deployment.** A merge builds one image, deploys it to staging and tests it there, including one real
   investigation. Production waits for your approval in GitHub and gets the same image.
   *Proof: a deploy into empty databases works, up to a pull request.*
7. **Write it down.** README, decisions, remaining risks, and how to roll back and shut everything off.

## Result, 30 December 2026

| Check | What happened |
| --- | --- |
| A failing eval blocks the merge | Pull request 1: 0 of 10 causes right, the merge button was grey |
| A fresh deploy works | Empty Neon databases, set up by `cloud.setup`; three services created from `render.yaml` |
| A merge deploys by itself | Pull request 3: staging passed with a real investigation, production got the same image after approval |
| Up to a pull request | In the live app, recording amber: right cause in 22.5 seconds for $0.02. The file in the pull request was, byte for byte, the approved one |

One fault on the way: GitHub's image store refused the first upload for a moment. The upload is now retried.

## Cost

| | Per month |
| --- | --- |
| Render, Neon, GitHub Actions and images | $0 within the free limits |
| Checks: about $0.20 each, for 10 pull requests | $2.00 |
| Staging: about $0.02 a merge | $0.20 |
| 30 investigations by visitors or you | $0.60 |
| **Expected** | **about $3, all OpenAI** |

Building the stage costs about $1 to $2 more, once. Production is limited to 10 investigations a day, so it
can cost about $6 a month at the very most. Without a card, Render stops at its limits and sends no bill.

## Risks

1. **The repository must be public.** On GitHub's free plan, blocked merges and approval before production
   work only in public repositories. GitHub Pro would allow blocked merges in a private one, but not the
   approval. No key was found in the history. The email address in the commits was replaced before the first upload.
2. **Strangers can reach the sign-in page.** Only people you add can start an investigation, and there is a
   daily limit. Someone could still lock a known name out for 15 minutes with wrong passwords.
3. **Outside pull requests** get no secrets, so they cannot spend your credit, and their check fails.
4. **Slow.** Tested on the PC with 512 MB and a tenth of a CPU: ready after 45 seconds, five investigations
   in 17 to 34 seconds each, all with the right cause, 169 MB used. Render's own machines may differ.
5. **Alerts can be missed.** Waking takes about a minute, and a monitoring system may give up before that.
6. **Free plans change.** The limits are checked again before step 6.

## Decisions

1. Make this repository public? **Yes.**
2. Replace your email address in the existing commits with GitHub's private one before the first upload?
   **Yes**, done.
