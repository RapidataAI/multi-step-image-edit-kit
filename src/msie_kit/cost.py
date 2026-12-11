"""What a vote run costs: the platform bills every response, quality-check answers included."""

from __future__ import annotations

# Rapidata's standard rate, used until your organization has a run of its own to read its rate from.
STANDARD_RATE = 0.0065
# Billed responses per requested one, and a fixed part per run, as measured on runs of 100 to 21,675.
OVERHEAD = 1.17
PER_RUN = 100


def billed_responses(responses: int) -> int:
    return round(responses * OVERHEAD + PER_RUN)


def describe(responses: int, rate: float, from_account: bool) -> str:
    billed = billed_responses(responses)
    source = "your organization's rate" if from_account else "Rapidata's standard rate; yours shows after your first run"
    return (
        f"{responses:,} responses: about ${billed * rate:,.2f} "
        f"(about {billed:,} billed responses with quality checks, at ${rate:g} each, {source})"
    )
