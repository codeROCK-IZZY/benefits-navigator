"""Generates the benchmark households, once, with a fixed seed.

    python eval/households.py      # writes data/households.json

The first 200 are the dev split (used while building the engine). The other 400 are the test split, which is scored once,
at the end. The split is fixed in the first commit so it can't be chosen after seeing results.

Incomes are drawn as multiples of the poverty line, so most households land near the limits where programs switch on or
off. That is where a benefits calculator is most often wrong, and where being wrong costs a family the most.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from claimable.household import STATES, Household  # noqa: E402

SEED = 2026
N_DEV, N_TEST = 200, 400
FPL_MONTHLY_1, FPL_MONTHLY_ADD = 15960 / 12, 5680 / 12  # 2026 HHS poverty guideline, 48 states (only used to spread incomes)


def money(r: random.Random, lo: float, hi: float) -> float:
    return float(round(r.uniform(lo, hi) / 10) * 10)


def make(r: random.Random) -> dict:
    kind = r.choices(["single", "single_parent", "couple", "couple_kids", "older"], [0.22, 0.30, 0.10, 0.26, 0.12])[0]
    people: list[dict] = []
    if kind == "older":
        people.append({"age": r.randint(60, 88), "relationship": "head"})
        if r.random() < 0.4:
            people.append({"age": r.randint(58, 88), "relationship": "spouse"})
    else:
        head_age = r.randint(19, 58)
        people.append({"age": head_age, "relationship": "head"})
        if kind in ("couple", "couple_kids"):
            people.append({"age": max(18, head_age + r.randint(-6, 6)), "relationship": "spouse"})
        if kind in ("single_parent", "couple_kids"):
            for _ in range(r.choices([1, 2, 3, 4], [0.35, 0.35, 0.2, 0.1])[0]):
                young = r.random() < 0.35
                people.append({"age": r.randint(0, 4) if young else r.randint(5, 18), "relationship": "child"})
    for p in people:
        p["earned_monthly"] = 0.0
        p["social_security_monthly"] = 0.0
        p["other_income_monthly"] = 0.0
        p["pregnant"] = p["relationship"] != "child" and 18 <= p["age"] <= 42 and r.random() < 0.08
        p["disabled"] = r.random() < (0.10 if p["relationship"] != "child" else 0.03)
    for p in [p for p in people if p["pregnant"]][1:]:
        p["pregnant"] = False  # one pregnancy per household
    adults = [p for p in people if p["relationship"] != "child"]
    workers = [p for p in adults if p["age"] < 67 and not p["disabled"]] or ([adults[0]] if r.random() < 0.15 else [])
    size = len(people)
    fpl = FPL_MONTHLY_1 + FPL_MONTHLY_ADD * (size - 1)
    if workers and r.random() > 0.12:
        total = fpl * r.uniform(0.05, 3.2)
        shares = [r.random() for _ in workers]
        for w, s in zip(workers, shares, strict=True):
            w["earned_monthly"] = float(round(total * s / sum(shares) / 10) * 10)
    for p in adults:
        if p["age"] >= 62 or p["disabled"]:
            p["social_security_monthly"] = money(r, 700, 2300) if r.random() < 0.85 else 0.0
        elif r.random() < 0.08:
            p["other_income_monthly"] = money(r, 300, 1500)  # unemployment
    kids = [p for p in people if p["relationship"] == "child"]
    child_support = money(r, 150, 700) if kind == "single_parent" and r.random() < 0.25 else 0.0
    rent = 0.0 if r.random() < 0.12 else money(r, 350, 2400)
    working = any(p["earned_monthly"] > 0 for p in people)
    childcare = money(r, 150, 1300) if working and any(k["age"] < 13 for k in kids) and r.random() < 0.35 else 0.0
    older_or_disabled = any(p["age"] >= 60 or p["disabled"] for p in people)
    medical = money(r, 40, 450) if older_or_disabled and r.random() < 0.45 else 0.0
    assets = r.choices([money(r, 0, 2000), money(r, 2000, 6000), money(r, 6000, 25000)], [0.68, 0.22, 0.10])[0]
    h = {
        "state": r.choice(STATES),
        "people": people,
        "rent_monthly": rent,
        "utilities": r.choices(["heating_cooling", "other_utilities", "phone_only", "none"], [0.6, 0.2, 0.1, 0.1])[0],
        "childcare_monthly": childcare,
        "medical_monthly": medical,
        "child_support_received_monthly": child_support,
        "assets": assets,
    }
    Household.model_validate(h)  # every generated household must be valid input
    return h


def main() -> None:
    r = random.Random(SEED)
    rows = []
    for i in range(N_DEV + N_TEST):
        rows.append({"id": f"h{i + 1:04d}", "split": "dev" if i < N_DEV else "test", "household": make(r)})
    out = ROOT / "data" / "households.json"
    out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} households to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
