"""Model settings and prices."""

import os
from dataclasses import dataclass

from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai import ChatOpenAI


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens, standard tier."""

    input: float
    cached: float
    cache_write: float
    output: float


# https://developers.openai.com/api/docs/pricing, read on 27 December 2026
PRICES = {
    "gpt-6.2-sol": Price(2.00, 0.10, 2.50, 10.00),
    "gpt-6.1-terra": Price(1.00, 0.05, 1.25, 5.00),
    "gpt-6-luna": Price(0.10, 0.01, 0.125, 0.50),
}


def model_name() -> str:
    name = os.environ.get("AGENT_MODEL", "gpt-6.2-sol")
    if name not in PRICES:
        raise SystemExit(f"Add the price of {name} to agent/llm.py; known: {', '.join(PRICES)}")
    return name


def create_model() -> ChatOpenAI:
    return ChatOpenAI(
        model=model_name(),
        reasoning={"effort": os.environ.get("AGENT_EFFORT", "low")},
        use_responses_api=True,
        output_version="responses/v1",
        # Keep nothing on OpenAI's side; reasoning travels back and forth encrypted instead.
        store=False,
        include=["reasoning.encrypted_content"],
        max_tokens=8000,
        timeout=60,
        max_retries=2,
    )


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def cost(self, model: str) -> float:
        price = PRICES[model]
        fresh = self.input_tokens - self.cached_tokens - self.cache_write_tokens
        return (
            fresh * price.input
            + self.cached_tokens * price.cached
            + self.cache_write_tokens * price.cache_write
            + self.output_tokens * price.output
        ) / 1_000_000


def usage_of(messages: list[BaseMessage]) -> Usage:
    total = Usage()
    for message in messages:
        if isinstance(message, AIMessage) and message.usage_metadata:
            used = message.usage_metadata
            details = used.get("input_token_details") or {}
            total.calls += 1
            total.input_tokens += used["input_tokens"]
            total.cached_tokens += details.get("cache_read") or 0
            total.cache_write_tokens += details.get("cache_creation") or 0
            total.output_tokens += used["output_tokens"]
    return total
