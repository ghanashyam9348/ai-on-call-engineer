"""Settings from environment variables, for the web app and the executor."""

import asyncio
import os
import re
import sys

import uvicorn

LOCAL_HOSTS = ("localhost", "127.0.0.1")


def run_app(app):
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    # The access log would hold nothing useful, and a health check every few seconds.
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    # psycopg cannot use Windows' default event loop.
    loop = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop) as runner:
        runner.run(uvicorn.Server(config).serve())


def health() -> dict:
    """The version tells a deployment when the new one answers."""
    return {"ok": True, "version": setting("VERSION", "unknown")}


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def secret(name: str) -> str:
    value = setting(name)
    if value and len(value) < 24:
        raise SystemExit(f"{name} needs at least 24 characters")
    return value


def is_on(name: str, default: str) -> bool:
    value = setting(name, default).lower()
    if value not in ("true", "false"):
        raise SystemExit(f"{name} must be true or false")
    return value == "true"


def repository_name() -> str:
    repository = setting("GITHUB_REPO")
    if repository and not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        raise SystemExit("GITHUB_REPO must look like owner/name")
    return repository


def allowed_hosts() -> tuple[str, ...]:
    # Render sets RENDER_EXTERNAL_HOSTNAME itself.
    names = f"{setting('ALLOWED_HOSTS')},{setting('RENDER_EXTERNAL_HOSTNAME')}".split(",")
    return (*LOCAL_HOSTS, *(n.strip() for n in names if n.strip()))
