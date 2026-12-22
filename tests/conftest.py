from __future__ import annotations

from typing import Any

import pytest

from claimable.household import Household


def make(state: str = "TX", rent: float = 0, utilities: str = "none", **kw: Any) -> Household:
    """Build a household from people given as (age, relationship, earned_monthly) tuples or dicts."""
    people = []
    for p in kw.pop("people", [(30, "head", 0)]):
        if isinstance(p, dict):
            people.append(p)
        else:
            age, rel, earned = p
            people.append({"age": age, "relationship": rel, "earned_monthly": earned})
    return Household(state=state, people=people, rent_monthly=rent, utilities=utilities, **kw)


@pytest.fixture
def household() -> Any:
    return make
