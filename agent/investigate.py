"""Investigate the running demo app: python -m agent.investigate

Costs a few cents per run. Reads var/telemetry and var/shop.
"""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from agent.llm import create_model, model_name
from agent.schema import Alert
from agent.setup import load_settings
from agent.single import Result, investigate
from agent.toolbox import open_toolbox
from mcp_servers import knowledge, observability, repo
from mcp_servers.library import open_library
from mcp_servers.telemetry_source import LocalTelemetry


def show(result: Result, model: str) -> str:
    report = result.report
    lines = [
        f"Cause:     {report.fault_type} in {report.component}",
        f"Started:   {report.started_at or 'unknown'}",
        f"Summary:   {report.summary}",
        f"Deploy:    {report.suspect_deploy_id or 'none to blame'}",
        f"Proposal:  {report.action} - {report.action_detail}",
        "Evidence:",
        *(f"  - {e.claim} [{e.evidence_id}]" for e in report.evidence),
        "Ruled out:",
        *(f"  - {x}" for x in report.ruled_out),
    ]
    if report.not_checked:
        lines += ["Not checked:", *(f"  - {x}" for x in report.not_checked)]
    lines.append(
        f"({result.seconds:.0f}s, {len(result.tool_calls)} tool calls, "
        f"${result.usage.cost(model):.3f}, {model})"
    )
    return "\n".join(lines)


async def run() -> str:
    now = datetime.now(UTC)
    alert = Alert(
        alert_id=f"manual-{now:%Y%m%d-%H%M%S}",
        title="orders: customers report failed or slow requests",
        service="orders",
        fired_at=now,
    )
    servers = [
        observability.build_server(LocalTelemetry(Path("var/telemetry"))),
        repo.build_server(repo.LocalRepo(Path("var/shop"))),
        knowledge.build_server(open_library()),
    ]
    async with open_toolbox(servers) as toolbox:
        return show(await investigate(alert, toolbox, create_model()), model_name())


def main():
    load_settings()
    print(asyncio.run(run()))


if __name__ == "__main__":
    main()
