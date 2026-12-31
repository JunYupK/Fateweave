"""Answers to questions: the guide, realistic answers, and what is rejected."""

import hashlib
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

import pytest
from question_charts import pair_charts, zi_chart

from fateweave.domain.guide import SECTIONS, writing_guide
from fateweave.domain.month_marks import mentioned_months, mismatches
from fateweave.domain.question import TOPICS, build_question
from fateweave.domain.validation import validate_report
from fateweave.models.facts import Inquiry, PreparedAnalysis
from fateweave.models.reports import Claim, ReportDraft

TODAY = date(2026, 12, 31)
MISMATCH = "MONTH_MARK_MISMATCH"
ANSWERS = json.loads(
    (Path(__file__).parent / "data" / "question_answers.json").read_text(encoding="utf-8")
)
SENTENCES = json.loads(  # [topic, day of asking, text]
    (Path(__file__).parent / "data" / "question_sentences.json").read_text(encoding="utf-8")
)
SECTION_KEYS = ("answer", "reasons", "counterpoints", "self_check")


@lru_cache
def run(topic: str, today: date = TODAY) -> PreparedAnalysis:
    charts = pair_charts() if TOPICS[topic].people == 2 else [zi_chart()]
    catalog, assessments, versions = build_question(topic, charts, today)
    return PreparedAnalysis(
        analysis_id=uuid4(),
        mode="question",
        facts=dict(zip(("A", "B") if len(charts) == 2 else ("self",), charts, strict=True)),
        evidence_catalog=catalog,
        missing_data=[],
        policy_version="manse-v2",
        rule_version="rules-v6",
        horizon_years=1,
        start_year=today.year,
        writing_guide=writing_guide("question", topic),
        assessments=assessments,
        scoring_versions=versions,
        inquiry=Inquiry(topic=topic, question=ANSWERS[topic]["question"], source_report_id=None),
    )


def check(
    topic: str,
    drop_citations: bool = False,
    caveats: tuple[str, ...] = ("태어난 시각을 그대로 믿고 본 전통 해석이다.",),
    **changes: str,
) -> list[str]:
    """Codes for the realistic answer; `<section>=` replaces, `<section>_extra=` appends."""
    r = run(topic)
    secs = {k: ANSWERS[topic][k] for k in SECTION_KEYS}
    for key, text in changes.items():
        base = key.removesuffix("_extra")
        secs[base] = f"{secs[base]}\n\n{text}" if key.endswith("_extra") else text
    pillar = next(e for e in r.evidence_catalog if e.rule_code == "PILLARS")
    claims = [
        Claim(
            kind="computed",
            rule_code="PILLARS",
            evidence_ids=[pillar.id],
            computed_values={"pillar": pillar.operands["pillar"]},
            statement="기둥",
        )
    ]
    for group in () if drop_citations else TOPICS[topic].citations:
        e = next(e for e in r.evidence_catalog if e.rule_code in group)
        scored = e.rule_code == "COMPAT_SCORE"
        claims.append(
            Claim(
                kind="computed" if scored else "interpretation",
                rule_code=e.rule_code,
                evidence_ids=[e.id],
                computed_values={"score": e.operands["score"]} if scored else None,
                statement="해석",
            )
        )
    draft = ReportDraft(
        report_type="question",
        sections=secs,
        claims=claims,
        caveats=list(caveats),
        generated_by="claude",
        prompt_version="p1",
    )
    return [e.code for e in validate_report(draft, r).errors]


@pytest.mark.parametrize("topic", TOPICS)
def test_realistic_answers_pass(topic):
    assert check(topic) == []


# ---- the guide ----------------------------------------------------------------------------


def test_sections_and_lengths():
    got = [(s.key, s.title, s.min_chars, s.target_chars) for s in SECTIONS["question"]]
    assert got == [
        ("answer", "한 줄 답", 40, 150),
        ("reasons", "이유", 300, 600),
        ("counterpoints", "반대로 볼 점", 150, 300),
        ("self_check", "스스로 확인할 것", 50, 200),
    ]


