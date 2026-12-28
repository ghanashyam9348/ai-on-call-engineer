"""How the web app asks the executor, which is another program, to open a pull request."""

import asyncio
import os
import secrets
import socket
import subprocess
import sys
from contextlib import contextmanager

import httpx

from mcp_servers.repo import PublishError

# A sleeping free service needs about a minute to wake. Asking again never opens a second request.
WAITS_S = (2, 5, 10, 20, 30, 30)


class RemoteExecutor:
    def __init__(self, url: str, token: str, transport: httpx.AsyncBaseTransport | None = None):
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._transport = transport
        self.waits_s = WAITS_S

    async def open_pull_request(self, approval_id: str) -> str:
        for wait in (*self.waits_s, None):
            try:
                async with httpx.AsyncClient(transport=self._transport, timeout=90) as http:
                    answer = await http.post(
                        f"{self._url}/pull-requests",
                        json={"approval_id": approval_id},
                        headers=self._headers,
                    )
                status, body = answer.status_code, answer.json()
            except (httpx.HTTPError, ValueError):  # ValueError: a waiting page of the host
                status, body = 503, {}
            if status == 200:
                return body["url"]
            if status == 409:
                raise PublishError(body["detail"])
            if status < 500 and status != 429:
                raise PublishError("The executor refused. Check EXECUTOR_URL and EXECUTOR_TOKEN.")
            if wait is None:
                raise PublishError("The executor did not answer, so try again in a minute.")
            await asyncio.sleep(wait)


class NoExecutor:
    async def open_pull_request(self, approval_id: str) -> str:
        raise PublishError("Set GITHUB_REPO and GITHUB_TOKEN in .env, then try again.")


@contextmanager
def local_executor(database_url: str, repository: str, github_token: str):
    """Start the executor beside the web app, if there is a GitHub token here."""
    if not github_token or not repository:
        yield NoExecutor()
        return
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    token = secrets.token_urlsafe(32)
    # Only what it needs, so not the OpenAI key.
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_TOKEN"))} | {
        "ONCALL_DATABASE_URL": database_url,
        "GITHUB_REPO": repository,
        "GITHUB_TOKEN": github_token,
        "EXECUTOR_TOKEN": token,
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "STOP_WITH_PARENT": "yes",
    }
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "server.executor"], env=env, stdin=subprocess.PIPE
    )
    try:
        yield RemoteExecutor(f"http://127.0.0.1:{port}", token)
    finally:
        process.terminate()
        process.wait(timeout=10)
