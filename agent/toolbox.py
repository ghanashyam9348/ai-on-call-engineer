"""Connects an agent to MCP servers and remembers which evidence it was shown."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager

from mcp import Client, MCPError

from agent.loop import function_tool
from mcp_servers.masking import mask, mask_all

ID_KEYS = ("log_id", "example_log_id", "evidence_id", "deploy_id", "commit", "passage_id")
CALL_TIMEOUT_S = 20
WAIT_S = (0.5, 2)  # before the second and third try; every tool here only reads


class Toolbox:
    def __init__(self):
        self.specs: list[dict] = []
        self.instructions: list[str] = []
        self.evidence: dict[str, str] = {}  # ID -> the item it came with, as JSON
        self._owner: dict[str, Client] = {}
        # Told about every call: name, arguments, whether it failed.
        self.on_call: Callable[[str, dict, bool], Awaitable[None]] | None = None

    async def add(self, client: Client):
        if client.instructions:
            self.instructions.append(client.instructions)
        for tool in (await client.list_tools()).tools:
            self._owner[tool.name] = client
            self.specs.append(function_tool(tool.name, tool.description, tool.input_schema))

    def only(self, *names: str) -> "Toolbox":
        """A toolbox with just these tools and a memory of its own."""
        part = Toolbox()
        part.on_call = self.on_call
        part.specs = [s for s in self.specs if s["function"]["name"] in names]
        part._owner = {name: client for name, client in self._owner.items() if name in names}
        used = {id(client) for client in part._owner.values()}
        part.instructions = [
            client.instructions
            for client in {id(c): c for c in self._owner.values()}.values()
            if id(client) in used and client.instructions
        ]
        return part

    async def call(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Returns the result as text, and whether it is an error."""
        text, failed = await self._call(name, arguments)
        if self.on_call:
            await self.on_call(name, arguments, failed)
        return text, failed

    async def _call(self, name: str, arguments: dict) -> tuple[str, bool]:
        if name not in self._owner:
            return f"There is no tool named {name}.", True
        for wait in (*WAIT_S, None):
            try:
                async with asyncio.timeout(CALL_TIMEOUT_S):
                    result = await self._owner[name].call_tool(name, arguments)
                break
            except (TimeoutError, MCPError):
                if wait is None:
                    return f"{name} did not answer, so this was not checked.", True
                await asyncio.sleep(wait)
        if result.is_error:
            return mask(result.content[0].text), True
        # Before anything else sees it: the model, the traces, the report and the evidence.
        content = mask_all(result.structured_content)
        self._remember(content)
        return json.dumps(content, ensure_ascii=False), False

    def _remember(self, value):
        if isinstance(value, dict):
            for key in ID_KEYS:
                if value.get(key):
                    text = json.dumps(value, ensure_ascii=False)
                    # A commit appears in a deploy and in its diff: keep both.
                    known = self.evidence.get(value[key], "")
                    self.evidence[value[key]] = known if text in known else known + text
            value = list(value.values())
        if isinstance(value, list):
            for item in value:
                self._remember(item)


@asynccontextmanager
async def open_toolbox(servers: list):
    """servers: anything mcp.Client accepts, such as a server object or a command."""
    async with AsyncExitStack() as stack:
        toolbox = Toolbox()
        for server in servers:
            await toolbox.add(await stack.enter_async_context(Client(server)))
        yield toolbox
