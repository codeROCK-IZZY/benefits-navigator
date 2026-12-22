"""Engine cases worked by hand from the published formulas. Each comment shows the arithmetic."""

from __future__ import annotations

from typing import Any

from claimable.engine import evaluate, total_per_year
from claimable.programs import health, other, snap, tax
from claimable.rules import sources


def by(results: list[Any]) -> dict[str, Any]:
    return {r.program: r for r in results}


# SNAP (FY2027) ------------------------------------------------------------------------------------


def test_snap_no_income_gets_the_maximum(household: Any) -> None:
    assert snap.snap(household()).monthly == 306
    assert snap.snap(household(people=[(30, "head", 0), (5, "child", 0)])).monthly == 562


def test_snap_worked_example(household: Any) -> None:
    # gross 1000 - 20% earned (200) - standard (217) = 583
    # shelter: 700 rent - half of 583 = 408.50, under the 769 cap -> net 174.50
    # 562 - ceil(0.3 x 174.50 = 52.35) = 509
    h = household(rent=700, people=[(30, "head", 1000), (5, "child", 0)])
    assert snap.snap(h).monthly == 509


def test_snap_utility_allowance_lifts_shelter_to_the_cap(household: Any) -> None:
    # TX heating/cooling SUA 445: 700 + 445 - 291.50 = 853.50 -> capped at 769 -> net 0 -> maximum
    h = household(rent=700, utilities="heating_cooling", people=[(30, "head", 1000), (5, "child", 0)])
    assert snap.snap(h).monthly == 562


def test_snap_minimum_benefit_for_small_households(household: Any) -> None:
    # net 1600 - 320 - 217 = 1063 is under the 1330 net limit, but 30% of it exceeds 306 -> $25 minimum
    assert snap.snap(household(people=[(30, "head", 1600)])).monthly == 25


def test_snap_over_the_gross_limit(household: Any) -> None:
    r = snap.snap(household(people=[(30, "head", 4000)]))
    assert r.status == "unlikely" and r.monthly is None
    assert any(s.passed is False for s in r.steps)


def test_snap_elderly_shelter_is_uncapped_and_medical_counts(household: Any) -> None:
    capped = household(rent=1500, people=[{"age": 50, "relationship": "head", "other_income_monthly": 1200}])
    elderly = household(rent=1500, medical_monthly=200, people=[{"age": 70, "relationship": "head", "social_security_monthly": 1200}])
    assert snap.snap(elderly).monthly > snap.snap(capped).monthly


def test_every_test_step_cites_a_known_source(household: Any) -> None:
    for h in (household(rent=900, people=[(30, "head", 1500), (4, "child", 0)]), household(people=[(70, "head", 0)])):
        for r in evaluate(h):
            assert r.steps, r.program
            for s in r.steps:
                assert s.source is None or s.source in sources(), (r.program, s.source)
                if s.passed is not None:  # a step that decides something must say where the rule comes from
                    assert s.source, (r.program, s.text)


# Tax credits (tax year 2026) ----------------------------------------------------------------------


def test_eitc_phase_in(household: Any) -> None:
    # one child: 34% of $12,000 = 4,080 (below the 4,427 maximum)
    assert tax.eitc(household(people=[(30, "head", 1000), (5, "child", 0)])).annual == 4080
    # no children, age 30: 7.65% of $8,000 = 612
    assert tax.eitc(household(people=[(30, "head", 8000 / 12)])).annual == 612


def test_eitc_phase_out_joint(household: Any) -> None:
    # two children, joint: 7,316 - 21.06% x (60,000 - 31,160) = 1,242.30
    h = household(people=[(35, "head", 5000), (35, "spouse", 0), (4, "child", 0), (8, "child", 0)])
    assert abs(tax.eitc(h).annual - 1242.30) < 0.01
    # the same family at $70,000 is past the end of the phase-out
    h = household(people=[(35, "head", 70000 / 12), (35, "spouse", 0), (4, "child", 0), (8, "child", 0)])
    assert tax.eitc(h).status == "unlikely"


def test_eitc_childless_age_window(household: Any) -> None:
    assert tax.eitc(household(people=[(23, "head", 700)])).status == "unlikely"
    assert tax.eitc(household(people=[(25, "head", 700)])).status == "likely"


def test_ctc_refundable_part_and_full_credit(household: Any) -> None:
    # $12,000 earned, no tax owed: refundable = 15% x (12,000 - 2,500) = 1,425
    assert tax.ctc(household(people=[(30, "head", 1000), (5, "child", 0)])).annual == 1425
    # married, $60,000: tax covers the full 2 x 2,200
    h = household(people=[(35, "head", 5000), (35, "spouse", 0), (4, "child", 0), (8, "child", 0)])
    assert tax.ctc(h).annual == 4400


