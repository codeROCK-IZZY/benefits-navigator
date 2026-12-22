"""Runs every program for a household, in the order their rules depend on each other."""

from __future__ import annotations

from claimable.household import Household
from claimable.programs.health import coverage
from claimable.programs.other import lifeline, school_meals, wic
from claimable.programs.snap import snap
from claimable.programs.tax import ctc, eitc
from claimable.results import ProgramResult

PROGRAMS = ("snap", "medicaid", "chip", "wic", "school_meals", "lifeline", "eitc", "ctc")


def evaluate(h: Household) -> list[ProgramResult]:
    food = snap(h)
    medicaid, chip = coverage(h)
    on_snap = food.status == "likely"
    out = [
        food,
        medicaid,
        chip,
        wic(h, on_snap, medicaid.who),
        school_meals(h, on_snap),
        lifeline(h, on_snap, bool(medicaid.who)),
        eitc(h),
        ctc(h),
    ]
    return out


def total_per_year(results: list[ProgramResult]) -> float:
    """Cash and food value that has a set amount (SNAP, Lifeline, tax credits). Health coverage is not given a dollar value."""
    return round(sum(r.value_per_year for r in results if r.program in ("snap", "lifeline", "eitc", "ctc")), 2)
