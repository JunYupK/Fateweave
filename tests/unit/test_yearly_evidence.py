"""Yearly (신년운세) evidence: YEAR_LUCK, MONTH_LUCK, SAMJAE and the year_luck block."""

from collections import Counter
from datetime import time

import pytest

from fateweave.domain import rules, yearly
from fateweave.domain.assessments import scoring_versions
from fateweave.domain.calendar import normalize_birth
from fateweave.domain.general import build_general_evidence
from fateweave.domain.glossary import has_hanja
from fateweave.domain.manse import compute_chart
from fateweave.domain.plain import jargon_terms
from fateweave.domain.rules import build_individual_evidence
from fateweave.domain.yearly import (
    CUE_KO,
    TOPICS,
    build_yearly_evidence,
    luck_months,
    mark_ko,
    marks,
    samjae,
    year_luck_block,
)
from fateweave.models.facts import ChartSnapshot, Evidence, PillarAlternative
from fateweave.models.inputs import BirthProfileInput

NEW_RULES = ("YEAR_LUCK", "MONTH_LUCK", "SAMJAE")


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


@pytest.fixture(scope="module")
def zi() -> ChartSnapshot:
    return chart("1990-03-12", time(10, 30), "male")  # 庚午 己卯 丙子 癸巳, synthetic


def by_rule(evidence: list[Evidence], rule: str) -> list[Evidence]:
    return [e for e in evidence if e.rule_code == rule]


@pytest.mark.parametrize(
    ("branch", "stages"),
    [
        ("卯", {2025: "enter", 2026: "stay", 2027: "leave", 2028: None}),
        ("酉", {2027: None, 2031: "enter", 2032: "stay", 2033: "leave"}),
        ("戌", {2028: "enter", 2029: "stay", 2030: "leave"}),
        ("子", {2034: "enter", 2035: "stay", 2036: "leave"}),
    ],
)
def test_samjae(branch, stages):
    for year, stage in stages.items():
        assert samjae(branch, year) == {"applies": stage is not None, "stage": stage}, year


def test_samjae_uses_the_ipchun_year():
    snap = chart("1988-01-20", time(12, 0), "male")  # before 입춘: 丁卯, not 戊辰
    (ev,) = by_rule(build_yearly_evidence(snap, 2027), "SAMJAE")
    assert ev.operands["year_branch"] == "卯" and ev.operands["stage"] == "leave"
    assert "토끼띠" in ev.text_ko and "나가는 해" in ev.text_ko


def test_samjae_not_applicable_says_so(zi):
    (ev,) = by_rule(build_yearly_evidence(zi, 2027), "SAMJAE")
    assert ev.operands["applies"] is False and "해당하지 않음" in ev.text_ko


def test_catalog_contents(zi):
    evidence = build_yearly_evidence(zi, 2027)
    codes = Counter(e.rule_code for e in evidence)
    assert (codes["YEAR_LUCK"], codes["MONTH_LUCK"], codes["SAMJAE"]) == (1, 13, 1)
    assert not set(codes) & {"PALACES", "KINSHIP", "APTITUDE_CUES", "YEAR_TIMING"}
    assert {"TEN_GOD_DISTRIBUTION", "STRENGTH", "LUCK_FLOW", "YEAR_FLOW"} <= set(codes)
    assert [e.operands["index"] for e in by_rule(evidence, "MONTH_LUCK")] == list(range(13))


def test_evidence_holds_the_marks(zi):
    evidence = build_yearly_evidence(zi, 2027)
    (year,) = by_rule(evidence, "YEAR_LUCK")
    assert year.operands["year_pillar"] == "丁未" and year.operands["marks"] == marks(zi, "丁未")
    for row, ev in zip(luck_months(2027), by_rule(evidence, "MONTH_LUCK"), strict=True):
        assert ev.operands == {**row, "marks": marks(zi, row["pillar"])}
        for topic in TOPICS:
            m = ev.operands["marks"][topic]
            assert f"{yearly.TOPIC_KO[topic]} {mark_ko(topic, m['mark'])}" in ev.text_ko
            for cue in [*m["plus"], *m["minus"]]:  # both sides are kept, not only the mark
                assert CUE_KO[cue] in ev.text_ko
    assert "아직 지난해 기운" in by_rule(evidence, "MONTH_LUCK")[0].text_ko


def test_block_matches_evidence(zi):
    evidence = build_yearly_evidence(zi, 2027)
    block = year_luck_block(evidence, 2027)
    (year,) = by_rule(evidence, "YEAR_LUCK")
    assert block["scoring_version"] == "year-luck-v1" and block["target_year"] == 2027
    assert block["evidence_id"] == year.id and block["year_pillar"] == "丁未"
    assert block["marks"] == {k: v["mark"] for k, v in year.operands["marks"].items()}
    assert [m["evidence_id"] for m in block["months"]] == [
        e.id for e in by_rule(evidence, "MONTH_LUCK")
    ]
    june = next(m for m in block["months"] if m["label"] == "6월")
    assert june["marks"] == {
        "money": "caution",
        "work": "neutral",
        "health": "caution",
        "love": "caution",
    }
    assert (june["starts"], june["ends"]) == ("2027-06-06", "2027-07-06")


def test_new_text_is_plain_korean(zi):
    for snap in (zi, chart("1995-08-15", None, "female"), chart("1988-01-20", None, "male")):
        for e in build_yearly_evidence(snap, 2027):
            if e.rule_code in NEW_RULES:
                assert not has_hanja(e.text_ko), e.text_ko
                assert jargon_terms(e.text_ko) == [], e.text_ko
    assert not any(has_hanja(v) for v in CUE_KO.values())


def test_boundary_assumption(zi):
    alt = PillarAlternative(
        year_pillar=zi.year_pillar,
        month_pillar=zi.month_pillar,
        day_pillar="丁丑",
        hour_pillar=zi.hour_pillar,
        reasons=["DAY_BOUNDARY"],
        local_windows=[],
    )
    snap = zi.model_copy(update={"alternatives": [alt], "certainty": "PARTIAL"})
    evidence = build_yearly_evidence(snap, 2027)
    for rule in ("YEAR_LUCK", "MONTH_LUCK"):
        assert rules.BOUNDARY_ASSUMPTION in by_rule(evidence, rule)[0].assumptions
    assert rules.BOUNDARY_ASSUMPTION not in by_rule(evidence, "SAMJAE")[0].assumptions


def test_every_mark_states_it_is_not_a_probability(zi):
    for e in build_yearly_evidence(zi, 2027):
        if e.rule_code in ("YEAR_LUCK", "MONTH_LUCK"):
            assert any("year-luck-v1" in a and "not a probability" in a for a in e.assumptions)


def test_other_catalogs_are_untouched(zi):
    for catalog in (build_general_evidence(zi), build_individual_evidence(zi, "self")):
        assert not {e.rule_code for e in catalog} & set(NEW_RULES)


def test_scoring_version():
    assert scoring_versions("yearly") == {"year_luck": "year-luck-v1"}
    assert scoring_versions("general") == {}
