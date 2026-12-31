"""Question topics: the rolling twelve months and the evidence each topic gets."""

from datetime import date, time, timedelta
from itertools import pairwise
from typing import get_args

import pytest

from fateweave.domain.calendar import normalize_birth
from fateweave.domain.manse import compute_chart
from fateweave.domain.question import SHARED_RULES, TOPICS, build_question
from fateweave.domain.rules import evidence_digest
from fateweave.domain.yearly import TOPICS as MARK_TOPICS
from fateweave.domain.yearly import build_yearly_evidence, rolling_months
from fateweave.models.facts import ChartSnapshot
from fateweave.models.inputs import BirthProfileInput, TopicKey

TODAY = date(2026, 12, 31)
ONE_PERSON = [k for k, t in TOPICS.items() if t.people == 1]
TIMED = ("job_change", "money_timing", "love_outlook", "slump")


def chart(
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


@pytest.fixture(scope="module")
def zi() -> ChartSnapshot:
    return chart("1990-03-12", time(10, 30), "male")


@pytest.fixture(scope="module")
def pair() -> list[ChartSnapshot]:
    return [
        chart("1990-03-10", time(10, 30), "male", years=10),
        chart("1990-03-19", time(10, 30), "female", years=10),
    ]


@pytest.mark.parametrize(
    ("today", "first", "last"),
    [
        (date(2026, 12, 31), (2026, 12), (2027, 11)),
        (date(2027, 1, 3), (2026, 12), (2027, 11)),  # before 소한: still last December
        (date(2027, 1, 5), (2027, 1), (2027, 12)),
        (date(2027, 2, 4), (2027, 2), (2028, 1)),
        (date(2026, 8, 15), (2026, 8), (2027, 7)),
    ],
)
def test_rolling_months(today, first, last):
    rows = rolling_months(today)
    assert [r["index"] for r in rows] == list(range(12))
    assert ((rows[0]["year"], rows[0]["month"]), (rows[-1]["year"], rows[-1]["month"])) == (
        first,
        last,
    )
    assert rows[0]["starts"] <= today.isoformat() <= rows[0]["ends"]
    assert len({r["month"] for r in rows}) == 12 and not any(r["prelude"] for r in rows)
    assert rows[0]["label"] == f"{first[0]}년 {first[1]}월"
    for a, b in pairwise(rows):
        assert date.fromisoformat(a["ends"]) + timedelta(days=1) == date.fromisoformat(b["starts"])


def test_rolling_marks_equal_the_yearly_report(zi):
    _, assessments, versions = build_question("money_timing", [zi], TODAY)
    block = assessments["month_luck"]
    codes = ["".join(m["marks"][t][0] for t in MARK_TOPICS) for m in block["months"]]
    assert codes == "gnnn gcng ngnn ngnn nnnn cnnn cncc ccnc gnng gcnn gnnn gnng".split()
    assert [m["current"] for m in block["months"]] == [True] + [False] * 11
    assert versions == {"year_luck": "year-luck-v1"}


def test_block_years(zi):
    catalog, assessments, _ = build_question("slump", [zi], TODAY)
    block = assessments["month_luck"]
    assert block["rolling"] is True and block["as_of"] == "2026-12-31"
    assert block["target_year"] == 2026
    assert block["marks"] == {
        "money": "caution",
        "work": "neutral",
        "health": "caution",
        "love": "caution",
    }
    assert [y["year"] for y in block["years"]] == [2026, 2027]
    ids = {e.id for e in catalog}
    assert {y["evidence_id"] for y in block["years"]} <= ids
    assert {m["evidence_id"] for m in block["months"]} <= ids
    assert block["years"][0]["evidence_id"] == block["evidence_id"]


def test_topic_keys_match_the_input_type():
    assert tuple(TOPICS) == get_args(TopicKey) and len(TOPICS) == 8


@pytest.mark.parametrize("topic", ONE_PERSON)
def test_topic_catalogs(zi, topic):
    catalog, _, _ = build_question(topic, [zi], TODAY)
    codes = {e.rule_code for e in catalog}
    expected = {*SHARED_RULES, *TOPICS[topic].rules}
    assert codes <= expected
    assert expected - codes <= {"STEM_RELATIONS"}  # this chart has no stem relation
    for group in TOPICS[topic].citations:
        assert codes & set(group), group
    assert not codes & {"YEAR_TIMING", "MONTH_TIMING", "LIFE_TIMING", "DAEWOON_FLOW", "SAMJAE"}
    assert len({e.id for e in catalog}) == len(catalog)


def test_only_timing_topics_have_marks(zi):
    for topic in ONE_PERSON:
        _, assessments, versions = build_question(topic, [zi], TODAY)
        timed = topic in TIMED
        assert bool(TOPICS[topic].mark_topics) is timed
        assert ("month_luck" in assessments) is timed and bool(versions) is timed


def test_marry_partner(pair):
    catalog, assessments, versions = build_question("marry_partner", pair, TODAY)
    codes = {e.rule_code for e in catalog}
    assert {"COMPAT_SCORE", "COMPAT_COMPONENT", "COUPLE_TIMING_OVERLAP", "STRENGTH"} <= codes
    assert not codes & {"YEAR_TIMING", "MONTH_TIMING", "SINSAL"}
    assert {"compatibility", "timing_overlap", "life_overlap"} == set(assessments)
    assert versions == {"compat_score": "compat-score-v1", "timing_score": "timing-score-v1"}
    assert {e.id.split("-")[1] for e in catalog} == {"A", "B", "AB"}
    ids = {e.id for e in catalog}  # everything the assessments point at is there
    assert {
        i for c in assessments["timing_overlap"]["candidates"] for i in c["evidence_ids"]
    } <= ids


def test_unknown_hour_works_for_every_topic(pair):
    solo = chart("1995-08-15", None, "female")
    for topic, spec in TOPICS.items():
        charts = [solo] if spec.people == 1 else [pair[0], chart("1995-08-15", None, "female")]
        assert build_question(topic, charts, date(2027, 2, 4))[0]


def test_yearly_catalog_is_unchanged():
    """Digests taken before month and year rules were shared with the question topics."""
    z = chart("1990-03-12", time(10, 30), "male", 2027, 1)
    n = chart("1995-08-15", None, "female", 2027, 1)
    assert evidence_digest(build_yearly_evidence(z, 2027)) == (
        "747c81da8c2dda81823ad514ebc75b2bc012c2c1d5b77b1f28aada458ac058a0"
    )
    assert evidence_digest(build_yearly_evidence(n, 2028)) == (
        "14dbad7f8f76f79f1078e8da7d61a3c8f008a53da4766ac5e46f02ecf0975de5"
    )
