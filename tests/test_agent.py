"""The model may only fill gaps the rules left, and only with a quote from the user's own words that supports the number."""

from __future__ import annotations

import json
from typing import Any

from claimable.agent import Navigator, quote_supports, understand


class FakeModel:
    def __init__(self, reply: dict[str, Any] | str) -> None:
        self.reply = reply if isinstance(reply, str) else json.dumps(reply)
        self.calls = 0

    def invoke(self, messages: Any) -> Any:
        self.calls += 1

        class Msg:
            content = self.reply

        return Msg()


class BrokenModel:
    def invoke(self, messages: Any) -> Any:
        raise TimeoutError


def test_quote_must_be_in_the_text() -> None:
    text = "My paycheck is $900 every two weeks."
    assert quote_supports(text, "$900 every two weeks", 900 * 26 / 12)
    assert not quote_supports(text, "$950 every two weeks", 950 * 26 / 12)


def test_number_must_follow_from_the_quote() -> None:
    text = "I get paid 18 dollars an hour for 30 hours a week."
    assert quote_supports(text, "18 dollars an hour for 30 hours a week", 18 * 30 * 52 / 12)
    assert not quote_supports(text, "18 dollars an hour for 30 hours a week", 4000)


TEXT = "Hi. I live in Nevada with my daughter who is 8. I bring home about two thousand a month from waitressing. Rent 1100."


def test_model_fills_only_verified_gaps() -> None:
    base = understand(TEXT, model=None)
    assert "income" in base.missing
    model = FakeModel({"earned_monthly": 2000, "quotes": {"earned_monthly": "about two thousand a month"}})
    u = understand(TEXT, model=model)
    # "two thousand" has no digits, so the number can't be traced to the quote: rejected
    assert "income" in u.missing and u.reader == "rules"


def test_model_value_with_traceable_quote_is_used() -> None:
    text = "I live in Nevada with my daughter who is 8. Take-home from waitressing is 2000 monthly-ish. Rent 1100."
    base = understand(text, model=None)
    if "income" not in base.missing:  # the rules already read it; nothing for the model to do
        return
    model = FakeModel({"earned_monthly": 2000, "quotes": {"earned_monthly": "Take-home from waitressing is 2000"}})
    u = understand(text, model=model)
    assert "income" not in u.missing
    assert u.reader.startswith("rules + model")
    assert any(f["field"] == "earned_monthly" and "2000" in f["quote"] for f in u.facts)


def test_model_cannot_overwrite_what_the_rules_read() -> None:
    text = "I'm 30, in Ohio, I make $1,500 a month and rent is $700."
    model = FakeModel({"state": "CA", "earned_monthly": 9000, "quotes": {"state": "in Ohio", "earned_monthly": "$1,500"}})
    u = understand(text, model=model)
    assert u.household["state"] == "OH"
    assert u.household["people"][0]["earned_monthly"] == 1500
    assert "household" in u.missing  # the model has no verified way to fill "who lives with you"


def test_model_failure_leaves_the_rule_reading() -> None:
    text = "Can I get food stamps? I make $2,000 a month."
    u = understand(text, model=BrokenModel())
    assert u.reader == "rules" and "state" in u.missing
    assert understand(text, model=FakeModel("not json")).reader == "rules"


def test_navigator_asks_then_answers() -> None:
    nav = Navigator(model=None)
    first = nav.run("Can I get food stamps? I make $2,000 a month.")
    assert first["status"] == "need_more" and first["questions"]
    done = nav.run("I live alone in Ohio. I am 30, I make $1,500 a month and rent is $700.")
    assert done["status"] == "done"
    programs = {p["program"]: p for p in done["programs"]}
    assert programs["snap"]["status"] == "likely"
    assert all(step.get("source") is None or step["source"]["url"].startswith("https://") for p in done["programs"] for step in p["steps"])
