"""Opens a pull request with exactly the files of an approved change."""

import asyncio
from urllib.parse import quote

import httpx

from mcp_servers.repo import PublishError
from server.changes import Change

API = "https://api.github.com"


class GitHub:
    def __init__(self, token: str, transport: httpx.AsyncBaseTransport | None = None):
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "oncall-agent",
        }
        self._transport = transport
        self.waits_s = (1, 4)  # before the second and third try

    async def open_pull_request(self, change: Change) -> str:
        """Returns the address of the pull request. Safe to repeat: it finds an earlier one."""
        for wait in (*self.waits_s, None):
            try:
                return await self._try(change)
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                if wait is None or (status < 500 and status != 429):
                    raise PublishError(_explain(status)) from error
            except httpx.HTTPError as error:
                if wait is None:
                    raise PublishError("GitHub could not be reached.") from error
            await asyncio.sleep(wait)

    async def _try(self, change: Change) -> str:
        async with httpx.AsyncClient(
            base_url=f"{API}/repos/{change.repository}/",
            headers=self._headers,
            transport=self._transport,
            timeout=20,
        ) as http:
            return await self._open(http, change)

    async def _open(self, http: httpx.AsyncClient, change: Change) -> str:
        owner = change.repository.split("/")[0]
        known = await _call(
            http,
            "GET",
            "pulls",
            params={"head": f"{owner}:{change.branch}", "base": change.base, "state": "all"},
        )
        if known:
            return known[0]["html_url"]

        base = (await _call(http, "GET", f"git/ref/heads/{change.base}"))["object"]["sha"]
        current = {f.path: await _content(http, f.path, base) for f in change.files}
        if all(current[f.path] == _bytes(f.after) for f in change.files):
            raise PublishError("GitHub already has this fix, so nothing was sent.")
        for file in change.files:
            if current[file.path] != _bytes(file.before):
                raise PublishError(
                    f"{file.path} on GitHub is not the version that was reviewed, so nothing was "
                    "sent. Bring the repository up to date, or investigate again."
                )
        base_tree = (await _call(http, "GET", f"git/commits/{base}"))["tree"]["sha"]
        entries = [
            {"path": f.path, "mode": "100644", "type": "blob"}
            | ({"sha": None} if f.after is None else {"content": f.after})
            for f in change.files
        ]
        tree = await _call(
            http, "POST", "git/trees", json={"base_tree": base_tree, "tree": entries}
        )
        commit = await _call(
            http,
            "POST",
            "git/commits",
            json={
                "message": f"{change.title}\n\n{change.body}",
                "tree": tree["sha"],
                "parents": [base],
            },
        )
        await self._point_branch(http, change.branch, commit["sha"])
        pull = await _call(
            http,
            "POST",
            "pulls",
            json={
                "title": change.title,
                "body": change.body,
                "head": change.branch,
                "base": change.base,
            },
        )
        return pull["html_url"]

    async def _point_branch(self, http: httpx.AsyncClient, branch: str, commit: str):
        ref = await http.get(f"git/ref/heads/{branch}")
        if ref.status_code == 404:
            await _call(
                http, "POST", "git/refs", json={"ref": f"refs/heads/{branch}", "sha": commit}
            )
            return
        ref.raise_for_status()
        # Left by an attempt that stopped before it opened the pull request.
        await _call(http, "PATCH", f"git/refs/heads/{branch}", json={"sha": commit, "force": True})


async def _call(http: httpx.AsyncClient, method: str, path: str, **options):
    response = await http.request(method, path, **options)
    response.raise_for_status()
    return response.json()


async def _content(http: httpx.AsyncClient, path: str, commit: str) -> bytes | None:
    response = await http.get(
        f"contents/{quote(path)}",
        params={"ref": commit},
        headers={"Accept": "application/vnd.github.raw+json"},
    )
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.content


def _bytes(text: str | None) -> bytes | None:
    return None if text is None else text.encode()


def _explain(status: int) -> str:
    if status == 401:
        return "GitHub did not accept the token. Check GITHUB_TOKEN."
    if status in (403, 404):
        return (
            "GitHub refused. Check that GITHUB_REPO is right, holds the shop's code, and that the "
            "token may read and write its contents and pull requests."
        )
    return f"GitHub answered with an error ({status}). Try again."