def test_ctc_age_limit(household: Any) -> None:
    # a 17-year-old gets the $500 credit for other dependents, not the $2,200 child credit
    assert tax.ctc(household(people=[(40, "head", 3000), (17, "child", 0)])).annual == 500


def test_filing_status(household: Any) -> None:
    assert tax.filing_status(household(people=[(30, "head", 0)])) == "single"
    assert tax.filing_status(household(people=[(30, "head", 0), (3, "child", 0)])) == "head"
    assert tax.filing_status(household(people=[(30, "head", 0), (31, "spouse", 0)])) == "joint"


def test_social_security_is_untaxed_below_the_base() -> None:
    assert tax.taxable_social_security(0, 18000, "single") == 0
    # 26 USC 86: provisional income 20,000 + half of 12,000 = 26,000; half of the 1,000 over the 25,000 base
    assert tax.taxable_social_security(20000, 12000, "single") == 500


# Health coverage, WIC, school meals, Lifeline -----------------------------------------------------


def test_pregnancy_counts_the_unborn_child(household: Any) -> None:
    p = {"age": 26, "relationship": "head", "pregnant": True, "earned_monthly": 1800}
    h = household(state="TX", people=[p])
    medicaid, chip = health.coverage(h)
    assert 0 in medicaid.who + chip.who


def test_children_covered_at_moderate_income(household: Any) -> None:
    h = household(state="OH", people=[(35, "head", 5000), (35, "spouse", 0), (4, "child", 0), (8, "child", 0)])
    medicaid, _ = health.coverage(h)
    assert medicaid.who == [2, 3]


def test_wic_children_under_five_only(household: Any) -> None:
    h = household(people=[(30, "head", 1500), (3, "child", 0), (6, "child", 0)])
    assert other.wic(h, on_snap=False, medicaid_who=[]).who == [1]


def test_school_meals_tiers(household: Any) -> None:
    free = other.school_meals(household(people=[(30, "head", 1000), (8, "child", 0)]), on_snap=False)
    paid = other.school_meals(household(people=[(30, "head", 9000), (8, "child", 0)]), on_snap=False)
    assert free.status == "likely" and paid.status == "unlikely"
    universal = other.school_meals(household(state="CA", people=[(30, "head", 9000), (8, "child", 0)]), on_snap=False)
    assert universal.status == "likely"


def test_lifeline_through_snap(household: Any) -> None:
    assert other.lifeline(household(people=[(30, "head", 9000)]), on_snap=True, on_medicaid=False).monthly == 9.25
    assert other.lifeline(household(people=[(30, "head", 9000)]), on_snap=False, on_medicaid=False).status == "unlikely"


def test_total_counts_cash_value_programs_once(household: Any) -> None:
    results = evaluate(household(rent=700, people=[(30, "head", 1000), (5, "child", 0)]))
    r = by(results)
    expected = 12 * r["snap"].monthly + 12 * r["lifeline"].monthly + r["eitc"].annual + r["ctc"].annual
    assert total_per_year(results) == expected


def test_older_dependent_gets_the_500_credit(household: Any) -> None:
    # a 17-year-old isn't a CTC child but is a dependent: $500 credit for other dependents, non-refundable
    h = household(people=[(45, "head", 5000), (17, "child", 0)])
    r = tax.ctc(h)
    assert r.annual == 500
    # with no income tax owed, the $500 isn't paid out: the refund part needs a child under 17
    assert tax.ctc(household(people=[(45, "head", 1000), (17, "child", 0)])).status == "unlikely"


def test_snap_disability_counts_once_benefits_are_received(household: Any) -> None:
    # 7 CFR 271.2: the uncapped shelter deduction needs a member 60+ or receiving disability benefits
    people = [{"age": 40, "relationship": "head", "earned_monthly": 3220}, {"age": 37, "relationship": "spouse", "disabled": True}]
    no_benefit = snap.snap(household(state="IN", rent=1870, utilities="heating_cooling", people=people))
    people[1]["social_security_monthly"] = 900
    with_benefit = snap.snap(household(state="IN", rent=1870, utilities="heating_cooling", people=people))
    assert any(s.source == "snap_disabled" for s in no_benefit.steps)
    assert not any(s.source == "snap_disabled" for s in with_benefit.steps)


def test_eitc_is_the_smaller_of_phase_in_and_phased_out_maximum(household: Any) -> None:
    # 26 U.S.C. 32(a)(2). Earned $11,040, AGI $26,520 (with unemployment), 3+ children, head of household:
    # phase-in 45% x 11,040 = 4,968; maximum less phase-out = 8,231 - 21.06% x (26,520 - 23,890) = 7,677 -> 4,968
    people = [{"age": 24, "relationship": "head", "earned_monthly": 920, "other_income_monthly": 1290}] + [
        {"age": a, "relationship": "child"} for a in (0, 12, 11, 4)
    ]
    assert tax.eitc(household(state="KY", people=people)).annual == 4968
