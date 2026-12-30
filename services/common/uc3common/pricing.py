"""Model and Document Intelligence prices, and the cost of one call in rupees.

One model since 20 Dec 2026 (gpt-5-mini). Prices are list prices in USD; check them in the Azure
portal before the evaluation report and update them here.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

USD_TO_INR = Decimal("95")

PRICES = {
    # deployment: (input, cached input, output) in USD per 1M tokens
    "gpt-5-mini": (Decimal("0.25"), Decimal("0.025"), Decimal("2.00")),
}

# Document Intelligence, USD per 1,000 pages
DI_PRICES = {
    "prebuilt-read": Decimal("1.50"),
    "prebuilt-layout": Decimal("10.00"),
    "prebuilt-invoice": Decimal("10.00"),
    "prebuilt-receipt": Decimal("10.00"),
}


def _inr(usd: Decimal) -> Decimal:
    return (usd * USD_TO_INR).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def call_cost_inr(deployment: str, tokens_in: int, tokens_cached: int, tokens_out: int) -> Decimal:
    if deployment not in PRICES:
        raise KeyError(f"no price for deployment {deployment!r}")
    p_in, p_cached, p_out = PRICES[deployment]
    fresh = max(tokens_in - tokens_cached, 0)
    return _inr((fresh * p_in + tokens_cached * p_cached + tokens_out * p_out) / Decimal(1_000_000))


def di_cost_inr(model_id: str, pages: int) -> Decimal:
    price = DI_PRICES.get(model_id, Decimal("10.00"))
    return _inr(price * Decimal(pages) / Decimal(1000))
