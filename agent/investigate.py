"""Investigate the running demo app: python -m agent.investigate

Costs a few cents per run. Reads var/telemetry and var/shop.
"""

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path

from agent.designs import DESIGNS
from agent.llm import create_model, model_name
from agent.reporting import Result
from agent.schema import Alert
from agent.setup import load_settings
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


async def run(design: str) -> str:
    now = datetime.now(UTC)
    alert = Alert(
        alert_id=f"manual-{now:%Y%m%d-%H%M%S}",
        title="orders: customers report failed or slow requests",
        service="orders",
        fired_at=now,
    )
    result, _ = await investigate_live(alert, design=design)
    return show(result, model_name())


async def investigate_live(alert: Alert, on_call=None, design: str = "single") -> tuple:
    """Investigate the running demo app. Returns the result and what it used."""
    servers = [
        observability.build_server(LocalTelemetry(Path("var/telemetry"))),
        repo.build_server(repo.LocalRepo(Path("var/shop"))),
        knowledge.build_server(open_library()),
    ]
    return await investigate_with(servers, alert, None, on_call, design)


async def investigate_with(
    servers: list, alert: Alert, now: datetime | None, on_call=None, design: str = "single"
) -> tuple:
    """now is the time the agent believes it is; None means the real one."""
    async with open_toolbox(servers) as toolbox:
        toolbox.on_call = on_call
        result = await DESIGNS[design](alert, toolbox, create_model(), now=now)
    usage = {
        "seconds": round(result.seconds, 1),
        "tool_calls": len(result.tool_calls),
        "cost": round(result.usage.cost(model_name()), 4),
        "model": model_name(),
    }
    return result, usage


def main():
    parser = argparse.ArgumentParser(description=__doc__.split(":")[0])
    parser.add_argument("--agent", choices=DESIGNS, default="single")
    args = parser.parse_args()
    load_settings()
    print(asyncio.run(run(args.agent)))


if __name__ == "__main__":
    main()
