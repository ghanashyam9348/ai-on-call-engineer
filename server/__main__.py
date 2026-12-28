"""Run the web app: python -m server, then open http://localhost:8000"""

import asyncio
import os
import re
import sys
from pathlib import Path

import uvicorn

from agent.investigate import investigate_live
from agent.setup import load_settings
from mcp_servers.repo import LocalRepo
from server.api import WEB, create_app
from server.github import GitHub
from server.store import DEFAULT_URL

PORT = 8000


def run_app(app, port: int):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    # psycopg cannot use Windows' default event loop.
    loop = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop) as runner:
        runner.run(server.serve())


def main():
    load_settings()
    repository = os.environ.get("GITHUB_REPO", "").strip()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if repository and not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        raise SystemExit("GITHUB_REPO must look like owner/name")
    alert_token = os.environ.get("ALERT_TOKEN", "").strip()
    if alert_token and len(alert_token) < 24:
        raise SystemExit("ALERT_TOKEN needs at least 24 characters")
    if not WEB.is_dir():
        raise SystemExit("Build the page first: cd web; npm install; npm run build")
    app = create_app(
        os.environ.get("ONCALL_DATABASE_URL", DEFAULT_URL),
        investigate_live,
        LocalRepo(Path("var/shop")),
        repository or "not-configured/shop",
        GitHub(token) if token and repository else None,
        alert_token,
        int(os.environ.get("MAX_INVESTIGATIONS_PER_DAY", "50")),
    )
    print(f"Open http://localhost:{PORT}  (Ctrl+C stops it)", flush=True)
    try:
        run_app(app, PORT)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
