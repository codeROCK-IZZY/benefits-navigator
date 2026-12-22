"""Measures how often Claimable's rules engine agrees with PolicyEngine US on the benchmark households.

    python eval/agreement.py dev      # while building
    python eval/agreement.py test     # once, at the end

Agreement is scored per program. "Missed" means PolicyEngine finds the household (or person) eligible and Claimable
doesn't: the costly error, because a family told "no" usually doesn't apply. "Extra" is the reverse.

Medicaid is compared for people under 65 without a disability, the income-based groups Claimable models. For people
65+ or with a disability, states also use separate asset-tested rules that Claimable only points to.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from claimable.engine import evaluate  # noqa: E402
from claimable.household import Household  # noqa: E402

PROGRAMS = ["snap", "medicaid", "chip", "wic", "school_meals", "lifeline", "eitc", "ctc"]


def ours(h: Household) -> dict[str, Any]:
    res = {r.program: r for r in evaluate(h)}
    meals = res["school_meals"]
    tier = "PAID" if meals.status != "likely" else ("FREE" if meals.name.startswith("Free school") else "REDUCED")
    return {
        "snap": res["snap"].monthly if res["snap"].status == "likely" else 0.0,
        "medicaid": set(res["medicaid"].who),
        "chip": set(res["chip"].who),
        "wic": set(res["wic"].who),
        "school_meals": tier,
        "lifeline": res["lifeline"].status == "likely",
        "eitc": res["eitc"].annual or 0.0,
        "ctc": res["ctc"].annual or 0.0,
    }


def theirs(ref: dict[str, Any]) -> dict[str, Any]:
    def who(var: str) -> set[int]:
        return {i for i, v in enumerate(ref.get(var, [])) if v}

    return {
        "snap": float(ref["snap"]) if ref.get("is_snap_eligible") else 0.0,
        "medicaid": who("is_medicaid_eligible"),
        "chip": who("is_chip_eligible"),
        "wic": who("is_wic_eligible"),
        "school_meals": str(ref.get("school_meal_tier", "PAID")),
        "lifeline": bool(ref.get("is_lifeline_eligible")),
        "eitc": float(ref.get("eitc", 0)),
        # PolicyEngine's non_refundable_ctc is the credit before the tax-liability limit; what a family receives
        # is the refundable part plus the non-refundable part up to the income tax owed.
        "ctc": float(ref.get("refundable_ctc", 0))
        + min(float(ref.get("non_refundable_ctc", 0)), float(ref.get("income_tax_before_credits", 0))),
    }


def compare(rows: list[dict[str, Any]], ref: dict[str, Any]) -> dict[str, Any]:
    stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"n": 0, "agree": 0, "missed": 0, "extra": 0, "abs_err": [], "within_10": 0, "amount_n": 0}
    )
    diffs: list[str] = []
    every_program = 0
    for row in rows:
        h = Household.model_validate(row["household"])
        a, b = ours(h), theirs(ref[row["id"]])
        all_ok = True
        for prog in PROGRAMS:
            s = stats[prog]
            if prog in ("medicaid", "chip", "wic"):
                people = range(h.size)
                if prog == "medicaid":
                    people = [i for i, p in enumerate(h.people) if p.age < 65 and not p.disabled]
                for i in people:
                    x, y = i in a[prog], i in b[prog]
                    s["n"] += 1
                    s["agree"] += x == y
                    s["missed"] += y and not x
                    s["extra"] += x and not y
                    if x != y:
                        all_ok = False
                        diffs.append(f"{row['id']} {h.state} {prog} person {i} (age {h.people[i].age}): ours {x} theirs {y}")
                continue
            x, y = a[prog], b[prog]
            if prog in ("snap", "eitc", "ctc"):
                ex, ey = x > 0, y > 0
                s["n"] += 1
                s["agree"] += ex == ey
                s["missed"] += ey and not ex
                s["extra"] += ex and not ey
                if ex and ey:
                    s["amount_n"] += 1
                    s["abs_err"].append(abs(x - y))
                    s["within_10"] += abs(x - y) <= 10
                if ex != ey or abs(x - y) > 10:
                    all_ok = False
                    diffs.append(f"{row['id']} {h.state} {prog}: ours {x:.0f} theirs {y:.0f}")
            else:
                if prog == "school_meals" and not any(5 <= p.age <= 18 and p.relationship == "child" for p in h.people):
                    continue
                s["n"] += 1
                s["agree"] += x == y
                pos = {"FREE": 2, "REDUCED": 1, "PAID": 0} if prog == "school_meals" else {True: 1, False: 0}
                s["missed"] += pos[y] > pos[x]
                s["extra"] += pos[x] > pos[y]
                if x != y:
                    all_ok = False
                    diffs.append(f"{row['id']} {h.state} {prog}: ours {x} theirs {y}")
        every_program += all_ok
    report: dict[str, Any] = {"households": len(rows), "all_programs_agree": round(every_program / len(rows), 3), "programs": {}}
    for prog in PROGRAMS:
        s = stats[prog]
        entry = {
            "compared": s["n"],
            "agreement": round(s["agree"] / s["n"], 3) if s["n"] else None,
            "missed": s["missed"],
            "extra": s["extra"],
        }
        if s["amount_n"]:
            errs = sorted(s["abs_err"])
            entry["amount_within_10"] = round(s["within_10"] / s["amount_n"], 3)
            entry["median_abs_error"] = round(errs[len(errs) // 2], 2)
        report["programs"][prog] = entry
    report["disagreements"] = diffs
    return report


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    rows = [r for r in json.loads((ROOT / "data" / "households.json").read_text(encoding="utf-8")) if r["split"] == split]
    ref = json.loads((ROOT / "data" / "reference.json").read_text(encoding="utf-8"))["households"]
    rep = compare(rows, ref)
    print(f"{split}: {rep['households']} households, all programs agree on {rep['all_programs_agree']:.1%}")
    for prog, e in rep["programs"].items():
        amt = f"  amount within $10: {e['amount_within_10']:.0%}  median error ${e['median_abs_error']}" if "amount_within_10" in e else ""
        print(f"  {prog:13s} {e['agreement']:.1%} of {e['compared']}  missed {e['missed']}  extra {e['extra']}{amt}")
    if "-v" in sys.argv:
        for d in rep["disagreements"]:
            print("  ", d)
    out = ROOT / "eval" / "reports" / f"agreement-{split}.json"
    if split == "test" and out.exists():
        print("(first test run kept in the report)")
        return
    out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
