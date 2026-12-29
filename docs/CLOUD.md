# Cloud settings

The web app and the executor run from one image, `Dockerfile.app`. The executor's command is
`python -m server.executor`. Secrets belong in Render's settings, never in Git.

| Setting | Web app | Executor | Meaning |
| --- | --- | --- | --- |
| `ONCALL_DATABASE_URL` (secret) | yes | yes | Each with its own account, from `python -m server.accounts` |
| `GITHUB_REPO` | yes | yes | Repository of the demo shop, `owner/name` |
| `EXECUTOR_TOKEN` (secret) | yes | yes | The same random text of at least 24 characters in both |
| `GITHUB_TOKEN` (secret) | **no** | yes | For that repository only |
| `EXECUTOR_URL` | yes | | Address of the executor. Without it, no pull request can be opened |
| `KNOWLEDGE_DATABASE_URL` (secret) | yes | | The runbook library |
| `OPENAI_API_KEY` (secret) | yes | | A key of its own for the cloud, so it can be switched off alone |
| `ALERT_TOKEN` (secret) | optional | | Lets a monitoring system start investigations |
| `MAX_INVESTIGATIONS_PER_DAY` | 10 | | About 2 cents each |

The image itself sets `HOST`, `LIVE_SHOP=false` (recorded incidents only) and `SET_UP_DATABASE=false`.
Render sets `PORT` and `RENDER_EXTERNAL_HOSTNAME`. `ALLOWED_HOSTS` adds other names, such as a domain.

## Setting it up

1. **Neon:** two projects, `oncall-staging` and `oncall-production`, in Singapore. Save their connection
   strings in `var/cloud/input.env` as `STAGING_DATABASE_URL` and `PRODUCTION_DATABASE_URL`.
2. `uv run python -m cloud.setup staging`, then the same with `production`. It creates tables, limited
   accounts and the library, and writes the values for Render to `var/cloud/`.
3. **GitHub:** the image `ai-on-call-engineer` must be public under Packages.
4. **Render:** New, Blueprint, this repository. It reads `render.yaml` and asks for the secret values.
   Then switch Auto Sync off, so that only the deployment changes production.
5. **GitHub environments:**

   | Environment | Secrets | Variables |
   | --- | --- | --- |
   | `staging` | `DEPLOY_HOOK`, `SMOKE_PASSWORD` | `STAGING_URL` |
   | `production`, with you as required reviewer | `DEPLOY_HOOK`, `EXECUTOR_DEPLOY_HOOK` | `PRODUCTION_URL`, `EXECUTOR_URL` |

   Then the repository variable `CLOUD_READY` = `true`.
6. Yourself: `uv run python -m cloud.setup production --add-user NAME`.

## Every day

- **Deploy:** merge a pull request. Staging is tested by itself; production waits for your approval.
- **Tables or runbooks changed:** run `cloud.setup` for both before you merge. GitHub does not have the
  owner's database account.
- **Show the demo again:** after its pull request is merged, the shop has the fix. Put the faults back with
  `uv run python -m demo_app.publish --recorded --overwrite`. This replaces `main` in the shop's repository.

## If something is wrong

- **Staging is red:** production has not changed. Read the failed step in GitHub, fix it in a new pull request.
- **The live app is bad:** in Render, open the service, then Events, and "Rollback" on an earlier version.
  Do it for `oncall` and `oncall-executor`. Then undo the pull request in GitHub, or the next merge brings
  the fault back. *This has not been rehearsed.*
- **A key has leaked:** make a new one where it came from (OpenAI, GitHub, Neon), put it into Render's
  settings, and delete the old one. For a database account, delete `var/cloud/NAME-passwords.json`, run
  `cloud.setup` again and copy the new values into Render.
- **Stop pull requests at once:** suspend `oncall-executor`. Investigations still work.
- **Stop spending at once:** delete the key `oncall-cloud` at OpenAI.

## Switching everything off

1. In GitHub, set the variable `CLOUD_READY` to `false`, so that a merge deploys nothing.
2. In Render, delete the Blueprint, then the three services. Suspending them is enough for a pause.
3. In Neon, delete both projects. **This deletes the approvals and the history for good.**
4. Delete the key `oncall-cloud` at OpenAI, and the executor's token at GitHub.
5. Delete `var/cloud/` on the PC. It holds the owner's database accounts.
