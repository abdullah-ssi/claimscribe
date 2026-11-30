"""Check that dollar amounts an agent writes in free text match figures computed by code."""

import re
from typing import Any

MONEY_PATTERN = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?")


def collect_numbers(value: Any) -> set[float]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, (int, float)):
        return {round(float(value), 2)}
    if isinstance(value, dict):
        return set().union(*map(collect_numbers, value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*map(collect_numbers, value)) if value else set()
    return set()


def unsupported_amounts(texts: list[str], verified: set[float]) -> list[str]:
    """Dollar amounts in the texts that do not match any verified figure."""
    unsupported = []
    for text in texts:
        for match in MONEY_PATTERN.finditer(text or ""):
            amount = round(float(match.group(1).replace(",", "") + (match.group(2) or "")), 2)
            if amount not in verified and match.group(0) not in unsupported:
                unsupported.append(match.group(0))
    return unsupported
