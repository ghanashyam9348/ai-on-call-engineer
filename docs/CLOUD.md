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