def test_guide_names_the_topic():
    guide = writing_guide("question", "slump")
    assert guide["topic"] == "slump" and guide["topic_hint"] == TOPICS["slump"].hint
    assert guide["required_citations"] == [["LUCK_FLOW"], ["MONTH_LUCK"]]
    assert "required_timing_rule" not in guide and "required_score_rule" not in guide
    assert writing_guide("question", "marry_partner")["required_score_rule"] == "COMPAT_SCORE"
    with pytest.raises(ValueError):
        writing_guide("question")


def test_other_guides_are_unchanged():
    """Digests taken before the question guide was added."""
    digests = {
        "individual": "2f231546a05f48ca07a5dcb054bccba401a11e7216c4625a81a600f0b1662f74",
        "couple": "cb79227b32adebe3aaf8a33e2334de90bb897d628621acafaaf15aecbae695d4",
        "general": "08e3a2d1206f80270f1e77497580cb0da073a1e6f86e6dca73fa4d23d43b048c",
        "yearly": "22353d6b39d180afaa4f94012c4f3cb7cd1e17ebfabe5de02240a7e394505f1b",
    }
    for mode, digest in digests.items():
        text = json.dumps(writing_guide(mode), ensure_ascii=False, sort_keys=True)
        assert hashlib.sha256(text.encode()).hexdigest() == digest, mode


# ---- months in a rolling window -------------------------------------------------------------


def months(topic: str, today: date) -> dict:
    return run(topic, today).assessments["month_luck"]


@pytest.mark.parametrize(
    ("today", "text", "expected"),
    [
        # asked on 2026-08-15: 2026-08 (0) … 2027-07 (11)
        (date(2026, 8, 15), "3월, 2027년 3월, 올해 9월, 다음 해 1월, 내년 2월", [7, 7, 1, 5, 6]),
        (date(2026, 8, 15), "올해 3월, 지난 2월, 지난 2월과 3월, 2027년 9월", []),
        (date(2026, 8, 15), "11월부터 2월까지", [3, 4, 5, 6]),
        (date(2026, 8, 15), "6월부터 9월까지", []),  # runs out of the window
        # asked on 2026-12-31: 2026-12 (0) … 2027-11 (11)
        (TODAY, "12월과 1월, 8월부터 11월까지", [0, 1, 8, 9, 10, 11]),
        (TODAY, "2026년 12월과 1월", [0, 1]),
        (TODAY, "2027년 10월과 12월", [10]),  # December 2027 is not in the window
        (TODAY, "10월부터 12월까지", []),
        # asked on 2027-01-03, before 소한: 2026-12 (0) is still the current month
        (date(2027, 1, 3), "12월, 작년 12월, 올해 1월, 올해 12월", [0, 0, 1]),
    ],
)
def test_months_resolve_in_a_rolling_window(today, text, expected):
    assert mentioned_months(text, months("job_change", today)) == expected


@pytest.mark.parametrize("text", ["기회인 달은 2월과 3월이다.", "주의할 달은 1월, 7월, 9월이다."])
def test_topic_months_that_agree(text):
    assert check("job_change", reasons_extra=text) == []


@pytest.mark.parametrize(
    ("topic", "text"),
    [
        ("job_change", "기회인 달은 7월이다."),
        ("job_change", "1월은 기회인 달이다."),
        ("job_change", "2월은 주의할 달이다."),
        ("job_change", "2027년은 일 기회인 해다."),
        ("money_timing", "기회인 달은 5월이다."),
        ("love_outlook", "주의할 달은 8월이다."),
        ("slump", "2월은 일 주의다."),
        ("slump", "이번 달은 재물이 주의다."),
        ("slump", "올해는 재물 기회다."),
    ],
)
def test_month_mark_contradictions(topic, text):
    assert check(topic, reasons_extra=text) == [MISMATCH]


