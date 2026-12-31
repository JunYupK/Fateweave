"""year-luck-v1: solar-term months and the monthly marks of the yearly (신년운세) report."""

import random
from collections import Counter
from datetime import date, time, timedelta
from itertools import pairwise

import pytest

from fateweave.domain.calendar import normalize_birth
from fateweave.domain.manse import compute_chart
from fateweave.domain.yearly import TOPICS, luck_months, mark_ko, marks
from fateweave.models.facts import ChartSnapshot
from fateweave.models.inputs import BirthProfileInput


def chart(birth_date: str, birth_time: time | None, gender: str) -> ChartSnapshot:
    birth = normalize_birth(
        BirthProfileInput(
            birth_date=birth_date,
            calendar="solar",
            birth_time=birth_time,
            gender_for_daewoon=gender,
        )
    )
    return compute_chart(birth, sewoon_start_year=2027, sewoon_years=1)


def test_months_follow_solar_terms():
    rows = luck_months(2027)
    assert len(rows) == 13 and [r["index"] for r in rows] == list(range(13))
    assert (rows[0]["label"], rows[0]["pillar"], rows[0]["prelude"]) == ("1월", "辛丑", True)
    assert (rows[0]["starts"], rows[0]["ends"]) == ("2027-01-05", "2027-02-03")
    assert (rows[1]["label"], rows[1]["pillar"], rows[1]["starts"]) == (
        "2월",
        "壬寅",
        "2027-02-04",
    )
    assert not any(r["prelude"] for r in rows[1:])
    assert (rows[10]["label"], rows[10]["starts"]) == ("11월", "2027-11-08")
    assert (rows[12]["label"], rows[12]["year"], rows[12]["pillar"]) == (
        "다음 해 1월",
        2028,
        "癸丑",
    )
    assert (rows[12]["starts"], rows[12]["ends"]) == ("2028-01-06", "2028-02-03")
    for a, b in pairwise(rows):
        assert date.fromisoformat(a["ends"]) + timedelta(days=1) == date.fromisoformat(b["starts"])


# points (money, work, health, love) for 丁未 (the year), 辛丑, then 壬寅 … 癸丑
NEUTRAL = [
    (-1, -2, -1, -2),
    (3, -2, 0, 6),
    (0, 3, 0, 1),
    (0, 3, -1, 0),
    (1, 1, 0, 2),
    (-1, 1, -1, 0),
    (-2, 0, -3, -3),
    (-1, -2, -1, -2),
    (3, 0, 0, 4),
    (3, -4, 0, 3),
    (3, 0, 0, 2),
    (2, 2, 0, 4),
    (0, 1, 0, 1),
    (1, 0, 0, 2),
]
WEAK = [
    (0, -1, 1, 0),
    (2, -3, -1, 4),
    (0, 4, 0, 3),
    (1, 3, 1, 2),
    (2, 2, 1, 1),
    (0, 2, 2, 0),
    (-1, -1, 2, 3),
    (0, -1, 1, 0),
    (2, -1, -3, -1),
    (2, -3, -1, 1),
    (2, -1, -1, 4),
    (1, 1, -2, 6),
    (-1, 1, -2, 0),
    (0, -1, -1, 0),
]


@pytest.mark.parametrize(
    ("birth", "expected"),
    [
        (("1990-03-12", time(10, 30), "male"), NEUTRAL),  # 庚午 己卯 丙子 癸巳, 中和
        (("1990-01-01", time(16, 30), "male"), WEAK),  # 己巳 丙子 丙寅 丙申, 身弱
    ],
)
def test_points_match_the_rule_table(birth, expected):
    snap = chart(*birth)
    pillars = ["丁未", *(m["pillar"] for m in luck_months(2027))]
    got = [tuple(marks(snap, p)[k]["points"] for k in TOPICS) for p in pillars]
    assert got == expected


def test_thresholds_and_cues():
    m = marks(chart("1990-03-12", time(10, 30), "male"), "丙午")
    assert {k: v["mark"] for k, v in m.items()} == {
        "money": "caution",
        "work": "neutral",
        "health": "caution",
        "love": "caution",
    }
    assert "ROB_STAR" in m["money"]["minus"] and "PEER_STAR" not in m["money"]["minus"]
    assert "DAY_SEAT_CHUNG" in m["health"]["minus"]


def test_mark_names():
    assert mark_ko("health", "good") == "안정" and mark_ko("money", "good") == "기회"
    assert mark_ko("love", "neutral") == "보통" and mark_ko("health", "caution") == "주의"


def test_marks_are_not_one_sided():
    rng = random.Random(7)
    seen = {k: Counter() for k in TOPICS}
    pillars = [m["pillar"] for m in luck_months(2027)[1:]]
    for _ in range(60):
        born = date(1965, 1, 1) + timedelta(days=rng.randrange(365 * 42))
        hour = None if rng.random() < 0.15 else time(rng.randrange(24), rng.randrange(60))
        snap = chart(born.isoformat(), hour, rng.choice(["male", "female"]))
        for p in pillars:
            for k, v in marks(snap, p).items():
                seen[k][v["mark"]] += 1
    for k, counts in seen.items():
        total = sum(counts.values())
        assert set(counts) == {"good", "neutral", "caution"}, k
        assert max(counts.values()) / total <= 0.85, (k, counts)
