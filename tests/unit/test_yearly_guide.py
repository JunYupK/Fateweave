"""The yearly (신년운세) sections and writing guide."""

from fateweave.domain.guide import SECTIONS, YEARLY_REQUIRED_CITATIONS, writing_guide


def test_sections_and_lengths():
    assert [(s.key, s.min_chars, s.target_chars) for s in SECTIONS["yearly"]] == [
        ("year_summary", 400, 800),
        ("year_theme", 600, 1200),
        ("money", 1000, 1800),
        ("work", 700, 1300),
        ("year_health", 400, 800),
        ("love", 600, 1200),
        ("monthly", 1300, 2500),
    ]
    assert writing_guide("yearly")["minimum_total_chars"] == 5000


def test_guide_rules():
    g = writing_guide("yearly")
    assert g["required_timing_rule"] == "MONTH_LUCK" and "plain_terms" in g
    assert g["required_citations"] == [list(x) for x in YEARLY_REQUIRED_CITATIONS]
    rules = " ".join(g["style_rules"])
    for needle in (
        "MONTH_MARK_MISMATCH",
        "MONTHS_MISSING",
        "기회인 달",
        "주의할 달",
        "두드러진 달이 없다",
        "다음 해 1월",
        "삼재",
        "투자",
        "진단이 아니",
        "MISSING_CAVEATS",
        "결혼 리포트",
    ):
        assert needle in rules, needle
    assert "limitations" not in rules and "결혼 시기는 연도와 월" not in rules


def test_other_guides_do_not_mention_the_month_marks():
    for mode in ("individual", "couple", "general"):
        assert "MONTH_MARK_MISMATCH" not in " ".join(writing_guide(mode)["style_rules"])
