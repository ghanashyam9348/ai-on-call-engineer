"""The loop every agent runs: think, act, repeat, then finish by calling one final tool."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel

from agent.llm import Usage, usage_of

log = logging.getLogger(__name__)


@dataclass
class Budget:
    steps: int = 12  # model calls by one agent, before it must finish
    tokens: int = 250_000  # shared by all agents of one investigation
    seconds: float = 150  # shared too


@dataclass
class Ledger:
    """What one investigation has spent, over all its agents."""

    started: float = field(default_factory=time.monotonic)
    replies: list[AnyMessage] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)

    @property
    def usage(self) -> Usage:
        return usage_of(self.replies)

    @property
    def seconds(self) -> float:
        return time.monotonic() - self.started


@dataclass
class Finish:
    """The tool that ends the loop."""

    name: str
    description: str
    schema: type[BaseModel]
    # (arguments, is this the last chance) -> the accepted result or None, and a reply
    check: Callable[[dict, bool], tuple[Any | None, str]]
    fallback: Callable[[], Any]  # used when no acceptable result was submitted in time


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    steps: int
    result: Any | None


def function_tool(name: str, description: str, parameters: dict) -> dict:
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": parameters},
    }


async def run_loop(
    *,
    name: str,
    model,
    system: str,
    question: str,
    tools: list[dict],
    call: Callable[[str, dict], Awaitable[tuple[str, bool]]],
    finish: Finish,
    budget: Budget,
    ledger: Ledger,
    trace: dict | None = None,
) -> Any:
    """call runs a tool and returns its text and whether it failed.

    trace: LangSmith metadata. It is not shown to the agent.
    """
    final_tool = function_tool(finish.name, finish.description, finish.schema.model_json_schema())
    bindable = [*tools, final_tool]

    def out_of_budget(state: State) -> bool:
        return (
            state["steps"] >= budget.steps - 1
            or ledger.usage.tokens >= budget.tokens
            or ledger.seconds >= budget.seconds
        )

    async def think(state: State):
        choice = finish.name if out_of_budget(state) else "any"
        reply = await model.bind_tools(bindable, tool_choice=choice).ainvoke(state["messages"])
        ledger.replies.append(reply)
        return {"messages": [reply], "steps": state["steps"] + 1}

    async def act(state: State):
        calls = state["messages"][-1].tool_calls
        last_chance = state["steps"] >= budget.steps + 1  # one try to correct a forced finish
        result = None

        async def run(tool_call) -> ToolMessage:
            nonlocal result
            ledger.tool_calls.append(tool_call["name"])
            if tool_call["name"] == finish.name:
                result, text = finish.check(tool_call["args"], last_chance)
                failed = result is None
            else:
                text, failed = await call(tool_call["name"], tool_call["args"])
            status = "error" if failed else "success"
            return ToolMessage(text, tool_call_id=tool_call["id"], status=status)

        messages = await asyncio.gather(*(run(c) for c in calls))
        if result is None and last_chance:
            result = finish.fallback()
        return {"messages": messages, "result": result}

    graph = StateGraph(State)
    graph.add_node("think", think)
    graph.add_node("act", act)
    graph.add_edge(START, "think")
    graph.add_edge("think", "act")
    graph.add_conditional_edges("act", lambda s: END if s["result"] else "think", ["think", END])
    state = await graph.compile(checkpointer=False).ainvoke(
        {
            "messages": [SystemMessage(system), HumanMessage(question)],
            "steps": 0,
            "result": None,
        },
        {
            "recursion_limit": 2 * budget.steps + 10,
            "run_name": name,
            "metadata": trace or {},
        },
    )
    return state["result"]


def problems_in(error) -> str:
    """A pydantic error in a form a model can act on."""
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
