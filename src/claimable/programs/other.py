"""WIC, free and reduced-price school meals, and Lifeline phone or internet discounts.

All three let a family in automatically when it gets certain other benefits ("adjunctive" or "categorical" eligibility),
and otherwise test income against a share of the poverty line.
"""

from __future__ import annotations

from typing import Literal

from claimable.household import Household
from claimable.results import ProgramResult, Step
from claimable.rules import fpl_monthly, rules

WIC_APPLY = "https://www.fns.usda.gov/wic/wic-how-apply"
MEALS_APPLY = "https://www.fns.usda.gov/school-meals/applying-free-reduced-price-school-meals"
LIFELINE_APPLY = "https://www.lifelinesupport.org/"


def wic(h: Household, on_snap: bool, medicaid_who: list[int]) -> ProgramResult:
    W = rules()["wic"]
    who = [i for i, p in enumerate(h.people) if p.pregnant or (p.relationship == "child" and p.age < W["child_age_limit"])]
    steps: list[Step] = []
    if not who:
        steps.append(
            Step(
                text="WIC is for pregnant women, new mothers, babies, and children under 5. Nobody here is in those groups.",
                source="wic",
                passed=False,
            )
        )
        return _wic(h, "unlikely", [], steps)
    size = h.size + h.pregnancies
    limit = W["income_limit"] * fpl_monthly(h.state, size)
    if on_snap or medicaid_who:
        why = "SNAP" if on_snap else "Medicaid"
        steps.append(Step(text=f"Families who get {why} meet WIC's income rule automatically.", source="wic_adjunctive", passed=True))
    else:
        ok = h.gross <= limit
        steps.append(
            Step(
                text=f"Income ${h.gross:,.0f} a month against WIC's limit of ${limit:,.0f} "
                f"({W['income_limit']:.0%} of the poverty line for {size}, counting an expected baby).",
                source="wic",
                passed=ok,
            )
        )
        if not ok:
            return _wic(h, "unlikely", [], steps)
    steps.append(Step(text="A WIC clinic also checks a health or nutrition need, which almost every applicant meets."))
    return _wic(h, "likely", who, steps)


def _wic(h: Household, status: str, who: list[int], steps: list[Step]) -> ProgramResult:
    if any(p.relationship == "child" and p.age == 0 for p in h.people):
        steps.append(
            Step(
                text="A mother of a baby under 1 can also get WIC for herself (6 months after birth, or 12 if breastfeeding).", source="wic"
            )
        )
    return ProgramResult(
        program="wic",
        name="WIC (food for mothers, babies, and young children)",
        status=status,  # type: ignore[arg-type]
        who=who,
        steps=steps,
        apply=WIC_APPLY,
        bring=["Proof of income", "Proof of address", "ID for each person applying", "Immunization records"],
    )


def school_meals(h: Household, on_snap: bool) -> ProgramResult:
    M = rules()["school_meals"]
    kids = [i for i, p in enumerate(h.people) if p.relationship == "child" and M["min_age"] <= p.age <= M["max_age"]]
    steps: list[Step] = []
    if not kids:
        steps.append(Step(text="No school-age children.", source="meals", passed=False))
        return _meals("unlikely", [], steps, None)
    fpl = fpl_monthly(h.state, h.size)
    if h.state in M["universal_states"]:
        steps.append(
            Step(text=f"{h.state} serves free breakfast and lunch to every public school student.", source="meals_universal", passed=True)
        )
        return _meals("likely", kids, steps, "free")
    if on_snap:
        steps.append(Step(text="Children in SNAP households get free school meals automatically.", source="meals_categorical", passed=True))
        return _meals("likely", kids, steps, "free")
    free, reduced = M["free_limit"] * fpl, M["reduced_limit"] * fpl
    if h.gross <= free:
        steps.append(
            Step(
                text=f"Income ${h.gross:,.0f} a month is under the free-meal limit of ${free:,.0f} "
                f"({M['free_limit']:.0%} of the poverty line).",
                source="meals",
                passed=True,
            )
        )
        return _meals("likely", kids, steps, "free")
    if h.gross <= reduced:
        steps.append(
            Step(
                text=f"Income ${h.gross:,.0f} a month is under the reduced-price limit of ${reduced:,.0f} "
                f"({M['reduced_limit']:.0%} of the poverty line).",
                source="meals",
                passed=True,
            )
        )
        return _meals("likely", kids, steps, "reduced")
    steps.append(
        Step(text=f"Income ${h.gross:,.0f} a month is over the reduced-price limit of ${reduced:,.0f}.", source="meals", passed=False)
    )
    return _meals("unlikely", [], steps, None)


def _meals(status: Literal["likely", "unlikely"], who: list[int], steps: list[Step], level: str | None) -> ProgramResult:
    name = (
        "Free school meals"
        if level == "free"
        else "Reduced-price school meals"
        if level == "reduced"
        else "Free or reduced-price school meals"
    )
    if level:
        steps.append(Step(text="Many schools serve free meals to every student already; ask the school office."))
    return ProgramResult(
        program="school_meals",
        name=name,
        status=status,
        who=who,
        steps=steps,
        apply=MEALS_APPLY,
        bring=["Your SNAP case number, or this month's income for everyone in the home"],
    )


def lifeline(h: Household, on_snap: bool, on_medicaid: bool) -> ProgramResult:
    L = rules()["lifeline"]
    steps: list[Step] = []
    if on_snap or on_medicaid:
        steps.append(
            Step(text=f"Households that get {'SNAP' if on_snap else 'Medicaid'} qualify for Lifeline.", source="lifeline", passed=True)
        )
        ok = True
    else:
        limit = L["income_limit"] * fpl_monthly(h.state, h.size)
        ok = h.gross <= limit
        steps.append(
            Step(
                text=f"Income ${h.gross:,.0f} a month against Lifeline's limit of ${limit:,.0f} "
                f"({L['income_limit']:.0%} of the poverty line).",
                source="lifeline",
                passed=ok,
            )
        )
    return ProgramResult(
        program="lifeline",
        name="Lifeline phone or internet discount",
        status="likely" if ok else "unlikely",
        monthly=float(L["monthly_discount"]) if ok else None,
        steps=steps,
        apply=LIFELINE_APPLY,
        bring=["Proof of SNAP or Medicaid, or of income"],
    )
