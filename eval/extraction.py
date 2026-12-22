"""Scores how well plain-language descriptions are read into households.

    python eval/extraction.py dev            # rule-based reader
    python eval/extraction.py dev --model    # free model with verified quotes, falling back to the rules
    python eval/extraction.py test [--model] # once, at the end

Each description has a hand-written answer. A field counts as right when it matches the answer (money within 2% or $5).
"Asks" checks the questions: it must ask for what's missing, and nothing else.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FIELDS = [
    "state",
    "size",
    "adult_ages",
    "child_ages",
    "earned",
    "unearned",
    "rent",
    "childcare",
    "medical",
    "child_support",
    "assets",
    "pregnant",
    "disabled",
    "utilities",
    "asks",
]
MONEY = {"earned", "unearned", "rent", "childcare", "medical", "child_support", "assets"}


def bucket(age: int | None) -> str:
    if age is None:
        return "?"
    return "<25" if age < 25 else "25-59" if age < 60 else "60-64" if age < 65 else "65+"


def summary(h: dict[str, Any], missing: list[str] | None = None) -> dict[str, Any]:
    ppl = h.get("people", [])
    adults = [p for p in ppl if p.get("relationship") != "child"]
    kids = [p for p in ppl if p.get("relationship") == "child"]
    return {
        "state": h.get("state"),
        "size": len(ppl),
        "adult_ages": sorted(bucket(p.get("age", 35)) for p in adults),
        "child_ages": sorted((p.get("age") if p.get("age") is not None else -1) for p in kids),
        "earned": sum(p.get("earned_monthly", 0) or 0 for p in ppl),
        "unearned": sum(
            (p.get("unearned_monthly", 0) or 0) + (p.get("social_security_monthly", 0) or 0) + (p.get("other_income_monthly", 0) or 0)
            for p in ppl
        ),
        "rent": h.get("rent_monthly", 0) or 0,
        "childcare": h.get("childcare_monthly", 0) or 0,
        "medical": h.get("medical_monthly", 0) or 0,
        "child_support": h.get("child_support_received_monthly", 0) or 0,
        "assets": h.get("assets", 0) or 0,
        "pregnant": any(p.get("pregnant") for p in ppl),
        "disabled": sum(bool(p.get("disabled")) for p in ppl),
        "utilities": h.get("utilities", "heating_cooling"),
        "asks": sorted(set(missing or [])),
    }


def same(field: str, got: Any, want: Any) -> bool:
    if field in MONEY:
        return abs(got - want) <= max(5.0, 0.02 * abs(want))
    return bool(got == want)


def score(rows: list[dict[str, Any]], reader: Any) -> dict[str, Any]:
    right: Counter[str] = Counter()
    misses: list[str] = []
    perfect = 0
    for row in rows:
        got_h, missing = reader(row["text"])
        got = summary(got_h, missing)
        want = summary(row["gold"], row.get("ask", []))
        bad = [f for f in FIELDS if not same(f, got[f], want[f])]
        for f in FIELDS:
            right[f] += f not in bad
        perfect += not bad
        for f in bad:
            misses.append(f"{row['id']} {f}: got {got[f]!r} want {want[f]!r}")
    n = len(rows)
    return {
        "n": n,
        "all_fields_right": round(perfect / n, 3),
        "field_accuracy": round(sum(right.values()) / (n * len(FIELDS)), 3),
        "per_field": {f: round(right[f] / n, 3) for f in FIELDS},
        "misses": misses,
    }


def rules_reader(text: str) -> tuple[dict[str, Any], list[str]]:
    from claimable.extract import read

    r = read(text)
    return r.household, r.missing


def model_reader(text: str) -> tuple[dict[str, Any], list[str]]:
    from claimable.agent import understand

    u = understand(text)
    return u.household, u.missing


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("split", choices=["dev", "test"])
    ap.add_argument("--model", action="store_true")
    a = ap.parse_args()
    rows = [r for r in json.loads((ROOT / "data" / "descriptions.json").read_text(encoding="utf-8")) if r["split"] == a.split]
    name = "model + rules" if a.model else "rules"
    res = score(rows, model_reader if a.model else rules_reader)
    print(f"{name} on {a.split} ({res['n']}): all fields right {res['all_fields_right']:.1%}, field accuracy {res['field_accuracy']:.1%}")
    for f, v in res["per_field"].items():
        print(f"  {f:14s} {v:.0%}")
    for m in res["misses"]:
        print("  miss", m)
    out = ROOT / "eval" / "reports" / f"extraction-{a.split}.json"
    report = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    if a.split == "test" and name in report:
        print("(first test run kept in the report)")
    else:
        report[name] = {k: v for k, v in res.items()}
        out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