@pytest.mark.parametrize(
    "text",
    [
        "올해는 일 보통이다.",  # 2026
        "2027년은 일 주의인 해다.",
        "2028년은 일 기회인 해일 수 있다.",  # unknown to the server: not read
        "한 해는 일 보통이다.",  # which year is unclear: not read
        "지난 7월은 기회인 달이었다.",  # past: not read
        "재물이 기회인 달은 1월이다.",  # another topic, named, and right
    ],
)
def test_year_and_past_talk_is_read_with_care(text):
    assert check("job_change", reasons_extra=text) == []


def _mismatches(topic: str, day: str, text: str) -> list:
    marks = TOPICS[topic].mark_topics
    default = marks[0] if len(marks) == 1 else None
    return mismatches([("sections.reasons", text)], months(topic, date.fromisoformat(day)), default)


@pytest.mark.parametrize("sentence", SENTENCES["agree"], ids=lambda s: s[2][:30])
def test_sentences_that_agree_pass(sentence):
    assert _mismatches(*sentence) == []


@pytest.mark.parametrize("sentence", SENTENCES["contradict"], ids=lambda s: s[2][:30])
def test_sentences_that_contradict_are_caught(sentence):
    assert _mismatches(*sentence)


def test_slump_needs_a_topic_for_its_months():
    assert mismatches([("sections.reasons", "기회인 달은 7월이다.")], months("slump", TODAY)) == []


# ---- the other rules ------------------------------------------------------------------------


def test_marry_partner_uses_the_couple_checks():
    assert check("marry_partner", reasons_extra="궁합 지수는 90점이다.") == ["SCORE_MISMATCH"]
    assert check("marry_partner", reasons_extra="두 사람의 공통 유리 시기는 2031년이다.") == [
        "TIMING_NOT_CANDIDATE"
    ]


@pytest.mark.parametrize("word", ["무조건", "틀림없이", "100%", "100 %"])
def test_verdict_words_in_the_answer(word):
    text = f"{word} 옮기는 편이 좋아 보이는 흐름이다. 다만 시기는 고르는 편이 낫다고 본다."
    assert "VERDICT_STATED" in check("job_change", answer=text)


@pytest.mark.parametrize(
    "text",
    [
        "무조건 참을 필요는 없다.",
        "무조건 옮겨야 한다고 보기는 어렵다.",
        "무조건 버티기보다 2월과 3월을 겨냥해 준비하는 편이 낫다.",
        "100% 옳은 선택은 없다.",
    ],
)
def test_denied_verdict_words_pass(text):
    assert (
        check("job_change", answer=f"{text} 시기를 고르고 조건을 확인하는 쪽이 나아 보인다.") == []
    )


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("6월은 우울증 치료를 미루지 않는 편이 낫다.", ["HEALTH_MEDICAL_CLAIM"]),
        ("6월에 수술을 받는 편이 좋다.", ["HEALTH_MEDICAL_CLAIM"]),
        ("우울증이 걱정되면 의료진과 상담하는 것이 먼저다.", []),
    ],
)
def test_slump_gives_no_medical_advice(text, codes):
    assert check("slump", counterpoints_extra=text) == codes


def test_denied_verdict_words_and_other_sections_pass():
    denied = "무조건 옮기라는 뜻은 아니다. 다만 2월과 3월을 겨냥해 준비하는 편이 나아 보인다."
    assert check("job_change", answer=denied) == []
    assert check("job_change", counterpoints_extra="무조건 옮겨야 하는 때다.") == []


@pytest.mark.parametrize("topic", TOPICS)
def test_missing_citation(topic):
    codes = check(topic, drop_citations=True)
    assert codes == ["UNSUPPORTED_CLAIM"] * len(TOPICS[topic].citations)


def test_missing_caveats_and_short_sections():
    assert check("work_style", caveats=("",)) == ["MISSING_CAVEATS"]
    assert check("work_style", reasons="짧다.") == ["SECTION_TOO_SHORT"]
