"""Model prices (USD per 1M tokens) and the cost of one call in rupees.

Phase 4 moves these numbers into settings.app_settings so a price change is a row update.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

USD_TO_INR = Decimal("95")

PRICES = {
    # deployment: (input, cached input, output)
    "gpt-5-mini": (Decimal("0.25"), Decimal("0.025"), Decimal("2.00")),
    "gpt-5.4-mini": (Decimal("0.75"), Decimal("0.075"), Decimal("4.50")),
}


def call_cost_inr(deployment: str, tokens_in: int, tokens_cached: int, tokens_out: int) -> Decimal:
    if deployment not in PRICES:
        raise KeyError(f"no price for deployment {deployment!r}")
    p_in, p_cached, p_out = PRICES[deployment]
    fresh = max(tokens_in - tokens_cached, 0)
    usd = (fresh * p_in + tokens_cached * p_cached + tokens_out * p_out) / Decimal(1_000_000)
    return (usd * USD_TO_INR).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
