"""A yearly report must agree with the server's month marks (MONTH_MARK_MISMATCH)."""

from datetime import time
from functools import lru_cache
from uuid import uuid4

import pytest

from fateweave.domain.calendar import normalize_birth
from fateweave.domain.guide import SECTIONS, writing_guide
from fateweave.domain.manse import compute_chart
from fateweave.domain.month_marks import mentioned_months
from fateweave.domain.validation import validate_report
from fateweave.domain.yearly import build_yearly_evidence, year_luck_block
from fateweave.models.facts import PreparedAnalysis
from fateweave.models.inputs import BirthProfileInput
from fateweave.models.reports import Claim, ReportDraft

FILLER = "가나다라 마바사. "
DISCLAIMER = "의학적 진단이 아니며 몸에 이상이 있으면 의료진과 상담하세요."
MONTHS = "\n".join(
    f"{m}: 차분히 보낸다." for m in [*(f"{i}월" for i in range(1, 13)), "다음 해 1월"]
)
CITED = ("YEAR_LUCK", "MONTH_LUCK", "TEN_GOD_DISTRIBUTION")
MISMATCH = "MONTH_MARK_MISMATCH"
# 2027 marks of this chart (money, work, health, love; g/n/c), pinned in test_yearly_marks.py:
#   year ccnc · 1월 gcng · 2월 ngnn · 3월 ngnn · 4월 nnnn · 5월 cnnn · 6월 cncc · 7월 ccnc
#   8월 gnng · 9월 gcnn · 10월 gnnn · 11월 gnng · 12월 nnnn · 다음 해 1월 nnnn


@lru_cache
def run() -> PreparedAnalysis:
    birth = normalize_birth(
        BirthProfileInput(
            birth_date="1990-03-12",
            calendar="solar",
            birth_time=time(10, 30),
            gender_for_daewoon="male",
        )
    )
    snap = compute_chart(birth, sewoon_start_year=2027, sewoon_years=1)
    catalog = build_yearly_evidence(snap, 2027)
    return PreparedAnalysis(
        analysis_id=uuid4(),
        mode="yearly",
        facts={"self": snap},
        evidence_catalog=catalog,
        missing_data=[],
        policy_version="manse-v2",
        rule_version="rules-v6",
        horizon_years=1,
        start_year=2027,
        writing_guide=writing_guide("yearly"),
        assessments={"year_luck": year_luck_block(catalog, 2027)},
    )


def block() -> dict:
    return run().assessments["year_luck"]


def first(rule: str):
    return next(e for e in run().evidence_catalog if e.rule_code == rule)


def check(drop_rule: str | None = None, caveats: list[str] | None = None, **extra: str):
    """Codes for the valid draft with `extra` text added to the named sections.

    `<section>=...` replaces a section; `<section>_extra=...` is put before its filler."""
    secs = {s.key: FILLER * (s.min_chars // 9 + 1) for s in SECTIONS["yearly"]}
    secs["year_health"] = f"{DISCLAIMER} " + secs["year_health"]
    secs["monthly"] = MONTHS + "\n\n" + secs["monthly"]
    for key, text in extra.items():
        if key.endswith("_extra"):
            secs[key.removesuffix("_extra")] = f"{text}\n\n{secs[key.removesuffix('_extra')]}"
        else:
            secs[key] = text
    pillar = first("PILLARS")
    claims = [
        Claim(kind="interpretation", rule_code=r, evidence_ids=[first(r).id], statement="해석")
        for r in CITED
        if r != drop_rule
    ]
    claims.append(
        Claim(
            kind="computed",
            rule_code="PILLARS",
            evidence_ids=[pillar.id],
            computed_values={"pillar": pillar.operands["pillar"]},
            statement="기둥",
        )
    )
    draft = ReportDraft(
        report_type="yearly",
        sections=secs,
        claims=claims,
        caveats=["전통 해석이다."] if caveats is None else caveats,
        generated_by="claude",
        prompt_version="p1",
    )
    return [e.code for e in validate_report(draft, run()).errors]


def test_valid_yearly_draft_passes():
    assert check() == []


# ---- which months a text names ------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1월과 다음 해 1월, 2028년 1월", [0, 12, 12]),
        ("2027년 3월", [2]),
        ("5~7월", [4, 5, 6]),
        ("5월~7월, 9월", [4, 5, 6, 8]),
        ("11월~다음 해 1월", [10, 11, 12]),
        ("3개월 동안, 음력 5월, 6월생, 2026년 5월, 13월", []),
        ("2월 4일 입춘", []),
        ("5월보다 나은 8월", [7]),
    ],
)
def test_mentioned_months(text, expected):
    assert mentioned_months(text, block()) == expected


