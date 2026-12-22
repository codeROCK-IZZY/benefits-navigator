"""SNAP (food stamps): the federal rules in 7 CFR 273.9 and 273.10, with each state's own choices.

A household qualifies one of two ways:
- the regular tests: gross income under 130% of the poverty line (households with someone 60+ or disabled skip this),
  net income under 100%, and savings under $3,000 ($4,750 with someone 60+ or disabled); or
- the state's "broad-based categorical eligibility" (BBCE): most states raise the gross limit (to 165% or 200%), drop
  the asset test, and skip the net test.
Either way, the benefit is the maximum for the household size minus 30% of net income.
"""

from __future__ import annotations

from typing import Any

from claimable.household import Household, Person
from claimable.results import ProgramResult, Step
from claimable.rules import by_size, ceil_dollar, fpl_monthly, region, rules

APPLY = "https://www.fns.usda.gov/snap/state-directory"
BRING = [
    "Photo ID",
    "Pay stubs for the last 30 days",
    "Lease or mortgage statement",
    "A recent utility bill",
    "Child care receipts, if you pay for care",
]
NAME = "SNAP food benefits"


def money(x: float) -> str:
    return f"${x:,.0f}"


def _elderly_or_disabled(p: Person) -> bool:
    """7 CFR 271.2: 60 or older, or receiving disability benefits (SSDI, SSI and the like); a disability alone isn't enough."""
    return p.age >= 60 or (p.disabled and p.social_security_monthly > 0)


def _elderly_disabled_for_bbce(h: Household, st: dict[str, Any]) -> bool:
    if not any(_elderly_or_disabled(p) for p in h.people):
        return False
    if st.get("bbce_elderly_disabled_needs_all"):  # a few states: every adult must be 60+ or disabled
        return all(_elderly_or_disabled(p) for p in h.adults)
    return True


def _bbce_gross_limit(h: Household, st: dict[str, Any], ed: bool) -> float | None:
    pct = st.get("bbce_gross_elderly_disabled") if ed else st.get("bbce_gross")
    if h.state == "NY" and st.get("ny_gross"):
        if ed or h.childcare_monthly > 0:
            pct = st["ny_gross"]["dependent_care"]
        elif h.earned > 0:
            pct = st["ny_gross"]["earned_income"]
    return pct


