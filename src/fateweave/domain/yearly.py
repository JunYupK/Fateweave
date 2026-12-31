"""Yearly fortune (신년운세): months by solar term and year-luck-v1 marks per topic.

`marks(chart, pillar)` scores one incoming pillar (a month or the year) for money, work, health
and love, and turns the points into good / neutral / caution. The rule table (docs/superpowers/
specs/2026-12-31-yearly-fortune-report-design.md §5) is a Fateweave design hypothesis: it is not
calibrated against outcomes, and a mark is not a probability. A changed table is a new version.

`build_yearly_evidence(chart, target_year)` = the general rules minus PALACES, KINSHIP and
APTITUDE_CUES, plus YEAR_LUCK (the year's marks), MONTH_LUCK (13 months) and SAMJAE (삼재).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from fateweave.domain import depth, timing
from fateweave.domain import tables as t
from fateweave.domain.general import GENERAL_RULES
from fateweave.domain.glossary import hangul
from fateweave.domain.manse import term_date
from fateweave.domain.rules import _Draft, _rules_ref, build_evidence
from fateweave.models.facts import ChartSnapshot, Evidence

Rule = Callable[[ChartSnapshot], list[_Draft]]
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


def rolling_months(today: date) -> list[dict[str, Any]]:
    """The month (절입 to 절입) that contains `today` and the eleven after it."""
    rows = [r for y in range(today.year - 1, today.year + 2) for r in luck_months(y)[1:]]
    iso = today.isoformat()
    first = next(i for i, r in enumerate(rows) if r["starts"] <= iso <= r["ends"])
    return [
        {**r, "index": i, "label": f"{r['year']}년 {r['month']}월"}
        for i, r in enumerate(rows[first : first + 12])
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


CUE_KO = {
    "WEALTH_STAR": "돈과 현실 감각의 기운이 들어옴",
    "OUTPUT_STAR": "재능을 펼쳐 돈으로 잇는 기운",
    "ROB_STAR": "돈을 두고 경쟁하거나 새어 나가기 쉬운 기운",
    "PEER_STAR": "돈을 나눠 쓸 일이 생기는 기운",
    "WEALTH_SEAT_CHUNG": "재물 자리가 흔들림",
    "OFFICE_STAR": "책임과 자리의 기운이 들어옴",
    "SEAL_STAR": "배움·문서·도움의 기운이 들어옴",
    "HURTING_STAR": "윗사람이나 규칙과 부딪히기 쉬운 기운",
    "MONTH_SEAT_CHUNG": "일과 사회 자리가 흔들림",
    "MONTH_SEAT_HYEONG": "일과 사회 자리에 긴장",
    "SEASON_RELIEF": "타고난 계절의 치우침을 달래는 기운",
    "DAY_SEAT_CHUNG": "몸과 생활의 자리가 흔들림",
    "DAY_SEAT_HYEONG": "몸과 생활의 자리에 긴장",
    "PRESSURE_STAR": "힘에 부치는 압박의 기운",
    "OVERLOAD": "이미 많은 기운이 더 쌓임",
    "FAVORABLE": "나에게 도움이 되는 기운",
    "FAVORABLE_BOTH": "겉과 속 모두 나에게 도움이 되는 기운",
    "UNFAVORABLE": "나에게 부담이 되는 기운",
    # love: the cues of timing.signals, without its jargon names
    "SPOUSE_STAR_STEM": "인연의 기운이 겉으로 드러남",
    "SPOUSE_STAR_BRANCH": "인연의 기운이 속에서 받쳐 줌",
    "DAY_STEM_HAP": "나와 손잡는 끌림",
    "SPOUSE_PALACE_HAP": "인연 자리와 손잡는 끌림",
    "SPOUSE_PALACE_SAMHAP": "인연 자리와 한 방향으로 모임",
    "SPOUSE_PALACE_SAME_TEN_GOD": "인연 자리와 닮은 기운",
    "DOHWA": "사람의 눈길을 끄는 기운",
    "HONGYEOM": "짙은 매력의 기운",
    "EOKBU_FAVORABLE": "나에게 도움이 되는 기운",
    "PALACE_CHUNG": "인연 자리가 흔들림",
    "PALACE_HYEONG": "인연 자리에 긴장",
    "PALACE_WONJIN": "인연 자리와 서로 거슬림",
    "RIVAL_STAR": "경쟁이나 말다툼이 생기기 쉬운 기운",
}
MARK_ASSUMPTION = (
    f"{YEAR_LUCK_VERSION}: traditional cues with Fateweave design-hypothesis points and "
    "thresholds, not calibrated against outcomes; not a probability"
)
MONTH_BOUNDARY_ASSUMPTION = (
    "months run between 節 dates (KST); the month before 입춘 belongs to the previous year"
)
# 삼재 years (enter, stay, leave) by the 三合 group of the birth-year branch.
_SAMJAE_YEARS = {"亥卯未": "巳午未", "寅午戌": "申酉戌", "巳酉丑": "亥子丑", "申子辰": "寅卯辰"}
_SAMJAE_STAGES = ("enter", "stay", "leave")
_SAMJAE_STAGE_KO = {"enter": "들어오는 해", "stay": "머무는 해", "leave": "나가는 해"}
_ZODIAC_KO = dict(
    zip(
        "子丑寅卯辰巳午未申酉戌亥",
        ("쥐", "소", "호랑이", "토끼", "용", "뱀", "말", "양", "원숭이", "닭", "개", "돼지"),
        strict=True,
    )
)
SAMJAE_ASSUMPTION = (
    "folk 삼재 by the 三合 group of the birth-year branch (year from 입춘); a custom, "
    "not a forecast"
)
_NOT_IN_YEARLY = ("PALACES", "KINSHIP", "APTITUDE_CUES")


def samjae(year_branch: str, target_year: int) -> dict[str, Any]:
    group = next(g for g in _SAMJAE_YEARS if year_branch in g)
    index = _SAMJAE_YEARS[group].find(timing.year_pillar(target_year)[1])
    stage = _SAMJAE_STAGES[index] if index >= 0 else None
    return {"applies": stage is not None, "stage": stage}


def _marks_text(scored: dict[str, dict[str, Any]]) -> str:
    parts = []
    for topic in TOPICS:
        m = scored[topic]
        cues = ", ".join(dict.fromkeys(CUE_KO[c] for c in [*m["plus"], *m["minus"]]))
        parts.append(
            f"{TOPIC_KO[topic]} {mark_ko(topic, m['mark'])}({cues or '두드러진 단서 없음'})"
        )
    return "; ".join(parts)


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일"


def _year_luck_rule(chart: ChartSnapshot, target_year: int) -> list[_Draft]:
    pillar = timing.year_pillar(target_year)
    scored = marks(chart, pillar)
    return [
        _Draft(
            kind="rule_derived",
            operands={"year": target_year, "year_pillar": pillar, "marks": scored},
            text_ko=f"{target_year}년({hangul(pillar)}년) 한 해: {_marks_text(scored)}",
            source_ref=_rules_ref("YEAR_LUCK"),
            depends=frozenset(depth.pillars(chart)),
            assumptions=(MARK_ASSUMPTION, timing.YEAR_PILLAR_ASSUMPTION),
        )
    ]


def _month_luck_drafts(chart: ChartSnapshot, rows: list[dict[str, Any]]) -> list[_Draft]:
    drafts = []
    for row in rows:
        scored = marks(chart, row["pillar"])
        note = ", 아직 지난해 기운" if row["prelude"] else ""
        drafts.append(
            _Draft(
                kind="rule_derived",
                operands={**row, "marks": scored},
                text_ko=f"{row['label']}({_day(row['starts'])}~{_day(row['ends'])}, "
                f"{hangul(row['pillar'])}{note}): {_marks_text(scored)}",
                source_ref=_rules_ref("MONTH_LUCK"),
                depends=frozenset(depth.pillars(chart)),
                assumptions=(MARK_ASSUMPTION, MONTH_BOUNDARY_ASSUMPTION),
            )
        )
    return drafts


def _samjae_rule(chart: ChartSnapshot, target_year: int) -> list[_Draft]:
    branch = chart.year_pillar[1]
    result = samjae(branch, target_year)
    state = (
        f"삼재에 해당하며 {_SAMJAE_STAGE_KO[result['stage']]}"
        if result["applies"]
        else "삼재에 해당하지 않음"
    )
    return [
        _Draft(
            kind="rule_derived",
            operands={"year": target_year, "year_branch": branch, **result},
            text_ko=f"{_ZODIAC_KO[branch]}띠는 {target_year}년에 {state}",
            source_ref=_rules_ref("SAMJAE"),
            depends=frozenset({"year"}),
            assumptions=(SAMJAE_ASSUMPTION,),
        )
    ]


def month_luck_rule(rows: list[dict[str, Any]]) -> Rule:
    """MONTH_LUCK for the given months (`luck_months` or `rolling_months`)."""
    return lambda chart: _month_luck_drafts(chart, rows)


def year_luck_rule(years: list[int]) -> Rule:
    """YEAR_LUCK for each year."""
    return lambda chart: [d for y in years for d in _year_luck_rule(chart, y)]


def build_yearly_evidence(chart: ChartSnapshot, target_year: int) -> list[Evidence]:
    rules = {
        **{code: rule for code, rule in GENERAL_RULES.items() if code not in _NOT_IN_YEARLY},
        "YEAR_LUCK": year_luck_rule([target_year]),
        "MONTH_LUCK": month_luck_rule(luck_months(target_year)),
        "SAMJAE": lambda c: _samjae_rule(c, target_year),
    }
    return build_evidence(chart, "self", rules, tuple(rules))


def _mark_codes(operands: dict[str, Any]) -> dict[str, str]:
    return {topic: operands["marks"][topic]["mark"] for topic in TOPICS}


def _month_items(catalog: list[Evidence]) -> list[dict[str, Any]]:
    keys = ("index", "year", "month", "label", "starts", "ends", "prelude")
    return [
        {
            **{k: e.operands[k] for k in keys},
            "evidence_id": e.id,
            "marks": _mark_codes(e.operands),
        }
        for e in catalog
        if e.rule_code == "MONTH_LUCK"
    ]


def month_luck_block(catalog: list[Evidence], today: date) -> dict[str, Any]:
    """`assessments.month_luck` of a question: twelve months from today and their years.

    `target_year` is the calendar year of asking ("올해") and `marks` are that year's."""
    years = [
        {"year": e.operands["year"], "marks": _mark_codes(e.operands), "evidence_id": e.id}
        for e in catalog
        if e.rule_code == "YEAR_LUCK"
    ]
    current = next(y for y in years if y["year"] == today.year)
    return {
        "scoring_version": YEAR_LUCK_VERSION,
        "rolling": True,
        "as_of": today.isoformat(),
        "target_year": today.year,
        "evidence_id": current["evidence_id"],
        "marks": current["marks"],
        "years": years,
        "months": [{**m, "current": m["index"] == 0} for m in _month_items(catalog)],
    }


def year_luck_block(catalog: list[Evidence], target_year: int) -> dict[str, Any]:
    """`assessments.year_luck`: the marks of the catalog, which reports are checked against."""
    year = next(e for e in catalog if e.rule_code == "YEAR_LUCK")
    return {
        "scoring_version": YEAR_LUCK_VERSION,
        "target_year": target_year,
        "year_pillar": year.operands["year_pillar"],
        "evidence_id": year.id,
        "marks": _mark_codes(year.operands),
        "months": _month_items(catalog),
    }
