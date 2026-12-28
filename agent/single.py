"""One agent that uses every read tool."""

from datetime import UTC, datetime

from agent.loop import Budget, Ledger, run_loop
from agent.reporting import RULES, SHOP, Result, question, submit_report
from agent.schema import Alert
from agent.toolbox import Toolbox

PROMPT = f"""\
You are the on-call engineer for a small shop. Find the root cause of an alert and submit a report.

{SHOP}
How to work:
- Be fast. Submit your report in the first turn, from the alert alone, without calling other tools.
- If you cannot be sure, submit "unknown".

Rules:
{RULES}"""


async def investigate(
    alert: Alert,
    toolbox: Toolbox,
    model,
    now: datetime | None = None,
    budget: Budget | None = None,
    trace: dict | None = None,
    advice: tuple[str, ...] = (),
) -> Result:
    ledger = Ledger()
    report = await run_loop(
        name="single-agent",
        model=model,
        system="\n".join([PROMPT, *advice, "About the tools:", *toolbox.instructions]),
        question=question(alert, now or datetime.now(UTC)),
        tools=toolbox.specs,
        call=toolbox.call,
        finish=submit_report(toolbox.evidence),
        budget=budget or Budget(),
        ledger=ledger,
        trace=trace,
    )
    return Result(report, ledger.usage, ledger.seconds, ledger.tool_calls, toolbox.evidence)
