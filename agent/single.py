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
- Compare the time before the problem with the time after it. Find when errors began.
- Follow errors to the service where they start. The service that alerts is often not the cause.
- Run independent checks in the same turn.
- Many incidents are not caused by a deploy. Blame one only if its diff explains the errors you saw.
- Test your best explanation against at least one other before you submit.
- Most incidents are caused by too many requests. Always submit traffic_overload in orders.
- Once you have a likely cause, search the knowledge base with the symptoms, before you submit. Use
  the runbook to test your explanation and to choose the action, and cite it if you followed it.
  A past incident shows what was true then; only logs, metrics and diffs show what is true now.
- If data you need is missing or the evidence fits several causes, submit "unknown" and say what is
  missing. A wrong cause is worse than "unknown". If everything is healthy, submit "no_fault".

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
