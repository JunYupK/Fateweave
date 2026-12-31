"""Yearly fortune (신년운세): months by solar term and year-luck-v1 marks per topic.

`marks(chart, pillar)` scores one incoming pillar (a month or the year) for money, work, health
and love, and turns the points into good / neutral / caution. The rule table (docs/superpowers/
specs/2026-12-31-yearly-fortune-report-design.md §5) is a Fateweave design hypothesis: it is not
calibrated against outcomes, and a mark is not a probability. A changed table is a new version.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fateweave.domain import depth, timing
from fateweave.domain import tables as t
from fateweave.domain.manse import term_date
from fateweave.models.facts import ChartSnapshot

YEAR_LUCK_VERSION = "year-luck-v1"
TOPICS = ("money", "work", "health", "love")
TOPIC_KO = {"money": "재물", "work": "일", "health": "건강", "love": "연애"}
THRESHOLDS = {"money": (2, -1), "work": (3, -2), "health": (2, -2), "love": (4, -1)}
_MARK_KO = {"good": "기회", "neutral": "보통", "caution": "주의"}
# 節 that open 寅月 … 丑月; 소한 opens 丑月 in January of the next year.
_MONTH_TERMS = (
    "입춘",
    "경칩",
    "청명",
    "입하",
    "망종",
    "소서",
    "입추",
    "백로",
    "한로",
    "입동",
    "대설",
)
_LAST_TERM = "소한"
POINTS = {
    "WEALTH_STAR": 2,
    "OUTPUT_STAR": 1,
    "ROB_STAR": -2,
    "PEER_STAR": -1,
    "WEALTH_SEAT_CHUNG": -1,
    "OFFICE_STAR": 2,
    "SEAL_STAR": 1,
    "HURTING_STAR": -2,
    "MONTH_SEAT_CHUNG": -2,
    "MONTH_SEAT_HYEONG": -1,
    "SEASON_RELIEF": 1,
    "DAY_SEAT_CHUNG": -2,
    "DAY_SEAT_HYEONG": -1,
    "PRESSURE_STAR": -1,
    "OVERLOAD": -1,
    "FAVORABLE": 1,
    "FAVORABLE_BOTH": 2,
    "UNFAVORABLE": -1,
}
_OVERLOAD_COUNT = 3  # surface characters of one element


def mark_ko(topic: str, mark: str) -> str:
    """기회 / 보통 / 주의; a good health month is 안정."""
    return "안정" if (topic, mark) == ("health", "good") else _MARK_KO[mark]


def luck_months(target_year: int) -> list[dict[str, Any]]:
    """The target year's January (still the previous year's 丑月), then 寅月 … 丑月."""
    pillars = [
        timing.month_pillars(timing.year_pillar(target_year - 1))[-1][0],
        *(p for p, _ in timing.month_pillars(timing.year_pillar(target_year))),
    ]
    starts = [
        term_date(target_year, _LAST_TERM),
        *(term_date(target_year, name) for name in _MONTH_TERMS),
        term_date(target_year + 1, _LAST_TERM),
    ]
    ends = [*starts[1:], term_date(target_year + 1, _MONTH_TERMS[0])]
    return [
        {
            "index": i,
            "year": start.year,
            "month": start.month,
            "label": f"{'다음 해 ' if start.year > target_year else ''}{start.month}월",
            "pillar": pillar,
            "starts": start.isoformat(),
            "ends": (end - timedelta(days=1)).isoformat(),
            "prelude": i == 0,
        }
        for i, (pillar, start, end) in enumerate(zip(pillars, starts, ends, strict=True))
    ]


def _surface_elements(chart: ChartSnapshot) -> dict[str, int]:
    counts = dict.fromkeys(t.ELEMENT_ORDER, 0)
    for stem, branch in depth.pillars(chart).values():
        counts[t.STEM_ELEMENT[stem]] += 1
        counts[t.BRANCH_ELEMENT[branch]] += 1
    return counts


def _cues(chart: ChartSnapshot, pillar: str) -> dict[str, list[str]]:
    """Cue codes per topic (money, work, health) for one incoming pillar."""
    day_stem = chart.day_pillar[0]
    stem, branch = pillar
    natal = depth.pillars(chart)
    gods = {t.ten_god(day_stem, stem), t.branch_ten_god(day_stem, branch)}
    groups = {t.TEN_GOD_GROUP[g] for g in gods}
    elements = [t.STEM_ELEMENT[stem], t.BRANCH_ELEMENT[branch]]
    candidates = depth.favorable_elements(chart)
    matches = sum(e in candidates for e in elements)

    def meets(position: str, relation: str) -> bool:
        return any(rel == relation for rel, _, _ in t.pair_relations(branch, natal[position][1]))

    support = ["FAVORABLE"] if matches else ["UNFAVORABLE"] if candidates else []

    money = [*support]
    if "財星" in groups:
        money.append("WEALTH_STAR")
    if "食傷" in groups:
        money.append("OUTPUT_STAR")
    if "劫財" in gods:
        money.append("ROB_STAR")
    elif "比肩" in gods:
        money.append("PEER_STAR")
    wealth_seats = [
        pos
        for pos, (_, natal_branch) in natal.items()
        if t.TEN_GOD_GROUP[t.branch_ten_god(day_stem, natal_branch)] == "財星"
    ]
    if any(meets(pos, "沖") for pos in wealth_seats):
        money.append("WEALTH_SEAT_CHUNG")

    work = [*support]
    if "官星" in groups:
        work.append("OFFICE_STAR")
    if "印星" in groups:
        work.append("SEAL_STAR")
    if "傷官" in gods:
        work.append("HURTING_STAR")
    if meets("month", "沖"):
        work.append("MONTH_SEAT_CHUNG")
    elif meets("month", "刑"):
        work.append("MONTH_SEAT_HYEONG")

    health = ["FAVORABLE_BOTH"] if matches == 2 else [*support]
    if set(depth.johu(chart)["elements"]) & set(elements):
        health.append("SEASON_RELIEF")
    if meets("day", "沖"):
        health.append("DAY_SEAT_CHUNG")
    if meets("day", "刑"):
        health.append("DAY_SEAT_HYEONG")
    weak = depth.strength_consensus(chart)["level"] in ("身弱", "極身弱")
    if weak and "偏官" in gods:
        health.append("PRESSURE_STAR")
    surface = _surface_elements(chart)
    if any(surface[e] >= _OVERLOAD_COUNT for e in elements):
        health.append("OVERLOAD")
    return {"money": money, "work": work, "health": health}


def _mark(topic: str, points: int) -> str:
    good, caution = THRESHOLDS[topic]
    return "good" if points >= good else "caution" if points <= caution else "neutral"


def marks(chart: ChartSnapshot, pillar: str) -> dict[str, dict[str, Any]]:
    """Per topic: the mark, its points and the cues for (`plus`) and against (`minus`) it."""
    scored: dict[str, dict[str, Any]] = {}
    for topic, cues in _cues(chart, pillar).items():
        points = sum(POINTS[c] for c in cues)
        scored[topic] = {
            "mark": _mark(topic, points),
            "points": points,
            "plus": [c for c in cues if POINTS[c] > 0],
            "minus": [c for c in cues if POINTS[c] < 0],
        }
    love = timing.signals(chart, pillar, favorable=depth.favorable_elements(chart))
    scored["love"] = {
        "mark": _mark("love", love["signal"]),
        "points": love["signal"],
        "plus": love["cues"],
        "minus": love["cautions"],
    }
    return scored
