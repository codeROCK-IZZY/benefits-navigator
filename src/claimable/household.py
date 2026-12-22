"""The household a person describes. Money is monthly, in US dollars, because that is how people talk about pay and rent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD "
    "TN TX UT VT VA WA WV WI WY"
).split()

# One family that files taxes together: a head, maybe a spouse, and their children.
Relationship = Literal["head", "spouse", "child"]
# What the household pays for utilities. SNAP gives a fixed allowance per state for each kind.
Utilities = Literal["heating_cooling", "other_utilities", "phone_only", "none"]


class Person(BaseModel):
    age: int = Field(ge=0, le=120)
    relationship: Relationship = "head"
    earned_monthly: float = Field(0, ge=0, description="Wages and net self-employment income, before tax")
    social_security_monthly: float = Field(0, ge=0, description="Social Security retirement or disability (SSDI); SSI too")
    other_income_monthly: float = Field(0, ge=0, description="Unemployment, pensions and other taxable income")
    pregnant: bool = False
    disabled: bool = False


class Household(BaseModel):
    state: str
    people: list[Person] = Field(min_length=1, max_length=12)
    rent_monthly: float = Field(0, ge=0, description="Rent, or mortgage plus property tax and insurance")
    utilities: Utilities = "heating_cooling"
    childcare_monthly: float = Field(0, ge=0, description="Paid child care so an adult can work or study")
    medical_monthly: float = Field(0, ge=0, description="Out-of-pocket medical costs of members aged 60+ or disabled")
    child_support_received_monthly: float = Field(0, ge=0)
    assets: float = Field(0, ge=0, description="Cash and bank balances")

    @model_validator(mode="after")
    def _check(self) -> Household:
        self.state = self.state.upper()
        if self.state not in STATES:
            raise ValueError(f"unknown state {self.state!r}")
        if sum(p.relationship == "head" for p in self.people) != 1:
            raise ValueError("exactly one person must be the head of the household")
        if sum(p.relationship == "spouse" for p in self.people) > 1:
            raise ValueError("at most one spouse")
        return self

    # Derived facts the programs share.
    @property
    def size(self) -> int:
        return len(self.people)

    @property
    def adults(self) -> list[Person]:
        return [p for p in self.people if p.relationship in ("head", "spouse")]

    @property
    def children(self) -> list[Person]:
        return [p for p in self.people if p.relationship == "child"]

    @property
    def married(self) -> bool:
        return any(p.relationship == "spouse" for p in self.people)

    @property
    def earned(self) -> float:
        return sum(p.earned_monthly for p in self.people)

    @property
    def unearned(self) -> float:
        return sum(p.social_security_monthly + p.other_income_monthly for p in self.people) + self.child_support_received_monthly

    @property
    def gross(self) -> float:
        return self.earned + self.unearned

    @property
    def elderly_or_disabled(self) -> bool:
        return any(p.age >= 60 or p.disabled for p in self.people)

    @property
    def pregnancies(self) -> int:
        return sum(p.pregnant for p in self.people)
