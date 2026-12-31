"""Checks that a yearly report says what the server's marks (assessments.year_luck) say.

Three forms are read, all best-effort (the saved report also carries the server's own table):

- a direct mark ("재물 기회", "- 건강: 주의") in a sentence about one month, or about the year;
- a table row that starts with a month and holds four marks in the order 재물·일·건강·연애;
- in a topic section, months called 기회인 달 or 주의할 달.

A sentence that negates or only weighs a mark ("기회인 달이 아니다", "기회가 적은 달") makes no
claim.
"""

from __future__ import annotations

import re
from typing import Any

from fateweave.domain.yearly import TOPIC_KO, TOPICS, mark_ko

_MARK_CODES = {"기회": "good", "안정": "good", "보통": "neutral", "주의": "caution"}
_TOPIC_CODES = {label: topic for topic, label in TOPIC_KO.items()}
SECTION_TOPIC = {"money": "money", "work": "work", "year_health": "health", "love": "love"}

_NEXT_YEAR = r"다음\s*해|이듬해"
# "5월", "5~7월" or "11월~다음 해 1월", but not "5월 4일" (a date), "5월생", "음력 5월"
# or "5월보다" (a comparison).
_MONTH = re.compile(
    r"(?<!음력)(?<!음력\s)(?<!\d)"
    rf"(?:(?:(?P<from_year>{_NEXT_YEAR}|\d{{4}}년)\s*)?"
    r"(?P<from_month>\d{1,2})월?\s*[~∼〜–-]\s*)?"
    rf"(?:(?P<year>{_NEXT_YEAR}|내년|\d{{4}}년)\s*)?(?P<month>\d{{1,2}})월"
    r"(?!\s*\d{1,2}일)(?!\s*생)(?!\s*보다)"
)
_SENTENCE = re.compile(r"(?<=[.!?。])\s+")
_NEGATION = re.compile(r"아니|아닌|않|없|못")
# "재물 기회인 달이 아니다": the negation belongs to the mark itself.
_NEGATED_MARK = re.compile(r"(?:인|이)?\s*(?:달|때|해)?(?:은|는|이|가)?\s*(?:아니|아닌|않|없)")
_LEAD = re.compile(r"^(?:#{1,6}|[-*•]|\d+\.)?\s*(?:\*\*)?\s*(?=(?:다음|이듬|\d))")
_HEADING = re.compile(r"^\s*(?:#{1,6}\s|\*\*[^*]+\*\*\s*:?\s*$)")
# A direct mark is a label: the topic, then the mark, then an ending or punctuation. "재물 기회를
# 엿본다" or "연애 기회가 적다" talk about chances and are not labels.
_DIRECT = re.compile(
    r"(?<![가-힣0-9])(?P<topic>재물|일|건강|연애)(?:운)?(?:은|는|이|가|도)?(?:\*\*)?\s*[:：]?\s*(?:\*\*)?"
    r"(?P<mark>기회|안정|보통|주의)"
    r"(?=(?:\*\*)?\s*(?:$|[.,·/|)(;!]|표시|(?:재물|일|건강|연애)(?:운)?\s*[:：]?\s*(?:기회|안정|보통|주의))"
    r"|(?:인|이|입|지만|로|으로|예요|라|다))"
)
_YEAR_WORDS = re.compile(r"올해|한\s*해|\d{4}년")
_OTHER_YEAR = re.compile(rf"지난해|작년|내년|{_NEXT_YEAR}")
_GOOD_MONTH = r"(?:기회인|좋은|유리한|안정(?:적)?인)\s*달"
_CAUTION_MONTH = r"(?:주의할|조심할|조심해야\s*할|주의가\s*필요한|주의인)\s*달"
_CALLED = re.compile(rf"(?P<good>{_GOOD_MONTH})|(?P<caution>{_CAUTION_MONTH})")

Found = tuple[int, int]  # position in the text, month row index


def _row_index(year: str | None, month: int, block: dict[str, Any]) -> int | None:
    target = block["target_year"]
    if year is None:
        wanted = target
    elif re.fullmatch(_NEXT_YEAR, year):
        wanted = target + 1
    elif year == "내년":  # depends on when it is read
        return None
    else:
        wanted = int(year[:4])
    return next(
        (m["index"] for m in block["months"] if (m["year"], m["month"]) == (wanted, month)), None
    )


def _find_months(text: str, block: dict[str, Any]) -> list[Found]:
    found: list[Found] = []
    for m in _MONTH.finditer(text):
        last = _row_index(m["year"], int(m["month"]), block)
        first = last
        if m["from_month"]:
            first = _row_index(m["from_year"], int(m["from_month"]), block)
        if first is not None and last is not None:
            found += [(m.start(), i) for i in range(first, last + 1)]
    return found


def mentioned_months(text: str, block: dict[str, Any]) -> list[int]:
    """Month row indexes named in `text`, in order; "5~7월" names three."""
    return [index for _, index in _find_months(text, block)]


