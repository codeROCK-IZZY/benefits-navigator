"""Medicaid and CHIP, person by person, using each state's income limits for its coverage groups.

Income is MAGI (modified adjusted gross income): earnings, Social Security and other taxable income, but not child
support. A pregnant woman counts her expected baby in her household size. The state limits already include the
5-percentage-point disregard (42 CFR 435.603(d)(4)). A person qualifies if income is under the limit of any group they
belong to. People aged 65+ and people with disabilities can also qualify under separate, asset-tested rules that vary
widely; Claimable doesn't model those and says so.
"""

from __future__ import annotations

import math

from claimable.household import Household, Person
from claimable.results import ProgramResult, Step
from claimable.rules import fpl_monthly, rules

APPLY = "https://www.healthcare.gov/medicaid-chip/getting-medicaid-chip/"
BRING = ["Proof of income (pay stubs)", "Social Security numbers for everyone applying", "Proof of where you live"]
LABEL = {
    "pregnant": "pregnant women",
    "infant": "babies under 1",
    "child_1_5": "children 1-5",
    "child_6_18": "children 6-18",
    "young_adult": "young adults 19-20",
    "parent": "parents",
    "adult": "adults 19-64",
}


def magi_monthly(h: Household) -> float:
    return sum(p.earned_monthly + p.social_security_monthly + p.other_income_monthly for p in h.people)


def groups(p: Person, h: Household) -> list[str]:
    out = []
    if p.pregnant:
        out.append("pregnant")
    if p.age < 1:
        out.append("infant")
    elif p.age <= 5:
        out.append("child_1_5")
    elif p.age <= 18:
        out.append("child_6_18")
    elif p.age <= 20:
        out.append("young_adult")
    if p.relationship in ("head", "spouse") and any(c.age < 18 for c in h.children):
        out.append("parent")
    if 19 <= p.age < 65:
        out.append("adult")
    return out


def _who(p: Person) -> str:
    return "you" if p.relationship == "head" else "your spouse" if p.relationship == "spouse" else f"the child aged {p.age}"


def coverage(h: Household) -> tuple[ProgramResult, ProgramResult]:
    st = rules()["medicaid"]["states"][h.state]
    income = magi_monthly(h)
    med_who: list[int] = []
    chip_who: list[int] = []
    med_steps = [
        Step(text=f"Household income for health coverage: ${income:,.0f} a month (child support isn't counted).", source="medicaid_magi")
    ]
    chip_steps: list[Step] = []
    for i, p in enumerate(h.people):
        size = h.size + (1 if p.pregnant else 0)
        fpl = fpl_monthly(h.state, size)
        options = [(g, st[g]) for g in groups(p, h) if st.get(g)]
        if p.age >= 65 or p.disabled:
            med_steps.append(
                Step(
                    text=f"Because {_who(p)} {'is 65 or older' if p.age >= 65 else 'has a disability'}, the state may "
                    "also cover them under separate rules with an asset test. Ask the state Medicaid office.",
                    source="medicaid_aged",
                )
            )
        if options:
            g, lim = max(options, key=lambda x: x[1])
            cutoff = math.ceil(lim * fpl)
            ok = income <= cutoff
            med_steps.append(
                Step(
                    text=f"Medicaid for {_who(p)}: {h.state} covers {LABEL[g]} up to {lim:.0%} of the poverty line "
                    f"(${cutoff:,.0f} a month for a household of {size}).",
                    source="medicaid_limits",
                    passed=ok,
                )
            )
            if ok:
                med_who.append(i)
                continue
        elif p.age < 65:
            med_steps.append(
                Step(
                    text=f"{h.state} has no Medicaid group that {_who(p)} fits on income alone (it hasn't expanded "
                    "Medicaid to adults without children).",
                    source="medicaid_limits",
                    passed=False,
                )
            )
        chip_key = "chip_pregnant" if p.pregnant else "chip_child" if p.age <= 18 and p.relationship == "child" else None
        chip_lim = st.get(chip_key) if chip_key else None
        if chip_lim:
            cutoff = math.ceil(chip_lim * fpl)
            ok = income <= cutoff
            chip_steps.append(
                Step(
                    text=f"CHIP for {_who(p)}: {h.state} covers up to {chip_lim:.0%} of the poverty line (${cutoff:,.0f} a month).",
                    source="chip_limits",
                    passed=ok,
                )
            )
            if ok:
                chip_who.append(i)
    medicaid = ProgramResult(
        program="medicaid",
        name="Medicaid",
        status="likely" if med_who else "unlikely",
        who=med_who,
        steps=med_steps,
        apply=APPLY,
        bring=BRING,
    )
    chip = ProgramResult(
        program="chip",
        name="CHIP (children's health insurance)",
        status="likely" if chip_who else "unlikely",
        who=chip_who,
        steps=chip_steps or [Step(text="No one here is in a CHIP group above the Medicaid limit.", source="chip_limits")],
        apply=APPLY,
        bring=BRING,
    )
    return medicaid, chip
