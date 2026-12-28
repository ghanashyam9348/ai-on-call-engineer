"""The only way to GitHub. It accepts an approval ID and looks up everything else itself."""

import uuid

from mcp_servers.repo import PublishError
from server.changes import Change
from server.github import GitHub
from server.store import Store


class Executor:
    def __init__(self, store: Store, github: GitHub | None):
        self.store = store
        self.github = github

    async def open_pull_request(self, approval_id: str) -> str:
        try:
            uuid.UUID(approval_id)
        except ValueError as error:
            raise PublishError("There is no such approval.") from error
        async with self.store.pool.connection() as conn, conn.transaction():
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
            if self.github is None:
                raise PublishError("Set GITHUB_REPO and GITHUB_TOKEN in .env, then try again.")
            url = await self.github.open_pull_request(change)
            await conn.execute(
                "UPDATE incidents SET pull_request_url = %s WHERE id = %s", (url, row["id"])
            )
            return url
