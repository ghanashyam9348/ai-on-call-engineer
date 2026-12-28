"""MCP server for deploys and code changes: python -m mcp_servers.repo"""

import json
import logging
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Protocol

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from mcp_servers.common import READ_ONLY, UNTRUSTED, End, Service, Start, check_window, with_retries

log = logging.getLogger(__name__)

MAX_DIFF = 8000


class Deploy(BaseModel):
    deploy_id: str = Field(description="Cite this as evidence.")
    service: str
    commit: str = Field(description="Pass to get_diff.")
    deployed_at: str
    author: str
    summary: str


class DeployList(BaseModel):
    total_matches: int
    deploys: list[Deploy] = Field(description="Newest first.")


class Diff(BaseModel):
    commit: str = Field(description="Cite this as evidence.")
    author: str
    committed_at: str
    message: str
    diff: str
    truncated: bool


class RepoSource(Protocol):
    def deploys(self) -> list[Deploy]: ...

    def diff(self, commit: str) -> Diff | None: ...


class PublishError(Exception):
    """The message is shown to people."""


class Executor(Protocol):
    async def open_pull_request(self, approval_id: str) -> str:
        """Raises PublishError."""


class LocalRepo:
    """Reads the generated shop history."""

    def __init__(self, root: Path):
        self.root = root

    def deploys(self) -> list[Deploy]:
        text = (self.root / "deploys.jsonl").read_text("utf-8")
        return [Deploy(**json.loads(line)) for line in text.splitlines()]

    def diff(self, commit: str) -> Diff | None:
        if self._git("cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
            return None
        shown = self._git("show", "--no-color", "--format=%H%x00%an%x00%cI%x00%B%x00", commit)
        shown.check_returncode()
        sha, author, when, message, diff = shown.stdout.split("\0", 4)
        return Diff(
            commit=sha,
            author=author,
            committed_at=when,
            message=message.strip()[:1000],
            diff=diff.strip()[:MAX_DIFF],
            truncated=len(diff.strip()) > MAX_DIFF,
        )

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        repo = self.root / "repo"
        if not (repo / ".git").is_dir():  # otherwise git would search parent folders
            raise FileNotFoundError(repo)
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(repo), *args],  # noqa: S607
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            stdin=subprocess.DEVNULL,  # stdin carries the MCP protocol
        )


def build_server(source: RepoSource, executor: Executor | None = None) -> MCPServer:
    """Without an executor the server is read-only. Agents only ever get that version."""
    server = MCPServer(
        "repo",
        instructions=(
            "Find what changed before an incident. A deploy close to the onset is a lead, not "
            f"proof: read its diff and check it explains the errors. {UNTRUSTED}"
        ),
    )

    @server.tool(annotations=READ_ONLY)
    def list_deploys(
        start: Start,
        end: End,
        service: Annotated[Service | None, Field(description="Omit for all services.")] = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> DeployList:
        """List deploys in a time window of up to 30 days, newest first."""
        check_window(start, end, timedelta(days=30))
        try:
            deploys = with_retries(source.deploys)
        except OSError as error:
            raise ToolError("Deploy history is unavailable, so this was not checked.") from error
        matches = [
            d
            for d in deploys
            if start <= datetime.fromisoformat(d.deployed_at) < end and service in (None, d.service)
        ]
        matches.sort(key=lambda d: datetime.fromisoformat(d.deployed_at), reverse=True)
        return DeployList(total_matches=len(matches), deploys=matches[:limit])

    @server.tool(annotations=READ_ONLY)
    def get_diff(
        commit: Annotated[
            str,
            Field(pattern="^[0-9a-f]{7,40}$", description="Commit hash from list_deploys."),
        ],
    ) -> Diff:
        """Show the message and code changes of one commit. Long diffs are cut."""
        try:
            diff = with_retries(lambda: source.diff(commit))
        except (OSError, subprocess.SubprocessError) as error:
            raise ToolError("The repository is unavailable, so this was not checked.") from error
        if diff is None:
            raise ToolError(f"No commit {commit}. Use a commit returned by list_deploys.")
        return diff

    if executor:

        @server.tool()
        async def open_pull_request(approval_id: str) -> str:
            """Open the pull request that a person approved. Returns its address."""
            try:
                return await executor.open_pull_request(approval_id)
            except PublishError as error:
                raise ToolError(str(error)) from error
            except Exception as error:
                log.exception("could not open a pull request")
                raise ToolError(
                    "Something went wrong. The server's log has the details."
                ) from error

    return server


def main():
    root = Path(os.environ.get("SHOP_HISTORY_DIR", "var/shop"))
    build_server(LocalRepo(root)).run()


if __name__ == "__main__":
    main()
