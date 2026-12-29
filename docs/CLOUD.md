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
- **Go back:** in Render, the service's Events, "Rollback" on an earlier version.
- **Stop everything:** suspend the three services in Render, and disable the cloud's key at OpenAI.
