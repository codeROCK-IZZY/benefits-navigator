"""Computes reference answers for the benchmark households with PolicyEngine US, an independent open-source model.

    pip install policyengine-us          # in a separate environment; it is large and slow to load
    python eval/reference.py             # writes data/reference.json (all 600 households in one simulation)

The period is December 2026: SNAP fiscal year 2027 figures, the 2026 poverty guidelines, and tax year 2026.

Two settings differ from PolicyEngine's defaults, and both are facts Claimable doesn't ask about:
- everyone meets SNAP work rules (the time limit for adults without children depends on hours worked and months used);
- everyone meets WIC's nutrition-risk test (WIC clinics find a risk for almost every applicant).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YEAR, MONTH = "2026", "2026-12"

# (variable, period, entity) to record. Person-level values are lists in member order.
OUTPUTS = [
    ("is_snap_eligible", MONTH, "spm_unit"),
    ("snap", MONTH, "spm_unit"),
    ("snap_normal_allotment", MONTH, "spm_unit"),
    ("snap_gross_income", MONTH, "spm_unit"),
    ("snap_net_income", MONTH, "spm_unit"),
    ("snap_utility_allowance", MONTH, "spm_unit"),
    ("snap_excess_shelter_expense_deduction", MONTH, "spm_unit"),
    ("snap_dependent_care_deduction", MONTH, "spm_unit"),
    ("snap_excess_medical_expense_deduction", MONTH, "spm_unit"),
    ("snap_standard_deduction", MONTH, "spm_unit"),
    ("meets_snap_gross_income_test", MONTH, "spm_unit"),
    ("meets_snap_net_income_test", MONTH, "spm_unit"),
    ("meets_snap_asset_test", MONTH, "spm_unit"),
    ("meets_snap_categorical_eligibility", MONTH, "spm_unit"),
    ("snap_max_allotment", MONTH, "spm_unit"),
    ("snap_unit_size", MONTH, "spm_unit"),
    ("is_medicaid_eligible", YEAR, "person"),
    ("medicaid_category", YEAR, "person"),
    ("is_chip_eligible", YEAR, "person"),
    ("medicaid_income_level", YEAR, "person"),
    ("is_wic_eligible", MONTH, "person"),
    ("wic_category", MONTH, "person"),
    ("meets_wic_income_test", MONTH, "spm_unit"),
    ("meets_wic_categorical_eligibility", MONTH, "person"),
    ("wic", MONTH, "person"),
    ("school_meal_tier", YEAR, "spm_unit"),
    ("is_school_meal_categorically_eligible", YEAR, "spm_unit"),
    ("state_has_universal_free_school_meals", YEAR, "spm_unit"),
    ("school_meal_fpg_ratio", YEAR, "spm_unit"),
    ("is_lifeline_eligible", YEAR, "spm_unit"),
    ("eitc", YEAR, "tax_unit"),
    ("refundable_ctc", YEAR, "tax_unit"),
    ("non_refundable_ctc", YEAR, "tax_unit"),
    ("ctc", YEAR, "tax_unit"),
    ("adjusted_gross_income", YEAR, "tax_unit"),
    ("income_tax_before_credits", YEAR, "tax_unit"),
    ("tax_unit_size", YEAR, "tax_unit"),
    ("filing_status", YEAR, "tax_unit"),
]


def situation(rows: list[dict]) -> tuple[dict, dict[str, list[str]]]:
    people, groups = {}, {k: {} for k in ("households", "families", "spm_units", "tax_units", "marital_units")}
    members: dict[str, list[str]] = {}
    for row in rows:
        hid, h = row["id"], row["household"]
        ids = [f"{hid}_p{i}" for i in range(len(h["people"]))]
        members[hid] = ids
        for i, (pid, p) in enumerate(zip(ids, h["people"], strict=True)):
            ss = 12 * p["social_security_monthly"]
            person = {
                "age": {YEAR: p["age"]},
                "employment_income": {YEAR: 12 * p["earned_monthly"]},
                "social_security_retirement" if p["age"] >= 62 else "social_security_disability": {YEAR: ss},
                "unemployment_compensation": {YEAR: 12 * p["other_income_monthly"]},
                "is_pregnant": {YEAR: p["pregnant"]},
                "is_disabled": {YEAR: p["disabled"]},
                "is_tax_unit_head": {YEAR: p["relationship"] == "head"},
                "is_tax_unit_spouse": {YEAR: p["relationship"] == "spouse"},
                "is_tax_unit_dependent": {YEAR: p["relationship"] == "child"},
                "weekly_hours_worked": {YEAR: 35 if p["earned_monthly"] > 0 else 0},
                "meets_snap_work_requirements_person": {MONTH: True},
                "is_wic_at_nutritional_risk": {MONTH: True},
                # Only what the household reported: PolicyEngine would otherwise add SSI it computes the person is
                # owed, and a Medicare Part B premium as a medical cost. Our inputs already state income and costs.
                "ssi": {f"{YEAR}-{m:02d}": 0 for m in range(1, 13)},
                "medicare_part_b_premium": {YEAR: 0},
            }
            if i == 0:
                person["rent"] = {YEAR: 12 * h["rent_monthly"]}
                person["child_support_received"] = {YEAR: 12 * h["child_support_received_monthly"]}
                person["bank_account_assets"] = {YEAR: h["assets"]}
            people[pid] = person
        older = [pid for pid, p in zip(ids, h["people"], strict=True) if p["age"] >= 60 or p["disabled"]]
        if h["medical_monthly"] and older:
            people[older[0]]["other_medical_expenses"] = {YEAR: 12 * h["medical_monthly"]}
        # Childcare is what the family pays, so no imputed subsidy; and no imputed TANF cash on top of reported income.
        spm = {
            "members": ids,
            "spm_unit_pre_subsidy_childcare_expenses": {YEAR: 12 * h["childcare_monthly"]},
            "child_care_subsidies": {YEAR: 0},
            "tanf": {YEAR: 0},
        }
        if h["utilities"] == "heating_cooling":
            spm["heating_cooling_expense"] = {YEAR: 1200}
        elif h["utilities"] == "other_utilities":
            spm["electricity_expense"] = {YEAR: 1200}
            spm["pre_subsidy_electricity_expense"] = {YEAR: 1200}  # what SNAP's utility allowance reads
            spm["water_expense"] = {YEAR: 480}
        elif h["utilities"] == "phone_only":
            spm["phone_expense"] = {YEAR: 600}
        groups["spm_units"][hid] = spm
        groups["households"][hid] = {"members": ids, "state_name": {YEAR: h["state"]}}
        groups["families"][hid] = {"members": ids}
        groups["tax_units"][hid] = {"members": ids}
        couple = [pid for pid, p in zip(ids, h["people"], strict=True) if p["relationship"] in ("head", "spouse")]
        groups["marital_units"][f"{hid}_m"] = {"members": couple}
        for pid, p in zip(ids, h["people"], strict=True):
            if p["relationship"] == "child":
                groups["marital_units"][f"{pid}_m"] = {"members": [pid]}
    return {"people": people, **groups}, members


def main() -> None:
    rows = json.loads((ROOT / "data" / "households.json").read_text(encoding="utf-8"))
    t = time.time()
    from policyengine_us import Simulation

    print(f"loaded policyengine in {time.time() - t:.0f}s", flush=True)
    sit, members = situation(rows)
    sim = None
    for _ in range(6):  # an input defined for a different period or entity fails here, not after the next load
        try:
            sim = Simulation(situation=sit)
            break
        except Exception as e:
            msg = str(e)
            bad = [
                v for v in {k for p in sit["people"].values() for k in p} | {k for g in sit["spm_units"].values() for k in g} if v in msg
            ]
            print(f"  situation rejected ({type(e).__name__}: {msg[:200]}); dropping {bad}", flush=True)
            if not bad:
                raise
            for ent in [sit["people"], sit["spm_units"]]:
                for d in ent.values():
                    for v in bad:
                        d.pop(v, None)
    assert sim is not None
    out: dict[str, dict] = {r["id"]: {} for r in rows}
    order = list(members)
    offsets, n = {}, 0
    for hid in order:
        offsets[hid] = n
        n += len(members[hid])
    for var, period, entity in OUTPUTS:
        t1 = time.time()
        try:
            values = sim.calculate(var, period)
            arr = values.decode_to_str() if hasattr(values, "decode_to_str") else values
            arr = [x.item() if hasattr(x, "item") else str(x) for x in arr]
        except Exception as e:  # keep going; one bad variable shouldn't cost another 30-minute load
            print(f"  {var}: {type(e).__name__}: {str(e)[:200]}", flush=True)
            continue
        for i, hid in enumerate(order):
            if entity == "person":
                out[hid][var] = arr[offsets[hid] : offsets[hid] + len(members[hid])]
            else:
                out[hid][var] = arr[i]
        print(f"  {var} {time.time() - t1:.1f}s", flush=True)
    import policyengine_us

    meta = {"model": "policyengine-us", "version": getattr(policyengine_us, "__version__", "?"), "period": {"year": YEAR, "month": MONTH}}
    (ROOT / "data" / "reference.json").write_text(json.dumps({"meta": meta, "households": out}, indent=0) + "\n", encoding="utf-8")
    print(f"wrote data/reference.json in {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    sys.exit(main())
