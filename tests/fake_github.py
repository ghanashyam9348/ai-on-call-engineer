"""A small GitHub: enough of its API to open a pull request, and a record of every write."""

import asyncio
import json
import re

import httpx


class FakeGitHub:
    def __init__(self, files: dict[str, str]):
        self.main = "base-commit"
        self.trees = {"tree-0": dict(files)}
        self.commits = {self.main: {"tree": "tree-0", "parents": []}}
        self.branches = {"main": self.main}
        self.pulls = []
        self.writes = []
        self.fail = {}  # (method, first part of path) -> status, or None for no answer
        self.delay_s = 0
        self.recover_after = None  # how many failures until requests work again

    @property
    def transport(self):
        return httpx.MockTransport(self.handle)

    def files(self, branch: str) -> dict[str, str]:
        return self.trees[self.commits[self.branches[branch]]["tree"]]

    async def handle(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(self.delay_s)  # lets other requests in between
        return self._handle(request)

    def _handle(self, request):
        assert request.headers["authorization"] == "Bearer test-token"
        path = request.url.path.removeprefix("/repos/me/shop/")
        body = json.loads(request.content) if request.content else {}
        for (method, start), status in self.fail.items():
            if request.method == method and path.startswith(start):
                if self.recover_after == 0:
                    continue
                if self.recover_after:
                    self.recover_after -= 1
                if status is None:
                    raise httpx.ConnectError("no answer: Bearer test-token")
                return httpx.Response(status, json={})
        if request.method != "GET":
            self.writes.append((request.method, path, body))
        return self._route(request.method, path, body, request)

    def _route(self, method, path, body, request):
        if (method, path) == ("GET", "pulls"):
            head = request.url.params["head"]
            found = [p for p in self.pulls if f"me:{p['head']}" == head]
            return httpx.Response(200, json=found)
        if (method, path) == ("POST", "pulls"):
            pull = body | {"html_url": f"https://github.com/me/shop/pull/{len(self.pulls) + 1}"}
            self.pulls.append(pull)
            return httpx.Response(201, json=pull)
        if (method, path) == ("POST", "git/trees"):
            files = dict(self.trees[body["base_tree"]])
            for entry in body["tree"]:
                if "content" in entry:
                    files[entry["path"]] = entry["content"]
                else:
                    del files[entry["path"]]
            name = f"tree-{len(self.trees)}"
            self.trees[name] = files
            return httpx.Response(201, json={"sha": name})
        if (method, path) == ("POST", "git/commits"):
            name = f"commit-{len(self.commits)}"
            self.commits[name] = {"tree": body["tree"], "parents": body["parents"]}
            return httpx.Response(201, json={"sha": name})
        if (method, path) == ("POST", "git/refs"):
            self.branches[body["ref"].removeprefix("refs/heads/")] = body["sha"]
            return httpx.Response(201, json={})
        if found := re.fullmatch(r"git/refs?/heads/(.+)", path):
            branch = found[1]
            if branch not in self.branches:
                return httpx.Response(404, json={})
            if method == "PATCH":
                self.branches[branch] = body["sha"]
            return httpx.Response(200, json={"object": {"sha": self.branches[branch]}})
        if found := re.fullmatch(r"git/commits/(.+)", path):
            return httpx.Response(200, json={"tree": {"sha": self.commits[found[1]]["tree"]}})
        if found := re.fullmatch(r"contents/(.+)", path):
            files = self.trees[self.commits[request.url.params["ref"]]["tree"]]
            if found[1] not in files:
                return httpx.Response(404, json={})
            return httpx.Response(200, content=files[found[1]].encode())
        raise AssertionError(f"unexpected {method} {path}")
