"""Call a tool by hand over the real protocol (stdio).

python -m mcp_servers.call observability                              list its tools
python -m mcp_servers.call observability search_logs last=10m min_severity=ERROR
"""

import asyncio
import json
import re
import sys
from datetime import UTC, datetime, timedelta

from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment

SERVERS = ("observability", "repo", "knowledge")
UNITS = {"m": "minutes", "h": "hours", "d": "days"}


def parse(pairs: list[str]) -> dict:
    """key=value pairs; last=10m becomes start and end."""
    arguments = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator:
            raise ValueError(f"expected key=value, got {pair!r}")
        if key == "last":
            match = re.fullmatch(r"(\d+)([mhd])", value)
            if not match:
                raise ValueError("last must look like 10m, 2h or 7d")
            now = datetime.now(UTC)
            length = timedelta(**{UNITS[match[2]]: int(match[1])})
            arguments |= {"start": (now - length).isoformat(), "end": now.isoformat()}
        else:
            is_number = key in ("limit", "step_seconds") and value.isdigit()
            arguments[key] = int(value) if is_number else value
    return arguments


async def run(server: str, tool: str | None, arguments: dict) -> int:
    process = StdioServerParameters(
        command=sys.executable,
        args=["-m", f"mcp_servers.{server}"],
        env=get_default_environment(),
    )
    async with Client(process) as client:
        if tool is None:
            for item in (await client.list_tools()).tools:
                print(f"{item.name}: {item.description}\n")
            return 0
        result = await client.call_tool(tool, arguments)
        if result.is_error:
            print(result.content[0].text, file=sys.stderr)
            return 1
        print(json.dumps(result.structured_content, indent=2, ensure_ascii=False))
        return 0


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in SERVERS:
        sys.exit(__doc__)
    tool = sys.argv[2] if len(sys.argv) > 2 else None
    try:
        arguments = parse(sys.argv[3:])
    except ValueError as error:
        sys.exit(str(error))
    sys.exit(asyncio.run(run(sys.argv[1], tool, arguments)))


if __name__ == "__main__":
    main()
