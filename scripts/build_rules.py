"""Writes src/claimable/data/rules.json: federal figures typed in from the official documents, plus state tables.

    python scripts/build_rules.py <path to policyengine_us/parameters>

Federal figures (poverty guidelines, SNAP fiscal year 2027, tax year 2026) are entered by hand below from the
documents cited next to them. The state tables (SNAP's state options, utility allowances, Medicaid and CHIP limits,
universal school meals) are read from PolicyEngine US's parameter files, which cite a state or federal source for
each value. Where PolicyEngine also holds a federal figure, the script checks it against the hand-entered one.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATE = "2026-12-01"
STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD "
    "TN TX UT VT VA WA WV WI WY"
).split()
# Where a state has several SNAP utility regions, PolicyEngine's default for a household with no county.
UTILITY_REGION = {"AK": "AK_C", "NY": "NY_ONY"}

SOURCES = {
    "fpl": (
        "HHS 2026 Poverty Guidelines, 91 FR (January 15, 2026)",
        "https://www.federalregister.gov/documents/2026/01/15/2026-00755/annual-update-of-the-hhs-poverty-guidelines",
    ),
    "snap_cola": (
        "USDA FNS, SNAP Fiscal Year 2027 Cost-of-Living Adjustments (as republished in Wisconsin DHS Operations Memo 26-32)",
        "https://www.dhs.wisconsin.gov/dms/memos/ops/dms-ops-2026-32.pdf",
    ),
    "snap_income": ("7 CFR 273.9(b): what counts as income for SNAP", "https://www.ecfr.gov/current/title-7/section-273.9#p-273.9(b)"),
    "snap_gross": (
        "7 CFR 273.9(a): gross income limit of 130% of poverty",
        "https://www.ecfr.gov/current/title-7/section-273.9#p-273.9(a)",
    ),
    "snap_net": ("7 CFR 273.9(a): net income limit of 100% of poverty", "https://www.ecfr.gov/current/title-7/section-273.9#p-273.9(a)"),
    "snap_assets": (
        "7 CFR 273.8 resource limits; FY2027 amounts in the USDA COLA memo",
        "https://www.ecfr.gov/current/title-7/section-273.8",
    ),
    "snap_disabled": (
        "7 CFR 271.2: definition of an elderly or disabled member",
        "https://www.ecfr.gov/current/title-7/section-271.2",
    ),
    "snap_work": (
        "7 U.S.C. 2015(o) as amended by P.L. 119-21 section 10102; USDA guidance on the time limit and its exceptions",
        "https://www.fns.usda.gov/snap/obbb-abawd-exemptions-implementation",
    ),
    "snap_deductions": (
        "7 CFR 273.9(d): earned income, standard, dependent care and medical deductions",
        "https://www.ecfr.gov/current/title-7/section-273.9#p-273.9(d)",
    ),
    "snap_shelter": (
        "7 CFR 273.9(d)(6): excess shelter deduction and utility allowances",
        "https://www.ecfr.gov/current/title-7/section-273.9#p-273.9(d)(6)",
    ),
    "snap_benefit": (
        "7 CFR 273.10(e): benefit = maximum allotment minus 30% of net income",
        "https://www.ecfr.gov/current/title-7/section-273.10#p-273.10(e)",
    ),
    "snap_bbce": (
        "Broad-based categorical eligibility, 7 CFR 273.2(j)(2); state limits from PolicyEngine US (gov/hhs/tanf/non_cash), which cites each state's manual",
        "https://www.fns.usda.gov/snap/broad-based-categorical-eligibility",
    ),
    "snap_sua": (
        "USDA standard utility allowances by state, FY2026 table (latest in PolicyEngine US)",
        "https://www.fna.usda.gov/sites/default/files/resource-files/2026-05-21-SUA-Table-FY26.xlsx",
    ),
    "medicaid_magi": ("42 CFR 435.603: MAGI household income", "https://www.ecfr.gov/current/title-42/section-435.603"),
    "medicaid_limits": (
        "Medicaid and CHIP income limits by state (CMS), as compiled in PolicyEngine US; limits include the 5% disregard",
        "https://www.medicaid.gov/medicaid/national-medicaid-chip-program-information/medicaid-childrens-health-insurance-program-basic-health-program-eligibility-levels",
    ),
    "chip_limits": (
        "CHIP income limits by state (CMS), as compiled in PolicyEngine US",
        "https://www.medicaid.gov/medicaid/national-medicaid-chip-program-information/medicaid-childrens-health-insurance-program-basic-health-program-eligibility-levels",
    ),
    "medicaid_aged": (
        "Medicaid for people 65+ and people with disabilities (non-MAGI rules)",
        "https://www.medicaid.gov/medicaid/eligibility-policy/index.html",
    ),
    "eitc": ("IRS Rev. Proc. 2025-32, section 4.06 (2026 EITC amounts); 26 U.S.C. 32", "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf"),
    "ctc": (
        "26 U.S.C. 24 as amended by P.L. 119-21; IRS Rev. Proc. 2025-32 (2026 amounts)",
        "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf",
    ),
    "tax": ("IRS Rev. Proc. 2025-32: 2026 tax brackets and standard deduction", "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf"),
    "wic": ("7 CFR 246.7: WIC income limit of 185% of poverty", "https://www.ecfr.gov/current/title-7/section-246.7"),
    "wic_adjunctive": (
        "7 CFR 246.7(d)(2)(vi): SNAP, Medicaid and TANF families meet WIC's income rule",
        "https://www.ecfr.gov/current/title-7/section-246.7#p-246.7(d)(2)(vi)",
    ),
    "meals": (
        "7 CFR 245.1 and the 2026-27 income eligibility guidelines: free at 130%, reduced price at 185% of poverty",
        "https://www.ecfr.gov/current/title-7/part-245",
    ),
    "meals_categorical": (
        "7 CFR 245.6(b): children in SNAP households are certified for free meals",
        "https://www.ecfr.gov/current/title-7/section-245.6",
    ),
    "meals_universal": (
        "States that serve free school meals to all students (FRAC; state laws), as compiled in PolicyEngine US",
        "https://frac.org/hsmfa-report-2024",
    ),
    "lifeline": (
        "47 CFR 54.409: Lifeline eligibility (135% of poverty or SNAP, Medicaid and others); 47 CFR 54.403 ($9.25 a month)",
        "https://www.ecfr.gov/current/title-47/section-54.409",
    ),
}

FPL = {"contiguous": [15960, 5680], "AK": [19950, 7100], "HI": [18360, 6530]}

SNAP = {
    "period": "Federal fiscal year 2027 (October 1, 2026 to September 30, 2027)",
    "gross_limit": 1.3,
    "net_limit": 1.0,
    "benefit_reduction": 0.3,
    "earned_income_deduction": 0.2,
    "medical_threshold": 35,
    "asset_limit": 3000,
    "asset_limit_elderly_disabled": 4750,
    # 48 states and DC from the FY2027 memo. Alaska (urban) and Hawaii: sizes 1-4 where published, the rest scaled
    # from the 48-state table; flagged as approximate in the answer.
    "max_allotment": {
        "contiguous": {"sizes": [306, 562, 808, 1023, 1217, 1463, 1616, 1841], "extra": 225},
        "HI": {"sizes": [496, 910, 1307, 1655], "approximate_above": 4},
        "AK": {"sizes": [392], "approximate_above": 1},
    },
    "standard_deduction": {"contiguous": {"sizes": [217, 217, 217, 229, 268, 308]}},
    "shelter_cap": {"contiguous": 769},
    "min_benefit": {"contiguous": 25},
}


EITC = {
    "max": [664, 4427, 7316, 8231],
    "phase_in_rate": [0.0765, 0.34, 0.40, 0.45],
    "phaseout_rate": [0.0765, 0.1598, 0.2106, 0.2106],
    "phaseout_start": {"single": [10860, 23890, 23890, 23890], "joint": [18140, 31160, 31160, 31160]},
    "min_age": 25,
    "max_age": 64,
}


def at(series, date=DATE):
    """Value of a dated series on the date. Keys may be strings (incl. year 0000) or dates; values may carry metadata."""
    best = None
    for k in sorted(series, key=str):
        ks = str(k)
        if len(ks) == 10 and ks[4] == "-" and ks <= date:
            best = series[k]
    if isinstance(best, dict) and "value" in best:
        best = best["value"]
    return best


class _Loader(yaml.SafeLoader):
    """Keeps dates as strings: PolicyEngine uses 0000-01-01 for 'always', which is not a valid date."""


_Loader.yaml_implicit_resolvers = {
    k: [r for r in v if r[0] != "tag:yaml.org,2002:timestamp"] for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def load(params: Path, rel: str) -> dict:
    return yaml.load((params / rel).read_text(encoding="utf-8"), Loader=_Loader)


def by_key(params: Path, rel: str) -> dict:
    d = load(params, rel)
    return {k: at(v) for k, v in d.items() if isinstance(v, dict) and k not in ("metadata",) and any("-" in str(x) for x in v)}


def finite(x):
    if x is None or (isinstance(x, float) and (math.isinf(x) or math.isnan(x))):
        return None
    return x


def main() -> None:
    params = Path(sys.argv[1]) / "gov"
    checks: list[str] = []

    def check(name, ours, theirs):
        ok = ours == theirs
        checks.append(f"{'ok  ' if ok else 'DIFF'} {name}: ours {ours} / PolicyEngine {theirs}")

    snap_p = "usda/snap/income/deductions/"
    std = load(params, snap_p + "standard.yaml")
    for region, key in (("contiguous", "CONTIGUOUS_US"), ("AK", "AK"), ("HI", "HI")):
        pe = [at(std[key][i]) for i in range(1, 7)]
        if region == "contiguous":
            check("SNAP standard deduction", SNAP["standard_deduction"]["contiguous"]["sizes"], pe)
        else:
            SNAP["standard_deduction"][region] = {"sizes": pe}
    eitc_p = "irs/credits/eitc/"

    def ladder(rel: str) -> list:
        return [at(b["amount"]["values"], "2026-06-30") for b in load(params, eitc_p + rel)["brackets"]]

    start, bonus = ladder("phase_out/start.yaml"), ladder("phase_out/joint_bonus.yaml")
    E = EITC
    check("EITC maximum", E["max"], ladder("max.yaml"))
    check("EITC phase-out start", E["phaseout_start"]["single"], start)
    check(
        "EITC joint phase-out start", E["phaseout_start"]["joint"], [s + (bonus[0] if i == 0 else bonus[-1]) for i, s in enumerate(start)]
    )
    cap = by_key(params, snap_p + "excess_shelter_expense/cap.yaml")
    check("SNAP shelter cap", SNAP["shelter_cap"]["contiguous"], cap["CONTIGUOUS_US"])
    SNAP["shelter_cap"].update(AK=cap["AK_URBAN"], HI=cap["HI"])
    rate = at(load(params, "usda/snap/min_allotment/rate.yaml")["values"])
    for region in ("AK", "HI"):  # minimum benefit: 8% of the one-person maximum (7 CFR 273.10(e)(2)(ii)(C))
        SNAP["min_benefit"][region] = math.floor(rate * SNAP["max_allotment"][region]["sizes"][0])
    assets = load(params, "usda/snap/asset_test/limit.yaml")
    check(
        "SNAP asset limits",
        [SNAP["asset_limit"], SNAP["asset_limit_elderly_disabled"]],
        [
            at(assets["standard"]["values"] if "values" in assets["standard"] else assets["standard"]),
            at(assets["elderly_disabled"]["values"] if "values" in assets["elderly_disabled"] else assets["elderly_disabled"]),
        ],
    )

    nc = "hhs/tanf/non_cash/"
    gross, gross_ed, asset = (
        by_key(params, nc + "income_limit/gross.yaml"),
        by_key(params, nc + "income_limit/gross_hheod.yaml"),
        by_key(params, nc + "asset_limit.yaml"),
    )
    net_ed, net_non = (
        by_key(params, nc + "income_limit/net_applies/hheod.yaml"),
        by_key(params, nc + "income_limit/net_applies/non_hheod.yaml"),
    )
    small_exempt = by_key(params, nc + "income_limit/net_applies/minimum_allotment_size_exempt.yaml")
    requires_all = by_key(params, nc + "requires_all_for_hheod.yaml")
    ny = {k: at(load(params, nc + f"income_limit/ny/{k}.yaml")["values"]) for k in ("dependent_care", "earned_income")}
    sua = by_key(params, snap_p + "utility/standard/main.yaml")
    lua = by_key(params, snap_p + "utility/limited/main.yaml")
    lua_on = by_key(params, snap_p + "utility/limited/active.yaml")
    single = {u: by_key(params, snap_p + f"utility/single/{u}.yaml") for u in ("electricity", "water", "phone")}
    always = by_key(params, snap_p + "utility/always_standard.yaml")

    def sized(kind: str) -> dict[str, list[int]]:
        """States whose allowance depends on household size: {state: [size 1, size 2, ...]}."""
        base = snap_p + f"utility/{kind}/by_household_size/"
        listed = at(load(params, base + "states.yaml")["values"]) or []
        table = load(params, base + "amount.yaml")
        return {st: [at(table[st][n]) for n in sorted(k for k in table[st] if isinstance(k, int))] for st in listed if st in table}

    sua_sized, lua_sized = sized("standard"), sized("limited")
    smd = by_key(params, snap_p + "excess_medical_expense/standard.yaml")

    med = "hhs/medicaid/eligibility/categories/"
    groups = {
        "adult": med + "adult",
        "parent": med + "parent",
        "pregnant": med + "pregnant",
        "infant": med + "infant",
        "child_1_5": med + "young_child",
        "child_6_18": med + "older_child",
        "young_adult": med + "young_adult",
        "chip_child": "hhs/chip/child",
        "chip_pregnant": "hhs/chip/pregnant",
    }
    limits = {g: by_key(params, p + "/income_limit.yaml") for g, p in groups.items()}
    universal = by_key(params, "usda/school_meals/state_universal_free_meals.yaml")

    states = {}
    for st in STATES:
        region = UTILITY_REGION.get(st, st)
        bbce = finite(gross.get(st))
        row = {
            "bbce_gross": bbce if bbce and bbce > 0 else None,
            "bbce_gross_elderly_disabled": finite(gross_ed.get(st)) if bbce else None,
            "bbce_asset": finite(asset.get(st)) if bbce else None,
            "bbce_net_test": bool(net_non.get(st, False)) if bbce else False,
            "bbce_net_test_elderly_disabled": bool(net_ed.get(st, False)) if bbce else False,
            "bbce_small_household_net_exempt": bool(small_exempt.get(st, False)),
            "bbce_elderly_disabled_needs_all": bool(requires_all.get(st, False)) or st == "GA",
            "standard_medical": smd.get(st) or None,
            "sua_without_bills_if_elderly_disabled": bool(always.get(st, False)),
            "sua": {
                "heating_cooling": sua_sized.get(region) or sua.get(region, 0),
                "other_utilities": (lua_sized.get(region) or lua.get(region, 0))
                if lua_on.get(region)
                else (single["electricity"].get(region, 0) or 0) + (single["water"].get(region, 0) or 0),
                "phone_only": single["phone"].get(region, 0) or 0,
            },
        }
        if st == "NY":
            row["ny_gross"] = ny
        states[st] = row
    SNAP["states"] = states

    medicaid = {"disregard": 0.0, "states": {}}
    for st in STATES:
        medicaid["states"][st] = {g: (lambda v: v if v is not None and v > 0 else None)(finite(limits[g].get(st))) for g in groups}
    # Oregon covers children under 19 up to 305% of the poverty line through Medicaid-expansion CHIP, which is
    # Medicaid coverage (Oregon Health Plan) rather than a separate CHIP program (state plan OR-24-0006).
    or_chip = at(load(params, "states/or/oha/medicaid/expansion_chip/income_limit.yaml")["values"])
    for g in ("infant", "child_1_5", "child_6_18"):
        medicaid["states"]["OR"][g] = max(medicaid["states"]["OR"][g] or 0, or_chip)
    rules = {
        "as_of": "December 2026",
        "sources": {k: {"title": t, "url": u} for k, (t, u) in SOURCES.items()},
        "fpl": {"year": 2026, "amounts": FPL},
        "snap": SNAP,
        "medicaid": medicaid,
        "wic": {"income_limit": 1.85, "child_age_limit": 5},
        "school_meals": {
            "free_limit": 1.30,
            "reduced_limit": 1.85,
            "min_age": 5,
            "max_age": 18,
            "universal_states": sorted(st for st in STATES if universal.get(st)),
        },
        "lifeline": {"income_limit": 1.35, "monthly_discount": 9.25},
        "eitc": EITC,
        "ctc": {
            "amount": 2200,
            "other_dependent": 500,
            "age_limit": 17,
            "refundable_max": 1700,
            "refundable_rate": 0.15,
            "refundable_threshold": 2500,
            "phaseout_start": {"single": 200000, "head": 200000, "joint": 400000},
            "phaseout_rate": 0.05,
        },
        "tax": {
            "year": 2026,
            "standard_deduction": {"single": 16100, "head": 24150, "joint": 32200},
            "additional_aged": {"single": 2050, "head": 2050, "joint": 1650},
            "senior_deduction": {
                "amount": 6000,
                "phaseout_rate": 0.06,
                "phaseout_start": {"single": 75000, "head": 75000, "joint": 150000},
            },
            "brackets": {
                "single": [[12400, 0.10], [50400, 0.12], [105700, 0.22], [201775, 0.24], [256225, 0.32], [640600, 0.35], [None, 0.37]],
                "head": [[17700, 0.10], [67450, 0.12], [105700, 0.22], [201750, 0.24], [256200, 0.32], [640600, 0.35], [None, 0.37]],
                "joint": [[24800, 0.10], [100800, 0.12], [211400, 0.22], [403550, 0.24], [512450, 0.32], [768700, 0.35], [None, 0.37]],
            },
            "social_security": {"base": {"single": 25000, "joint": 32000}, "adjusted_base": {"single": 34000, "joint": 44000}},
        },
    }
    out = ROOT / "src" / "claimable" / "data" / "rules.json"
    out.write_text(json.dumps(rules, indent=1) + "\n", encoding="utf-8")
    print("\n".join(checks))
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
