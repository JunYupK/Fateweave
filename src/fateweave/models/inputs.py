import re
from datetime import date, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

TopicKey = Literal[
    "job_change",
    "work_style",
    "money_timing",
    "money_habit",
    "love_outlook",
    "marry_partner",
    "relation_conflict",
    "slump",
]


class BirthProfileInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    alias: str | None = None
    # ISO "YYYY-MM-DD" string: lunar-only dates (e.g. lunar 2/30) are not valid `date`s.
    birth_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    calendar: Literal["solar", "lunar"]
    leap_month: bool = False
    birth_time: time | None = None
    gender_for_daewoon: Literal["male", "female"]
    # Plain str so normalize_birth can reject others with UNSUPPORTED_TIMEZONE.
    timezone: str = "Asia/Seoul"
    longitude: float | None = None


class NormalizedBirth(BaseModel):
    model_config = ConfigDict(frozen=True)

    solar_date: date  # Gregorian
    original: BirthProfileInput
    calendar: Literal["solar", "lunar"]
    leap_month: bool
    birth_time: time | None
    timezone: str
    longitude: float | None
    gender_for_daewoon: Literal["male", "female"]
    alias: str | None
    assumptions: list[str]


def _one_line(text: object) -> object:
    """Control characters and line breaks become single spaces."""
    if not isinstance(text, str):
        return text
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text).split())


class QuestionRequest(BaseModel):
    """What a person asks (mode `question`), and the saved report they ask it from."""

    model_config = ConfigDict(frozen=True)

    topic: TopicKey
    question: Annotated[str, BeforeValidator(_one_line), Field(min_length=1, max_length=200)]
    report_id: UUID | None = None
    person: Literal["A", "B"] | None = None  # whose question it is, in a report about two people
