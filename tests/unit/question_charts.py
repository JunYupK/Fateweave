"""Synthetic charts shared by the question tests."""

from datetime import time
from functools import lru_cache

from fateweave.domain.calendar import normalize_birth
from fateweave.domain.manse import compute_chart
from fateweave.models.facts import ChartSnapshot
from fateweave.models.inputs import BirthProfileInput


def make_chart(
    birth_date: str, birth_time: time | None, gender: str, start: int = 2026, years: int = 2
) -> ChartSnapshot:
    birth = normalize_birth(
        BirthProfileInput(
            birth_date=birth_date,
            calendar="solar",
            birth_time=birth_time,
            gender_for_daewoon=gender,
        )
    )
    return compute_chart(birth, sewoon_start_year=start, sewoon_years=years)


@lru_cache
def zi_chart() -> ChartSnapshot:
    return make_chart("1990-03-12", time(10, 30), "male")


@lru_cache
def pair_charts() -> list[ChartSnapshot]:
    return [
        make_chart("1990-03-10", time(10, 30), "male", years=10),
        make_chart("1990-03-19", time(10, 30), "female", years=10),
    ]
