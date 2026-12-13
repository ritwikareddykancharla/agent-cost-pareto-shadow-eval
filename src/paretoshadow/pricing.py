"""Bedrock on-demand prices used to turn token counts into dollars.

Read on 2026-12-13 from the AWS Price List API (public, no credentials):
  offers/v1.0/aws/AmazonBedrockFoundationModels/current/us-west-2/index.json (Claude, published
  2026-12-12) and offers/v1.0/aws/AmazonBedrock/current/us-west-2/index.json (Qwen3, Nova Lite,
  published 2026-12-11). Claude rows are the "Standard" (regional, non-global) rows, which apply
  to the `us.` cross-region inference profiles; cache writes are the 5-minute TTL rows.
`bench/fetch_prices.py` re-reads these files and fails if a number below has changed.
All values are USD per million tokens.
"""

from __future__ import annotations

from dataclasses import dataclass

PRICES_READ_ON = "2026-12-13"
PRICE_SOURCE = "AWS Price List API, us-west-2 (AmazonBedrockFoundationModels, AmazonBedrock)"


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_write: float = 0.0
    cache_read: float = 0.0

    def cost(self, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
        """`input_tokens` excludes cached tokens; cache reads and writes are billed separately."""
        return (
            input_tokens * self.input
            + output_tokens * self.output
            + cache_read * self.cache_read
            + cache_write * self.cache_write
        ) / 1e6


PRICES: dict[str, Price] = {
    "us.anthropic.claude-haiku-5-5": Price(0.11, 0.55, 0.1375, 0.011),
    "us.anthropic.claude-sonnet-5-5": Price(2.20, 11.00, 2.75, 0.11),
    "qwen.qwen3-32b-v1:0": Price(0.15, 0.60),
    "qwen.qwen3-235b-a22b-2507-v1:0": Price(0.22, 0.88),
    "us.amazon.nova-lite-v1:0": Price(0.06, 0.24, 0.0, 0.015),
}


def price_for(model: str) -> Price:
    if model not in PRICES:
        raise KeyError(f"no price recorded for {model}")
    return PRICES[model]


def price_table() -> dict[str, dict[str, float]]:
    return {
        m: {"input": p.input, "output": p.output, "cache_write": p.cache_write, "cache_read": p.cache_read}
        for m, p in PRICES.items()
    }