def missing_months(text: str, block: dict[str, Any]) -> list[str]:
    """Labels of the year's twelve months (2월 … 다음 해 1월) that `text` never names."""
    named = set(mentioned_months(text, block))
    return [m["label"] for m in block["months"] if not m["prelude"] and m["index"] not in named]


def _wrong(where: str, topic: str, claimed: str, marks: dict[str, str]) -> str | None:
    if claimed == marks[topic]:
        return None
    return (
        f"{where} {TOPIC_KO[topic]}: 서버 표시는 {mark_ko(topic, marks[topic])}인데 "
        f"{mark_ko(topic, claimed)}(으)로 씀"
    )


def _direct_marks(sentence: str) -> list[tuple[str, str]]:
    return [
        (_TOPIC_CODES[m["topic"]], _MARK_CODES[m["mark"]])
        for m in _DIRECT.finditer(sentence)
        if not _NEGATED_MARK.match(sentence, m.end())
    ]


def _table_marks(line: str) -> list[str] | None:
    cells = [c.strip().strip("*").strip() for c in line.strip().strip("|").split("|")]
    marks = [_MARK_CODES[c] for c in cells[1:] if c in _MARK_CODES]
    return marks if len(marks) == len(TOPICS) else None


def _called_months(sentence: str, topic: str, block: dict[str, Any]) -> list[tuple[int, str]]:
    """(month, claimed mark) for "기회인 달은 8월과 9월" or "8월은 기회인 달"."""
    calls = [(m.start(), m.lastgroup or "") for m in _CALLED.finditer(sentence)]
    months = _find_months(sentence, block)
    others = [label for label, code in _TOPIC_CODES.items() if code not in (topic, "work")]
    if not calls or not months or _NEGATION.search(sentence):
        return []
    if any(label in sentence for label in others):
        return []  # the sentence compares topics
    claimed = []
    phrase_first = calls[0][0] < months[0][0]
    for at, index in months:
        before = [kind for pos, kind in calls if pos < at]
        after = [kind for pos, kind in calls if pos > at]
        kind = (before[-1:] or [None])[0] if phrase_first else (after[:1] or [None])[0]
        if kind:
            claimed.append((index, kind))
    return claimed


def _check_text(path: str, text: str, block: dict[str, Any]) -> list[str]:
    rows = block["months"]
    section = path.removeprefix("sections.")
    topic = SECTION_TOPIC.get(section)
    problems: list[str | None] = []
    current: int | None = None  # the month a heading of the monthly section opened
    for line in text.splitlines():
        in_line = mentioned_months(line, block)
        if line.lstrip().startswith("|"):
            first_cell = mentioned_months(line.strip().strip("|").split("|")[0], block)
            table = _table_marks(line)
            if len(first_cell) == 1 and table:
                row = rows[first_cell[0]]
                problems += [
                    _wrong(row["label"], t, claimed, row["marks"])
                    for t, claimed in zip(TOPICS, table, strict=True)
                ]
            continue
        leads = bool(in_line) and bool(_LEAD.match(line)) and bool(_starts_with_month(line))
        if section == "monthly" and _HEADING.match(line):
            current = in_line[0] if leads else None
        carried = in_line[0] if leads and section == "monthly" else current
        for sentence in _SENTENCE.split(line):
            months = sorted(set(mentioned_months(sentence, block)))
            direct = _direct_marks(sentence)
            if len(months) == 1 or (not months and carried is not None):
                row = rows[months[0] if months else carried]  # type: ignore[index]
                problems += [_wrong(row["label"], t, c, row["marks"]) for t, c in direct]
            elif not months and _is_about_the_year(sentence, section, block):
                year = f"{block['target_year']}년"
                problems += [_wrong(year, t, c, block["marks"]) for t, c in direct]
            if topic:
                problems += [
                    _wrong(rows[i]["label"], topic, kind, rows[i]["marks"])
                    for i, kind in _called_months(sentence, topic, block)
                ]
    return list(dict.fromkeys(p for p in problems if p))


def _is_about_the_year(sentence: str, section: str, block: dict[str, Any]) -> bool:
    years = {int(y) for y in re.findall(r"(\d{4})년", sentence)}
    if _OTHER_YEAR.search(sentence) or years - {block["target_year"]}:
        return False
    return section == "year_summary" or bool(_YEAR_WORDS.search(sentence))


def _starts_with_month(line: str) -> bool:
    lead = _LEAD.match(line)
    return bool(lead and _MONTH.match(line, lead.end()))


def mismatches(texts: list[tuple[str, str]], block: dict[str, Any]) -> list[tuple[str, str]]:
    """One (path, message) per text that contradicts the server's marks."""
    found = [(path, _check_text(path, text, block)) for path, text in texts]
    return [(path, "; ".join(problems)) for path, problems in found if problems]
