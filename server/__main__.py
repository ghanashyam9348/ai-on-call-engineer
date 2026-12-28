"""Run the web app: python -m server, then open http://localhost:8000

Settings come from environment variables or .env; docs/CLOUD.md lists them.
"""

import os
from pathlib import Path

from agent.investigate import investigate_live
from agent.setup import load_settings
from mcp_servers.repo import LocalRepo
from server.api import WEB, create_app
from server.recorded import Recordings
from server.remote import RemoteExecutor, local_executor
from server.settings import allowed_hosts, is_on, repository_name, run_app, secret, setting
from server.store import DEFAULT_URL


def main():
    load_settings()
    repository = repository_name()
    if not WEB.is_dir():
        raise SystemExit("Build the page first: cd web; npm install; npm run build")
    live = is_on("LIVE_SHOP", "true")
    database = setting("ONCALL_DATABASE_URL", DEFAULT_URL)
    token = os.environ.pop("GITHUB_TOKEN", "").strip()  # this process must not keep it
    with local_executor(database, repository, token) as nearby:
        url = setting("EXECUTOR_URL")
        app = create_app(
            database,
            investigate_live if live else None,
            LocalRepo(Path("var/shop")) if live else None,
            repository or "not-configured/shop",
            RemoteExecutor(url, secret("EXECUTOR_TOKEN")) if url else nearby,
            secret("ALERT_TOKEN"),
            int(setting("MAX_INVESTIGATIONS_PER_DAY", "50")),
            allowed_hosts(),
            Recordings(Path("recordings"), Path("var/recordings")),
            set_up=is_on("SET_UP_DATABASE", "true"),
        )
        print(f"Open http://localhost:{setting('PORT', '8000')}  (Ctrl+C stops it)", flush=True)
        try:
            run_app(app)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
