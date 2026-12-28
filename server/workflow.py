"""The life of an incident: investigate, propose, wait for a person, open the pull request.

The graph is saved in Postgres after every step, so a restart continues where it stopped. The tables
hold the facts; the graph holds only the position.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import TypedDict

import openai
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from mcp import Client

from agent.reporting import Result
from agent.schema import Alert, Report
from mcp_servers import repo
from mcp_servers.repo import PublishError
from server.changes import CannotPropose, propose
from server.recorded import Recordings
from server.store import LimitReached, Store

log = logging.getLogger(__name__)

OnCall = Callable[[str, dict, bool], Awaitable[None]]
AT_ONCE = 3  # investigations; others wait
LONGEST_S = 300  # a hard stop, above the agent's own limit of 150
Investigate = Callable[[Alert, OnCall], Awaitable[tuple[Result, dict]]]


def explain(error: Exception, incident_id: str) -> str:
    """What people are told. Anything unexpected goes to the log only."""
    while isinstance(error, ExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]  # the tool connections wrap errors in groups
    if isinstance(error, PublishError | LimitReached):
        return str(error)
    if isinstance(error, TimeoutError):
        return "The investigation took too long and was stopped."
    log.error("incident %s stopped", incident_id, exc_info=error)
    if isinstance(error, openai.OpenAIError):
        if getattr(error, "code", None) in ("credit_balance_exhausted", "insufficient_quota"):
            return "The OpenAI account has no credit left. Add credit, then try again."
        if isinstance(error, openai.AuthenticationError):
            return "OpenAI did not accept the key. Check OPENAI_API_KEY."
        return "OpenAI did not answer as expected. Try again in a minute."
    return "Something went wrong. The server's log has the details."


class Position(TypedDict):
    incident_id: str


class Workflow:
    def __init__(
        self,
        store: Store,
        investigate: Investigate | None,
        shop: repo.LocalRepo | None,
        executor: repo.Executor,
        repository: str,
        recordings: Recordings | None = None,
    ):
        """investigate and shop are for the running shop; without them, recordings only."""
        self.store = store
        self.investigate = investigate
        self.shop = shop
        self.repository = repository
        self.recordings = recordings
        self.writer = repo.build_server(shop, executor=executor)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._tasks: set[asyncio.Task] = set()
        self._slots = asyncio.Semaphore(AT_ONCE)

        graph = StateGraph(Position)
        graph.add_node("investigate", self._investigate)
        graph.add_node("propose", self._propose)
        graph.add_node("approval", self._approval)
        graph.add_node("publish", self._publish)
        graph.add_edge(START, "investigate")
        graph.add_edge("investigate", "propose")
        graph.add_conditional_edges("propose", self._has_change, ["approval", END])
        graph.add_conditional_edges("approval", self._is_approved, ["publish", END])
        graph.add_edge("publish", END)
        self.saver = AsyncPostgresSaver(store.pool)
        self.graph = graph.compile(checkpointer=self.saver)

    async def start(self):
        """Continue what an earlier process left unfinished."""
        for incident_id in await self.store.unfinished():
            self.advance(incident_id)

    async def stop(self):
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def advance(self, incident_id: str):
        """Move an incident as far as it can go, in the background. Safe to repeat."""
        task = asyncio.create_task(self._advance(incident_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _advance(self, incident_id: str):
        config = {"configurable": {"thread_id": incident_id}, "run_name": "incident"}
        async with self._locks[incident_id]:
            try:
                state = await self.graph.aget_state(config)
                if not state.values:
                    await self.graph.ainvoke({"incident_id": incident_id}, config)
                elif state.interrupts:
                    if await self.store.decision(incident_id):
                        await self.graph.ainvoke(Command(resume=True), config)
                elif state.next:
                    await self.graph.ainvoke(None, config)
            except Exception as error:
                await self.store.set_status(incident_id, "failed", explain(error, incident_id))

    async def _investigate(self, state: Position):
        incident_id = state["incident_id"]
        incident = await self.store.incident(incident_id)

        async def on_call(tool: str, arguments: dict, failed: bool):
            shown = {k: str(v)[:200] for k, v in arguments.items()}
            data = {"tool": tool, "arguments": shown, "failed": failed}
            await self.store.log(incident_id, "tool", data)

        investigate = self.investigate
        if incident["recording"]:
            investigate = self.recordings.investigator(incident["recording"])
        async with self._slots:
            await self.store.count_attempt(incident_id)
            async with asyncio.timeout(LONGEST_S):
                result, usage = await investigate(Alert(**incident["alert"]), on_call)
        report = result.report.model_dump(mode="json")
        cited = {e.evidence_id for e in result.report.evidence}
        evidence = {i: text[:4000] for i, text in result.evidence.items() if i in cited}
        await self.store.save_report(incident_id, report, evidence, usage)
        return {}

    async def _propose(self, state: Position):
        incident_id = state["incident_id"]
        incident = await self.store.incident(incident_id)
        report = Report(**incident["report"])
        shop = self.shop
        if incident["recording"]:
            shop = self.recordings.shop(incident["recording"])
        try:
            change = await asyncio.to_thread(propose, report, shop, incident_id, self.repository)
        except CannotPropose as reason:
            await self.store.set_status(incident_id, "closed", str(reason))
        else:
            await self.store.set_status(incident_id, "awaiting_approval", change=change)
        return {}

    async def _has_change(self, state: Position) -> str:
        incident = await self.store.incident(state["incident_id"])
        return "approval" if incident["change"] else END

    async def _approval(self, state: Position):
        # The resume value is ignored on purpose: only the table says what was decided, and by whom.
        if not await self.store.decision(state["incident_id"]):
            interrupt("waiting for approval")
        return {}

    async def _is_approved(self, state: Position) -> str:
        decision = await self.store.decision(state["incident_id"])
        return "publish" if decision and decision["approved"] else END

    async def _publish(self, state: Position):
        decision = await self.store.decision(state["incident_id"])
        arguments = {"approval_id": str(decision["approval_id"])}
        async with Client(self.writer) as client:
            result = await client.call_tool("open_pull_request", arguments)
        if result.is_error:
            text = result.content[0].text
            raise PublishError(text.removeprefix("Error executing tool open_pull_request: "))
        await self.store.set_status(state["incident_id"], "opened")
        return {}