# ---- contradictions are rejected ----------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {"monthly_extra": "6월은 재물 기회인 달이다."},
        {"monthly_extra": "8월: 재물 주의, 일 보통."},
        {"monthly_extra": "6월은 숨을 고르는 달이다. 재물 기회, 건강 주의."},
        {"monthly_extra": "### 6월\n재물 기회 · 건강 주의"},
        {"monthly_extra": "**6월 (6월 6일~7월 6일)**\n- 재물: 기회\n- 건강: 주의"},
        {"monthly_extra": "| 9월 | 주의 | 주의 | 보통 | 보통 |"},
        {"monthly_extra": "| 9월 | 9/8~10/7 | **주의** | 주의 | 보통 | 보통 |"},
        {"money_extra": "기회인 달은 6월이다."},
        {"money_extra": "주의할 달은 8월이다."},
        {"money_extra": "기회인 달은 8월과 9월, 주의할 달은 10월이다."},
        {"money_extra": "8월은 주의할 달이고 6월은 기회인 달이다."},
        {"money_extra": "기회인 달은 5~7월이다."},
        {"work_extra": "일에서 기회인 달은 9월이다."},
        {"year_health_extra": "안정인 달은 3월이다."},
        {"love_extra": "조심할 달은 8월이다."},
        {"year_summary_extra": "올해는 재물 기회, 일 주의, 건강 보통, 연애 주의인 해다."},
        {"year_theme_extra": "2027년은 재물 기회인 해다."},
    ],
)
def test_contradictions_are_rejected(extra):
    assert check(**extra) == [MISMATCH]


# ---- correct reports are not ---------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {"monthly_extra": "8월: 재물 기회, 일 보통."},
        {"monthly_extra": "8월은 재물 기회지만 건강은 보통이다."},
        {"monthly_extra": "### 6월\n재물 주의 · 일 보통 · 건강 주의 · 연애 주의"},
        {"monthly_extra": "### 6월\n재물 주의\n\n### 정리\n재물 기회인 때를 기다린다."},
        {"monthly_extra": "| 달 | 재물 | 일 | 건강 | 연애 |\n|---|---|---|---|---|"},
        {"monthly_extra": "| 9월 | 기회 | 주의 | 보통 | 보통 |"},
        {"monthly_extra": "2월(2월 4일~3월 5일): 일 기회."},
        {"monthly_extra": "6월은 연애 기회가 적은 달이다."},
        {"monthly_extra": "4월에는 재물 기회를 엿보며 준비한다."},
        {"monthly_extra": "8월은 6월보다 재물 기회가 뚜렷하다."},
        {"monthly_extra": "1월은 재물 기회, 다음 해 1월은 재물 보통이다."},
        {"money_extra": "기회인 달은 8~11월이다."},
        {"money_extra": "기회인 달은 1월, 8월, 9월, 10월, 11월이고 주의할 달은 5월, 6월, 7월이다."},
        {"money_extra": "8월은 기회인 달이고 6월은 주의할 달이다."},
        {"money_extra": "6월은 기회인 달이 아니다."},
        {"money_extra": "5월보다 좋은 달은 8월이다."},
        {"money_extra": "건강은 6월이 주의할 달이니 무리한 일정은 피한다."},
        {"year_health_extra": "올해 건강은 두드러진 달이 없다."},
        {"year_health_extra": "안정인 달은 따로 없고 주의할 달은 6월이다."},
        {"year_summary_extra": "올해는 재물 주의, 일 주의, 건강 보통, 연애 주의다."},
        {"year_theme_extra": "2026년은 재물 기회인 해였다."},
        {"year_summary_extra": "지난해는 재물 기회, 올해는 숨을 고르는 해다."},
        {"love_extra": "생일 기회에 만난 사람과 3개월을 보낸다."},
    ],
)
def test_correct_text_passes(extra):
    assert check(**extra) == []


def test_message_names_the_server_mark():
    draft_errors = check(monthly_extra="6월은 재물 기회인 달이다.")
    assert draft_errors == [MISMATCH]
    from fateweave.domain.month_marks import mismatches

    ((path, message),) = mismatches([("sections.monthly", "6월은 재물 기회인 달이다.")], block())
    assert path == "sections.monthly"
    assert "6월" in message and "재물" in message and "주의" in message


def test_claim_statements_are_checked_too():
    from fateweave.domain.month_marks import mismatches

    assert mismatches([("claims.0.statement", "6월 재물 기회")], block())


# ---- the other yearly rules ------------------------------------------------------------------


def test_months_missing():
    without = MONTHS.replace("11월: 차분히 보낸다.\n", "") + "\n\n" + FILLER * 150
    assert check(monthly=without) == ["MONTHS_MISSING"]
    no_last = MONTHS.replace("다음 해 1월", "1월") + "\n\n" + FILLER * 150
    assert check(monthly=no_last) == ["MONTHS_MISSING"]


@pytest.mark.parametrize("rule", ["YEAR_LUCK", "TEN_GOD_DISTRIBUTION"])
def test_required_citations(rule):
    assert check(drop_rule=rule) == ["UNSUPPORTED_CLAIM"]


def test_month_luck_citation_is_required_once():
    assert check(drop_rule="MONTH_LUCK") == ["UNSUPPORTED_CLAIM"]


def test_caveats_and_health():
    assert check(caveats=[" "]) == ["MISSING_CAVEATS"]
    assert check(year_health=FILLER * 50) == ["HEALTH_DISCLAIMER_MISSING"]
    assert check(year_health_extra="6월에는 고혈압을 조심한다.") == ["HEALTH_MEDICAL_CLAIM"]


def test_last_december_is_not_read_as_this_one():
    """"지난 12월" in a yearly report is usually the year before (as before questions existed)."""
    assert check(money_extra="지난 12월은 재물 기회다. 그 여유가 1월까지 이어진다.") == []
    assert check(monthly_extra="지난 12월 이야기다. 재물 기회였다. 재물 기회다.") == []
    assert mentioned_months("지난 5월", block()) == [4]  # MONTHS_MISSING counts it as before
