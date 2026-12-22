"""Loads the rule values (data/rules.json) and the sources they come from.

Every number the engine uses lives in that one file, next to the official document it was taken from, so a reviewer can
check any figure without reading code, and a yearly update is a data change, not a code change.
"""

from __future__ import annotations

import json
import math
from functools import cache
from importlib import resources
from typing import Any


@cache
def rules() -> dict[str, Any]:
    return json.loads(resources.files("claimable").joinpath("data/rules.json").read_text(encoding="utf-8"))


def sources() -> dict[str, dict[str, str]]:
    return rules()["sources"]


def region(state: str) -> str:
    return state if state in ("AK", "HI") else "contiguous"


def fpl_annual(state: str, size: int) -> float:
    """HHS poverty guideline for a household of this size."""
    first, extra = rules()["fpl"]["amounts"][region(state)]
    return float(first + extra * (size - 1))


def fpl_monthly(state: str, size: int) -> float:
    return fpl_annual(state, size) / 12


def by_size(table: dict[str, Any], state: str, size: int) -> float:
    """Tables listed by household size 1..n with an amount for each extra person (SNAP allotments, deductions)."""
    t = table[region(state)] if region(state) in table else table["contiguous"]
    amounts, extra = t["sizes"], t.get("extra", 0)
    if size <= len(amounts):
        return float(amounts[size - 1])
    if "approximate_above" in t:  # only partly published: scale the 48-state amount by the largest published size
        n = len(amounts)
        return float(math.floor(by_size(table, "contiguous", size) * amounts[-1] / by_size(table, "contiguous", n)))
    return float(amounts[-1] + extra * (size - len(amounts)))


def ceil_dollar(x: float) -> float:
    return float(math.ceil(round(x, 6)))
