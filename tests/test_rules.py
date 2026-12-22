"""The parameter file must carry the published figures (2026 HHS guidelines, USDA FY2027 SNAP COLA, Rev. Proc. 2025-32)."""

from __future__ import annotations

import pytest

from claimable import rules as R


@pytest.mark.parametrize(
    ("state", "size", "annual"),
    [("TX", 1, 15960), ("TX", 4, 33000), ("AK", 1, 19950), ("AK", 3, 34150), ("HI", 2, 24890), ("NY", 9, 61400)],
)
def test_poverty_guidelines_2026(state: str, size: int, annual: int) -> None:
    assert R.fpl_annual(state, size) == annual


def test_snap_fy2027_federal_figures() -> None:
    snap = R.rules()["snap"]
    sizes = [1, 2, 3, 4, 5, 6, 7, 8]
    assert [R.by_size(snap["max_allotment"], "TX", n) for n in sizes] == [306, 562, 808, 1023, 1217, 1463, 1616, 1841]
    assert R.by_size(snap["max_allotment"], "TX", 9) == 1841 + 225
    assert [R.by_size(snap["standard_deduction"], "TX", n) for n in (1, 3, 4, 5, 6)] == [217, 217, 229, 268, 308]
    assert snap["shelter_cap"]["contiguous"] == 769
    assert (snap["asset_limit"], snap["asset_limit_elderly_disabled"]) == (3000, 4750)


def test_tax_2026_figures() -> None:
    eitc, ctc, tax = R.rules()["eitc"], R.rules()["ctc"], R.rules()["tax"]
    assert eitc["max"] == [664, 4427, 7316, 8231]
    assert ctc["amount"] == 2200 and ctc["refundable_max"] == 1700
    assert tax["standard_deduction"] == {"single": 16100, "joint": 32200, "head": 24150}


def test_every_cited_source_is_a_link() -> None:
    for key, src in R.sources().items():
        assert src["url"].startswith("https://"), key
        assert src["title"], key
