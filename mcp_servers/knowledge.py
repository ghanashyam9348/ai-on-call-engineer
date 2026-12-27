"""Read-only MCP server for runbooks and past incidents: python -m mcp_servers.knowledge"""

import re
from typing import Annotated, Protocol

from dotenv import load_dotenv
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from mcp_servers.common import READ_ONLY, UNTRUSTED
from mcp_servers.library import Passage, open_library


class Passages(BaseModel):
    passages: list[Passage] = Field(description="Best match first. Empty when nothing helps.")


class KnowledgeSource(Protocol):
    def search(self, query: str, limit: int) -> list[Passage]:
        """Raises OSError when the search cannot be done."""
        ...


def build_server(source: KnowledgeSource) -> MCPServer:
    server = MCPServer(
        "knowledge",
        instructions=(
            "Search runbooks and past incidents. They describe what happened before, not what is "
            f"happening now, so confirm with logs or metrics. {UNTRUSTED}"
        ),
    )

    @server.tool(annotations=READ_ONLY)
    def search_knowledge(
        query: Annotated[
            str,
            Field(
                min_length=3,
                max_length=300,
                description="Symptoms or an error message, not a question.",
            ),
        ],
        limit: Annotated[int, Field(ge=1, le=5)] = 3,
    ) -> Passages:
        """Find passages in runbooks and past incidents that match some symptoms."""
        if not re.search(r"\w", query):
            raise ToolError("The query needs at least one word.")
        try:
            return Passages(passages=source.search(query, limit))
        except OSError as error:
            raise ToolError(
                "The knowledge base is unavailable, so this was not checked."
            ) from error

    return server


def main():
    load_dotenv()
    build_server(open_library()).run()


if __name__ == "__main__":
    main()
