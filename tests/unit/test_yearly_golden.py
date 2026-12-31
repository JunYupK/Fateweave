"""A report written the way Claude writes one passes every check (no false rejections)."""

import json
import re
from pathlib import Path
from time import perf_counter

import pytest
from test_yearly_validation import CITED, block, check, run

from fateweave.domain.guide import SECTIONS
from fateweave.domain.month_marks import mentioned_months, mismatches, missing_months

TEXT = (Path(__file__).parent / "data" / "yearly_golden.md").read_text(encoding="utf-8")


def golden() -> dict[str, str]:
    parts = re.split(r"^## (\w+)\n", TEXT, flags=re.MULTILINE)[1:]
    return {key: body.strip() for key, body in zip(parts[::2], parts[1::2], strict=True)}


def test_golden_report_passes():
    sections = golden()
    assert list(sections) == [s.key for s in SECTIONS["yearly"]]
    assert mismatches([(f"sections.{k}", v) for k, v in sections.items()], block()) == []
    assert check(**sections) == [], CITED


def test_flipping_any_monthly_mark_is_caught():
    """Every direct mark in the monthly section is really read: flipping one is rejected."""
    monthly = golden()["monthly"]
    flip = {"기회": "주의", "주의": "기회", "보통": "주의"}
    marks = list(re.finditer(r"(?:재물|일|건강|연애)(?:은|는)? (기회|주의|보통)", monthly))
    assert len(marks) >= 20
    for m in marks:
        changed = monthly[: m.start(1)] + flip[m[1]] + monthly[m.end(1) :]
        assert mismatches([("sections.monthly", changed)], block()), m[0]


def test_golden_names_every_month():
    assert set(mentioned_months(golden()["monthly"], run().assessments["year_luck"])) == set(
        range(13)
    )


# ---- sentences an author might write (tests/unit/data/yearly_sentences.json) --------------------

SENTENCES = json.loads(
    (Path(__file__).parent / "data" / "yearly_sentences.json").read_text(encoding="utf-8")
)


def _path(section: str) -> str:
    return section if "." in section else f"sections.{section}"


@pytest.mark.parametrize(("section", "text"), SENTENCES["agree"])
def test_sentences_that_agree_pass(section, text):
    assert mismatches([(_path(section), text)], block()) == []


@pytest.mark.parametrize(("section", "text"), SENTENCES["contradict"])
def test_sentences_that_contradict_are_caught(section, text):
    assert mismatches([(_path(section), text)], block())


def test_long_input_is_read_quickly():
    text = "재물·" * 9000 + "1월, " * 9000 + "5·" * 9000
    started = perf_counter()
    mismatches([("sections.monthly", text)], block())
    missing_months(text, block())
    assert perf_counter() - started < 2
