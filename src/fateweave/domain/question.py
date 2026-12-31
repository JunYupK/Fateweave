"""Question answers (고민 질문 답변): eight topics and the existing evidence each one uses.

No rule is new here. One-person topics pick from the general and yearly rules, and timing topics
see twelve months from the day of asking, so a month that has passed is never offered.
`marry_partner` uses the couple catalog and its assessments.
"""

from __future__ import annotations

from datetime import date
from typing import Any, NamedTuple

from fateweave.domain.assessments import build_couple_assessments, scoring_versions
from fateweave.domain.couple import build_couple_evidence
from fateweave.domain.general import GENERAL_RULES
from fateweave.domain.rules import build_evidence
from fateweave.domain.yearly import TOPICS as MARK_TOPICS
from fateweave.domain.yearly import (
    YEAR_LUCK_VERSION,
    month_luck_block,
    month_luck_rule,
    rolling_months,
    year_luck_rule,
)
from fateweave.models.facts import ChartSnapshot, Evidence

COUPLE_YEARS = 10  # window of the common favorable years, as in a couple report
SHARED_RULES = (
    "PILLARS",
    "ELEMENTS",
    "STRENGTH",
    "YONGSIN",
    "JOHU",
    "TEN_GOD_DISTRIBUTION",
    "LUCK_FLOW",
)
_MONTHS = ("YEAR_FLOW", "YEAR_LUCK", "MONTH_LUCK")
_WORK = ("APTITUDE_CUES", "GYEOKGUK", "SPECIAL_STRUCTURE", "SINSAL")
_COUPLE_EACH = ("PILLARS", "ELEMENTS", "STRENGTH", "SPOUSE_STAR", "SPOUSE_PALACE")


class Topic(NamedTuple):
    people: int
    mark_topics: tuple[str, ...]  # topics of the monthly marks the question is about
    rules: tuple[str, ...]  # besides SHARED_RULES
    citations: tuple[tuple[str, ...], ...]  # each group needs a claim citing one of its rules
    hint: str


TOPICS: dict[str, Topic] = {
    "job_change": Topic(
        1,
        ("work",),
        (*_WORK, *_MONTHS),
        (("MONTH_LUCK",),),
        "이직·퇴사·승진·부서 이동. 일 표시가 기회인 달과 주의할 달, 맞는 일하는 방식을 함께 본다.",
    ),
    "work_style": Topic(
        1,
        (),
        _WORK,
        (("APTITUDE_CUES",),),
        "조직에서 일하기와 내 일을 하기. 어느 쪽이든 힘이 나는 조건과 지치는 조건을 나눠 쓴다.",
    ),
    "money_timing": Topic(
        1,
        ("money",),
        _MONTHS,
        (("MONTH_LUCK",),),
        "돈이 들어오기 쉬운 때와 새기 쉬운 때. 투자 상품이나 사고파는 시점은 말하지 않는다.",
    ),
    "money_habit": Topic(
        1,
        (),
        ("TEN_GODS", "HIDDEN_STEMS", "BRANCH_RELATIONS", "STEM_RELATIONS"),
        (("TEN_GOD_DISTRIBUTION",),),
        "돈을 버는 방식과 새는 방식. 성격 탓으로 몰지 말고 바꿀 수 있는 습관으로 잇는다.",
    ),
    "love_outlook": Topic(
        1,
        ("love",),
        ("SPOUSE_STAR", "SPOUSE_PALACE", "SINSAL", *_MONTHS),
        (("MONTH_LUCK",),),
        "내 연애 흐름만 본다. 특정한 사람의 마음이나 재회 여부는 말하지 않는다.",
    ),
    "marry_partner": Topic(
        2,
        (),
        (),
        (("COMPAT_SCORE",),),
        "궁합 지수와 네 영역으로 잘 맞는 점과 맞춰 갈 점을 쓴다. 결혼하라거나 하지 말라고 하지 "
        "않는다.",
    ),
    "relation_conflict": Topic(
        1,
        (),
        ("PALACES", "KINSHIP", "BRANCH_RELATIONS", "STEM_RELATIONS"),
        (("PALACES", "KINSHIP"),),
        "묻는 사람의 명식만 본다. 상대의 성격이나 잘못을 판단하지 않고 내가 바꿀 수 있는 것을 "
        "쓴다.",
    ),
    "slump": Topic(
        1,
        MARK_TOPICS,
        _MONTHS,
        (("LUCK_FLOW",), ("MONTH_LUCK",)),
        "지금의 10년 운과 이번 달 표시로 무엇이 버거운지 보고, 숨통이 트이는 달과 지금 할 일을 "
        "쓴다.",
    ),
}


def _one_person(
    topic: Topic, chart: ChartSnapshot, today: date
) -> tuple[list[Evidence], dict[str, Any], dict[str, str]]:
    wanted = {*SHARED_RULES, *topic.rules}
    rules = {code: rule for code, rule in GENERAL_RULES.items() if code in wanted}
    if not topic.mark_topics:
        return build_evidence(chart, "self", rules, tuple(rules)), {}, {}
    rows = rolling_months(today)
    # Each month belongs to the year that began at its 입춘; the year of asking is always there.
    years = sorted({today.year, *(r["year"] - (r["month"] == 1) for r in rows)})
    rules |= {"YEAR_LUCK": year_luck_rule(years), "MONTH_LUCK": month_luck_rule(rows)}
    catalog = build_evidence(chart, "self", rules, tuple(rules))
    return (
        catalog,
        {"month_luck": month_luck_block(catalog, today)},
        {"year_luck": YEAR_LUCK_VERSION},
    )


def build_question(
    topic: str, charts: list[ChartSnapshot], today: date
) -> tuple[list[Evidence], dict[str, Any], dict[str, str]]:
    """(evidence catalog, assessments, scoring versions) for a question of `topic`."""
    spec = TOPICS[topic]
    if spec.people == 1:
        (chart,) = charts
        return _one_person(spec, chart, today)
    a, b = charts
    catalog = build_couple_evidence(a, b, today.year, years=COUPLE_YEARS)
    assessments, scored = build_couple_assessments(a, b, catalog, today.year, COUPLE_YEARS)
    kept = [
        e for e in [*catalog, *scored] if e.rule_code in _COUPLE_EACH or e.id.startswith("E-AB-")
    ]
    return kept, assessments, scoring_versions("couple")
