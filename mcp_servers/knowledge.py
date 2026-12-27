"""Read-only MCP server for runbooks and past incidents: python -m mcp_servers.knowledge"""

import math
import os
import re
from collections import Counter
from pathlib import Path
from typing import Annotated, Protocol

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from mcp_servers.common import READ_ONLY, UNTRUSTED, clip


class Passage(BaseModel):
    passage_id: str = Field(description="Cite this as evidence.")
    document: str
    heading: str
    text: str
    score: float


class Passages(BaseModel):
    passages: list[Passage] = Field(description="Best match first. Empty when nothing matches.")


class KnowledgeSource(Protocol):
    def search(self, query: str, limit: int) -> list[Passage]: ...


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class MarkdownFiles:
    """Keyword search over markdown, split by heading. Stage 4 replaces it with pgvector."""

    def __init__(self, directory: Path):
        self.directory = directory

    def search(self, query: str, limit: int) -> list[Passage]:
        passages = self._passages()
        counts = [Counter(words(f"{p.document} {p.heading} {p.text}")) for p in passages]
        for word in set(words(query)):
            containing = sum(word in c for c in counts)
            rarity = math.log((len(passages) + 1) / (containing + 0.5))
            for passage, count in zip(passages, counts, strict=True):
                passage.score += rarity * count[word] / (count[word] + 1)
        found = sorted((p for p in passages if p.score > 0), key=lambda p: -p.score)[:limit]
        for passage in found:
            passage.score = round(passage.score, 3)
        return found

    def _passages(self) -> list[Passage]:
        files = sorted(self.directory.rglob("*.md"))
        if not files:
            raise FileNotFoundError(f"no documents in {self.directory}")
        passages = []
        for file in files:
            name = file.relative_to(self.directory).as_posix()
            title, *sections = re.split(r"^## ", file.read_text("utf-8"), flags=re.MULTILINE)
            title = title.strip().removeprefix("# ")
            for number, section in enumerate(sections, 1):
                heading, _, text = section.partition("\n")
                passages.append(
                    Passage(
                        passage_id=f"{name}#{number}",
                        document=title.splitlines()[0],
                        heading=heading.strip(),
                        text=clip(text.strip(), 2000),
                        score=0,
                    )
                )
        return passages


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
        if not words(query):
            raise ToolError("The query needs at least one word.")
        try:
            return Passages(passages=source.search(query, limit))
        except OSError as error:
            raise ToolError(
                "The knowledge base is unavailable, so this was not checked."
            ) from error

    return server


def main():
    build_server(MarkdownFiles(Path(os.environ.get("KNOWLEDGE_DIR", "knowledge")))).run()


if __name__ == "__main__":
    main()
