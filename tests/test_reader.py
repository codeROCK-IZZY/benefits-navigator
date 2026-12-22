"""The rule-based reader: plain descriptions in, household facts out, with the quote each fact came from."""

from __future__ import annotations

import pytest

from claimable.extract import read
from claimable.household import Household


def test_full_description() -> None:
    r = read(
        "I'm a single mom in Ohio with two kids, ages 3 and 7. I make about $1,800 a month working at a grocery "
        "store. Rent is $950 and I pay for heat. Daycare for my youngest is $400 a month."
    )
    h = r.household
    assert h["state"] == "OH"
    assert sorted(p["age"] for p in h["people"] if p["relationship"] == "child") == [3, 7]
    assert h["people"][0]["earned_monthly"] == 1800
    assert h["rent_monthly"] == 950 and h["childcare_monthly"] == 400
    assert h["utilities"] == "heating_cooling"
    assert r.missing == []
    Household(**h)  # the reading is a valid household


def test_hourly_wage_and_spouse() -> None:
    h = read(
        "I'm 26 and pregnant, married, living in Texas. My husband works construction for $21 an hour, "
        "40 hours a week, and I'm not working right now. Rent is $1,150."
    ).household
    assert h["state"] == "TX"
    assert h["people"][0]["pregnant"] is True
    spouse = [p for p in h["people"] if p["relationship"] == "spouse"]
    assert len(spouse) == 1 and spouse[0]["earned_monthly"] == pytest.approx(21 * 40 * 52 / 12, abs=1)


def test_weekly_unemployment_is_other_income() -> None:
    h = read("I'm 41, single, no children, in Pennsylvania. I was laid off and get $380 a week in unemployment. Rent is $850.").household
    assert len(h["people"]) == 1
    assert h["people"][0]["other_income_monthly"] == pytest.approx(380 * 52 / 12, abs=1)
    assert h["people"][0]["earned_monthly"] == 0


def test_social_security_and_medical() -> None:
    h = read(
        "I'm 67 and live alone in Florida. My Social Security is $1,240 a month. I rent a small apartment for "
        "$800 and pay my own electric and heat. My prescriptions cost about $90 a month."
    ).household
    assert h["people"][0]["age"] == 67
    assert h["people"][0]["social_security_monthly"] == 1240
    assert h["medical_monthly"] == 90


def test_baby_in_months() -> None:
    h = read(
        "I am 34, single, in Georgia. I make $15 an hour, 30 hours a week. Rent is $900. I have a 4-year-old and a 9 month old baby."
    ).household
    assert sorted(p["age"] for p in h["people"] if p["relationship"] == "child") == [0, 4]


def test_asks_for_what_it_could_not_find() -> None:
    r = read("Can I get food stamps? I make $2,000 a month.")
    assert "state" in r.missing and "rent" in r.missing
    assert "income" not in r.missing


def test_every_fact_carries_its_quote() -> None:
    text = "I live in Oregon with my son, he's 6. I earn $2,400 a month. Rent is $1,300."
    r = read(text)
    assert r.facts
    for f in r.facts:
        assert f.quote and f.quote.lower() in text.lower()