def snap(h: Household) -> ProgramResult:
    R = rules()["snap"]
    st = R["states"][h.state]
    size, steps = h.size, []
    ed = any(_elderly_or_disabled(p) for p in h.people)
    fpl = fpl_monthly(h.state, size)
    gross = h.gross
    steps.append(Step(text=f"Household of {size}; income before tax {money(gross)} a month.", source="snap_income"))
    if any(p.disabled and not _elderly_or_disabled(p) for p in h.people):
        steps.append(
            Step(
                text="A disability brings SNAP's special rules (no shelter cap, medical costs) once the person receives "
                "disability benefits such as SSDI or SSI. We haven't applied them because no benefit was mentioned.",
                source="snap_disabled",
            )
        )

    # Deductions, in the order the regulation lists them.
    earned_ded = R["earned_income_deduction"] * h.earned
    std = by_size(R["standard_deduction"], h.state, size)
    care = h.childcare_monthly
    medical = 0.0
    if ed and h.medical_monthly > R["medical_threshold"]:
        medical = h.medical_monthly - R["medical_threshold"]
        smd = st.get("standard_medical")
        if smd and h.medical_monthly <= smd + R["medical_threshold"]:
            medical = float(smd)  # the state's set medical deduction for modest costs
    adjusted = max(0.0, gross - earned_ded - std - care - medical)
    parts = [
        f"20% of earnings ({money(earned_ded)})" if earned_ded else "",
        f"the standard deduction ({money(std)})",
        f"child care ({money(care)})" if care else "",
        f"medical costs over $35 ({money(medical)})" if medical else "",
    ]
    steps.append(Step(text="Subtract " + ", ".join(p for p in parts if p) + f": {money(adjusted)} left.", source="snap_deductions"))
    if any(p.age >= 60 for p in h.people) and not h.medical_monthly:
        steps.append(
            Step(
                text="Medical costs of anyone 60 or older count, including the Medicare Part B premium taken out of "
                "Social Security. If you pay any, tell the SNAP office: your benefit may be higher.",
                source="snap_deductions",
            )
        )

    kind = h.utilities
    if kind != "heating_cooling" and ed and st.get("sua_without_bills_if_elderly_disabled"):
        kind = "heating_cooling"  # "heat and eat": the state gives the full allowance to these households
    sua = st["sua"].get(kind, 0) if kind != "none" else 0
    if isinstance(sua, list):  # a few states set the allowance by household size
        sua = sua[min(size, len(sua)) - 1]
    shelter = h.rent_monthly + sua
    excess = max(0.0, shelter - adjusted / 2)
    cap = float(R["shelter_cap"].get(region(h.state), R["shelter_cap"]["contiguous"]))
    capped = excess if ed else min(excess, cap)
    if shelter:
        util = f" plus the {h.state} utility allowance of {money(sua)}" if sua else ""
        note = "" if ed or excess <= cap else f", capped at {money(cap)}"
        steps.append(
            Step(
                text=f"Housing: {money(h.rent_monthly)} rent{util}. The part above half your remaining income counts: "
                f"{money(capped)}{note}.",
                source="snap_shelter",
            )
        )
    net = max(0.0, adjusted - capped)
    net_limit = R["net_limit"] * fpl

    # Route 1: the state's broad-based categorical eligibility.
    bbce_ed = _elderly_disabled_for_bbce(h, st)
    pct = _bbce_gross_limit(h, st, bbce_ed) if st.get("bbce_gross") else None
    cat = False
    if pct:
        limit = pct * fpl
        asset_ok = st.get("bbce_asset") is None or h.assets <= st["bbce_asset"]
        net_test = st.get("bbce_net_test_elderly_disabled") if bbce_ed else st.get("bbce_net_test")
        if net_test and st.get("bbce_small_household_net_exempt") and size <= 2:
            net_test = False
        net_ok = not net_test or round(net) <= net_limit
        cat = gross <= limit and asset_ok and net_ok
        why = (
            ""
            if cat
            else (
                " Income is over that."
                if gross > limit
                else " Savings are over the state's limit."
                if not asset_ok
                else " Net income is over the poverty line, which this state also checks."
            )
        )
        steps.append(
            Step(
                text=f"{h.state} lets households with gross income up to {pct:.0%} of the poverty line ({money(limit)} a month) "
                f"qualify without the usual tests.{' You do.' if cat else why}",
                source="snap_bbce",
                passed=cat,
            )
        )

    # Route 2: the regular federal tests.
    if not cat:
        ok = True
        if not ed:
            limit = R["gross_limit"] * fpl
            ok = gross <= limit
            steps.append(
                Step(
                    text=f"Gross income test: {money(gross)} against {money(limit)} (130% of the poverty line).",
                    source="snap_gross",
                    passed=ok,
                )
            )
        asset_limit = R["asset_limit_elderly_disabled"] if ed else R["asset_limit"]
        if ok:
            ok = h.assets <= asset_limit
            steps.append(
                Step(text=f"Savings of {money(h.assets)} against a limit of {money(asset_limit)}.", source="snap_assets", passed=ok)
            )
        if ok:
            ok = round(net) <= net_limit
            steps.append(
                Step(text=f"Net income test: {money(net)} against {money(net_limit)} (the poverty line).", source="snap_net", passed=ok)
            )
        if not ok:
            return ProgramResult(program="snap", name=NAME, status="unlikely", steps=steps, apply=APPLY, bring=BRING)

    top = by_size(R["max_allotment"], h.state, size)
    benefit = top - ceil_dollar(R["benefit_reduction"] * net)
    if size <= 2:
        benefit = max(benefit, float(R["min_benefit"].get(region(h.state), R["min_benefit"]["contiguous"])))
    if benefit <= 0:
        steps.append(
            Step(
                text=f"30% of net income is more than the {money(top)} maximum, so the benefit works out to $0.",
                source="snap_benefit",
                passed=False,
            )
        )
        return ProgramResult(program="snap", name=NAME, status="unlikely", steps=steps, apply=APPLY, bring=BRING)
    approx = " (approximate: USDA's Alaska and Hawaii tables vary by area)" if h.state in ("AK", "HI") else ""
    steps.append(
        Step(
            text=f"Benefit: the {money(top)} maximum for {size} {'person' if size == 1 else 'people'}, less 30% of net "
            f"income = {money(benefit)} a month{approx}.",
            source="snap_benefit",
            passed=True,
        )
    )
    if not any(p.age < 14 for p in h.people) and any(18 <= p.age <= 64 and not p.disabled and not p.pregnant for p in h.people):
        steps.append(
            Step(
                text="Adults 18 to 64 who don't live with a child under 14 can usually get SNAP for only 3 months in 3 years "
                "unless they work, volunteer or train 20 hours a week. Disability and some other reasons are exceptions.",
                source="snap_work",
            )
        )
    return ProgramResult(program="snap", name=NAME, status="likely", monthly=float(benefit), steps=steps, apply=APPLY, bring=BRING)
