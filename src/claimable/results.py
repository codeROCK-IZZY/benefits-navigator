"""What the engine returns: per program, a verdict, an amount, and the steps that led there, each with its source."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

# likely: the household meets every rule we check. unlikely: it fails at least one. The agency makes the final call.
Status = Literal["likely", "unlikely"]


class Step(BaseModel):
    text: str
    source: str | None = None  # key into rules.SOURCES
    passed: bool | None = None  # None for steps that are arithmetic, not tests


class ProgramResult(BaseModel):
    program: str
    name: str
    status: Status
    monthly: float | None = None  # estimated value per month, where the program pays a set amount
    annual: float | None = None  # tax credits are paid once a year, at tax time
    who: list[int] = []  # indexes of the people it covers, for person-level programs
    steps: list[Step]
    apply: str = ""  # where to apply (official site)
    bring: list[str] = []  # documents the agency usually asks for

    @property
    def value_per_year(self) -> float:
        if self.status != "likely":
            return 0.0
        return self.annual if self.annual is not None else (self.monthly or 0.0) * 12
