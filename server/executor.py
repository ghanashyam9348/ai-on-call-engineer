"""The only way to GitHub. It accepts an approval ID and looks up everything else itself.

It runs as a program of its own, python -m server.executor, so that the program with the agent
never holds the GitHub token.
"""

import asyncio
import hmac
import os
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from mcp_servers.repo import PublishError
from server.changes import Change
from server.github import GitHub
from server.settings import health, repository_name, run_app, secret, setting
from server.store import open_pool


class Executor:
    def __init__(self, pool, repository: str, github: GitHub):
        self.pool = pool
        self.repository = repository  # changes for any other are refused
        self.github = github

    async def open_pull_request(self, approval_id: str) -> str:
        try:
            uuid.UUID(approval_id)
        except ValueError as error:
            raise PublishError("There is no such approval.") from error
        async with self.pool.connection() as conn, conn.transaction():
            # The row lock makes a second call wait, then find the pull request of the first.
            found = await conn.execute(
                "SELECT i.id, i.change, i.pull_request_url, d.digest "
                "FROM decisions d JOIN incidents i ON i.id = d.incident_id "
                "WHERE d.approval_id = %s AND d.approved FOR UPDATE OF i",
                (approval_id,),
            )
            row = await found.fetchone()
            if row is None:
                raise PublishError("There is no such approval.")
            if row["pull_request_url"]:
                return row["pull_request_url"]
            change = Change(**row["change"])
            if change.digest != row["digest"]:
                raise PublishError("The change is not the one that was approved. Nothing was sent.")
            if change.repository != self.repository:
                raise PublishError("The change is for another repository. Nothing was sent.")
            url = await self.github.open_pull_request(change)
            await conn.execute(
                "UPDATE incidents SET pull_request_url = %s WHERE id = %s", (url, row["id"])
            )
            return url


class Approval(BaseModel):
    approval_id: uuid.UUID


def create_executor_app(database_url: str, repository: str, github: GitHub, token: str) -> FastAPI:
    if len(token) < 24:
        raise ValueError("the executor's token needs at least 24 characters")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with open_pool(database_url) as pool:
            app.state.executor = Executor(pool, repository, github)
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def check(authorization: str):
        if not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "Wrong token.")

    @app.get("/health")
    async def get_health():
        return health()

    @app.post("/pull-requests")
    async def open_pull_request(body: Approval, authorization: Annotated[str, Header()] = ""):
        check(authorization)
        # Shielded: a caller that gives up must not leave a pull request that nobody recorded.
        work = asyncio.create_task(app.state.executor.open_pull_request(str(body.approval_id)))
        try:
            return {"url": await asyncio.shield(work)}
        except PublishError as reason:
            raise HTTPException(409, str(reason)) from reason

    return app


def _stop_with_parent():
    """When python -m server started this program, the pipe closes as soon as that one is gone."""

    def wait():
        os.read(0, 1)
        os._exit(0)

    threading.Thread(target=wait, daemon=True).start()


def main():
    needed = ("ONCALL_DATABASE_URL", "GITHUB_REPO", "GITHUB_TOKEN", "EXECUTOR_TOKEN")
    if missing := [name for name in needed if not setting(name)]:
        raise SystemExit(f"Set {', '.join(missing)}")
    if os.environ.pop("STOP_WITH_PARENT", ""):
        _stop_with_parent()
    github = GitHub(setting("GITHUB_TOKEN"))
    database = setting("ONCALL_DATABASE_URL")
    run_app(create_executor_app(database, repository_name(), github, secret("EXECUTOR_TOKEN")))


if __name__ == "__main__":
    main()
