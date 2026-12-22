"""Federal Earned Income Tax Credit and Child Tax Credit for tax year 2026 (filed in early 2027).

Both are paid as part of a tax refund, so they need a tax return even when no tax is owed. The Child Tax Credit first
cancels income tax owed; only the refundable part (the "additional child tax credit") reaches families who owe none,
so the engine works out the income tax too. Assumes everyone has a Social Security number, there is no investment income,
and no one else can claim the household's children.
"""

from __future__ import annotations

from claimable.household import Household
from claimable.results import ProgramResult, Step
from claimable.rules import rules

APPLY_EITC = "https://www.irs.gov/credits-deductions/individuals/earned-income-tax-credit-eitc"
APPLY_CTC = "https://www.irs.gov/credits-deductions/individuals/child-tax-credit"
FREE_FILING = "Free tax filing: IRS Free File (irs.gov/freefile) or a VITA site (irs.gov/vita)."
BRING = ["W-2s or 1099s from every job", "Social Security cards for everyone on the return", "Last year's tax return, if you filed"]


def filing_status(h: Household) -> str:
    if h.married:
        return "joint"
    return "head" if any(qualifying_child(c) for c in h.children) else "single"


def qualifying_child(age_or_person: object) -> bool:
    p = age_or_person
    return bool(getattr(p, "age", 99) < 19 or getattr(p, "disabled", False))


def taxable_social_security(other_income: float, ss: float, status: str) -> float:
    """26 U.S.C. 86: up to 85% of benefits are taxable once 'provisional income' passes the base amounts."""
    T = rules()["tax"]["social_security"]
    base, adjusted = T["base"][status if status == "joint" else "single"], T["adjusted_base"][status if status == "joint" else "single"]
    provisional = other_income + ss / 2
    if provisional <= base:
        return 0.0
    first = min(ss / 2, (min(provisional, adjusted) - base) / 2)
    if provisional <= adjusted:
        return first
    return min(0.85 * ss, 0.85 * (provisional - adjusted) + min(first, (adjusted - base) / 2))


def agi(h: Household) -> float:
    status = filing_status(h)
    earned = 12 * sum(p.earned_monthly for p in h.adults)
    other = 12 * sum(p.other_income_monthly for p in h.adults)
    ss = 12 * sum(p.social_security_monthly for p in h.adults)
    return earned + other + taxable_social_security(earned + other, ss, status)


def income_tax(h: Household, gross: float) -> float:
    T = rules()["tax"]
    status = filing_status(h)
    seniors = sum(p.age >= 65 for p in h.adults)
    deduction = T["standard_deduction"][status] + seniors * T["additional_aged"][status]
    S = T["senior_deduction"]
    deduction += max(0.0, seniors * S["amount"] - S["phaseout_rate"] * max(0.0, gross - S["phaseout_start"][status]))
    taxable = max(0.0, gross - deduction)
    tax, lower = 0.0, 0.0
    for top, rate in T["brackets"][status]:
        if taxable <= lower:
            break
        tax += (min(taxable, top if top else taxable) - lower) * rate
        lower = top if top else taxable
    return tax


def eitc(h: Household) -> ProgramResult:
    E = rules()["eitc"]
    status = filing_status(h)
    kids = min(3, sum(qualifying_child(c) for c in h.children))
    earned = 12 * sum(p.earned_monthly for p in h.adults)
    income = agi(h)
    steps = [
        Step(
            text=f"Earnings for the year: ${earned:,.0f}; {kids if kids < 3 else '3 or more'} qualifying "
            f"{'child' if kids == 1 else 'children'}.",
            source="eitc",
        )
    ]
    if kids == 0 and not any(E["min_age"] <= p.age <= E["max_age"] for p in h.adults):
        steps.append(
            Step(text=f"Without a qualifying child, a filer must be {E['min_age']}-{E['max_age']} years old.", source="eitc", passed=False)
        )
        return _result("eitc", 0.0, steps)
    if earned <= 0:
        steps.append(Step(text="The credit needs income from work.", source="eitc", passed=False))
        return _result("eitc", 0.0, steps)
    credit = min(E["phase_in_rate"][kids] * earned, E["max"][kids])
    start = E["phaseout_start"]["joint" if status == "joint" else "single"][kids]
    reduction = E["phaseout_rate"][kids] * max(0.0, max(income, earned) - start)
    # 26 U.S.C. 32(a): the smaller of the phase-in amount and the maximum less the phase-out reduction
    value = max(0.0, min(credit, E["max"][kids] - reduction))
    steps.append(
        Step(
            text=f"Credit builds at {E['phase_in_rate'][kids]:.2%} of earnings up to ${E['max'][kids]:,.0f}, then "
            f"shrinks by {E['phaseout_rate'][kids]:.2%} of income above ${start:,.0f}: ${value:,.0f}.",
            source="eitc",
            passed=value > 0,
        )
    )
    return _result("eitc", round(value, 2), steps)


def ctc(h: Household) -> ProgramResult:
    """Child Tax Credit plus the $500 Credit for Other Dependents, both figured on Schedule 8812."""
    C = rules()["ctc"]
    status = filing_status(h)
    n = sum(c.age < C["age_limit"] for c in h.children)
    others = sum(c.age >= C["age_limit"] and qualifying_child(c) for c in h.children)
    steps = [
        Step(
            text=f"{n} {'child' if n == 1 else 'children'} under {C['age_limit']}"
            + (
                f", and {others} older {'dependent' if others == 1 else 'dependents'} for the "
                f"${C['other_dependent']:,.0f} credit for other dependents."
                if others
                else "."
            ),
            source="ctc",
        )
    ]
    if n + others == 0:
        steps[0].passed = False
        return _result("ctc", 0.0, steps)
    income = agi(h)
    gross_credit = n * C["amount"] + others * C["other_dependent"]
    full = max(0.0, gross_credit - C["phaseout_rate"] * _round_up(income - C["phaseout_start"][status]))
    tax = income_tax(h, income)
    used = min(full, tax)
    earned = 12 * sum(p.earned_monthly for p in h.adults)
    refundable = max(0.0, min(full - used, n * C["refundable_max"], C["refundable_rate"] * max(0.0, earned - C["refundable_threshold"])))
    value = used + refundable
    steps.append(
        Step(
            text=f"Credit before limits: ${full:,.0f}. It first cancels income tax owed (${tax:,.0f}); "
            f"up to ${C['refundable_max']:,.0f} per child under {C['age_limit']} of the rest is paid as a "
            f"refund, if earnings allow (15% of earnings above ${C['refundable_threshold']:,.0f}). "
            f"Total: ${value:,.0f}.",
            source="ctc",
            passed=value > 0,
        )
    )
    return _result("ctc", round(value, 2), steps)


def _round_up(x: float) -> float:
    """The phase-out runs per $1,000 or part of it over the threshold (26 U.S.C. 24(b)(1))."""
    return 0.0 if x <= 0 else float(-(-x // 1000) * 1000)


def _result(program: str, value: float, steps: list[Step]) -> ProgramResult:
    name = {"eitc": "Earned Income Tax Credit", "ctc": "Child Tax Credit"}[program]
    apply = APPLY_EITC if program == "eitc" else APPLY_CTC
    steps.append(Step(text=FREE_FILING))
    return ProgramResult(
        program=program,
        name=name,
        status="likely" if value > 0 else "unlikely",
        annual=value or None,
        steps=steps,
        apply=apply,
        bring=BRING,
    )
