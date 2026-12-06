"""Models offered for writing, and what they cost (M2-08).

The prices are a versioned table, checked by hand on ``PRICES_CHECKED`` against the providers'
pages (``SOURCES``); they change, so the app shows the date with every estimate. Any other model
id can be used: it simply has no price, and the estimate shows tokens only. Local models (Ollama)
cost nothing.

Token counts before sending are estimated from the length of the text (``CHARS_PER_TOKEN``,
measured on Italian and English prose); the provider counts the real ones, which the reply
reports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

Provider = Literal["anthropic", "openai", "ollama", "export"]
PROVIDERS: tuple[Provider, ...] = ("anthropic", "openai", "ollama", "export")

PRICES_CHECKED = "2026-12-06"
SOURCES = {
    "anthropic": "https://platform.claude.com/docs/en/about-claude/pricing",
    "openai": "https://developers.openai.com/api/docs/pricing",
}
CHARS_PER_TOKEN = 3.5


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. Above ``long_from`` input tokens the ``long_`` prices
    apply to the whole request."""

    input: float
    output: float
    long_from: int | None = None
    long_input: float | None = None
    long_output: float | None = None


@dataclass(frozen=True)
class Model:
    id: str
    price: Price | None
    default: bool = False


MODELS: dict[Provider, tuple[Model, ...]] = {
    "anthropic": (
        Model("claude-opus-5-5", Price(4.00, 20.00), default=True),
        Model("claude-sonnet-5-5", Price(2.00, 10.00)),
        Model("claude-haiku-5-5", Price(0.10, 0.50, 100_000, 0.50, 2.50)),
    ),
    "openai": (
        Model("gpt-6.2-sol", Price(2.00, 10.00), default=True),
        Model("gpt-6.2-astra", Price(8.00, 40.00)),
        Model("gpt-6-luna", Price(0.10, 0.50)),
    ),
    "ollama": (),
    "export": (),
}
OLLAMA_URL = "http://localhost:11434"


def default_model(provider: Provider) -> str | None:
    return next((m.id for m in MODELS[provider] if m.default), None)


def price(provider: Provider, model: str) -> Price | None:
    """The price of a model; None when unknown. Local and exported prompts cost nothing."""
    if provider in ("ollama", "export"):
        return Price(0.0, 0.0)
    return next((m.price for m in MODELS[provider] if m.id == model), None)


def tokens(text: str) -> int:
    """Rough token count of ``text`` (see ``CHARS_PER_TOKEN``)."""
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def cost(p: Price, input_tokens: int, output_tokens: int) -> float:
    """US dollars for a request."""
    long = p.long_from is not None and input_tokens > p.long_from
    rate_in = p.long_input if long and p.long_input is not None else p.input
    rate_out = p.long_output if long and p.long_output is not None else p.output
    return (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000


@dataclass(frozen=True)
class Estimate:
    input_tokens: int
    output_tokens: int  # at most: the reply's token limit
    cost_usd: float | None  # at most; None when the model has no price
    prices_checked: str = PRICES_CHECKED


def estimate(provider: Provider, model: str, text: str, max_output: int) -> Estimate:
    """What sending ``text`` may cost, with a reply of at most ``max_output`` tokens."""
    n = tokens(text)
    p = price(provider, model)
    return Estimate(n, max_output, None if p is None else round(cost(p, n, max_output), 4))
