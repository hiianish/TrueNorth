"""Model list prices used for cost-per-request / cost-per-million reporting.

Free-tier actual spend is $0. List prices are used only to make costs comparable
to a paid production deployment. Source: https://ai.google.dev/gemini-api/docs/pricing
(retrieved 2026-12-28). Update this table if pricing changes.
"""

from __future__ import annotations

from typing import Any

PRICING_VERSION = "pricing-2026-12-28"

MODEL_PRICING: dict[str, dict[str, Any]] = {
    "gemini-3.5-flash-lite": {
        "provider": "gemini",
        "input_usd_per_million": 0.30,
        "output_usd_per_million": 2.50,
        "free_tier": True,
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
    },
    "gemini-3.1-flash-lite": {
        "provider": "gemini",
        "input_usd_per_million": 0.25,
        "output_usd_per_million": 1.50,
        "free_tier": True,
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
        "note": "Verified on official pricing page 2026-12-28; used as free-tier fallback for the determinism phase.",
    },
    "gemini-3.5-flash": {
        "provider": "gemini",
        "input_usd_per_million": 1.50,
        "output_usd_per_million": 7.50,
        "free_tier": True,
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
        "note": "Placeholder list price; confirm before using as primary model.",
    },
    # OpenAI paid fallback (only when Gemini free-tier quota blocks a measurement; never silently mixed).
    "gpt-4o-mini": {
        "provider": "openai",
        "input_usd_per_million": 0.15,
        "output_usd_per_million": 0.60,
        "free_tier": False,
        "source": "https://platform.openai.com/docs/pricing",
        "retrieved": "2026-12-28",
        "note": "Fallback model; listed as deprecated with retirement 2027-01-14 but available on the account (verified 2026-12-28).",
    },
    "gpt-4.1-mini": {
        "provider": "openai",
        "input_usd_per_million": 0.40,
        "output_usd_per_million": 1.60,
        "free_tier": False,
        "source": "https://platform.openai.com/docs/pricing",
        "retrieved": "2026-12-28",
        "note": "Alternative OpenAI fallback model.",
    },
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    price = MODEL_PRICING.get(model)
    if price is None:
        return 0.0
    return (
        prompt_tokens * price["input_usd_per_million"]
        + completion_tokens * price["output_usd_per_million"]
    ) / 1_000_000.0


def cost_per_1000_requests(model: str, prompt_tokens_per_request: float, completion_tokens_per_request: float) -> float:
    return 1000.0 * estimate_cost_usd(model, int(round(prompt_tokens_per_request)), int(round(completion_tokens_per_request)))
