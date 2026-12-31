"""Checks that a text says what the server's month marks say.

The marks are `assessments.year_luck` of a yearly report, or `assessments.month_luck` of a
question: a `rolling` block of twelve months from the day of asking, where each month name occurs
once, "올해" is the year of asking and a month outside the window is not read.

Prose cannot be parsed reliably, and rejecting a correct report costs a full rewrite, while the
saved report always carries the server's own table. So only unmistakable forms are read, and
anything else is skipped:

- a label: topic(s) and a mark that fill a whole clause, with its month in front ("8월은 재물
  기회다"), in the same sentence, or, in the monthly section, on the line that opened the month;
- the same label about the year, when the clause starts with 올해 / 한 해 / the target year;
- a month list tied to 기회인 달 or 주의할 달 ("기회인 달은 8월과 9월", "6월은 주의할 달이다");
- a table row that starts with a month.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from fateweave.domain.yearly import TOPIC_KO, TOPICS, mark_ko

_MARK_CODES = {"기회": "good", "안정": "good", "보통": "neutral", "주의": "caution"}
_TOPIC_CODES = {label: topic for topic, label in TOPIC_KO.items()}
SECTION_TOPIC = {"money": "money", "work": "work", "year_health": "health", "love": "love"}
_QUOTE_CHARS = 60
_MAX_SENTENCE = 400  # longer ones are not plain labels (and keep the patterns fast)

# ---- months ---------------------------------------------------------------------------------

_YEAR = r"(?:다음\s*해|이듬해|내년|올해|지난해|작년|전년|지난(?=\s*\d)|\d{4}년)"
# One month: not a date (5월 4일), a birth month (5월생) or the object of a comparison (5월보다).
_ONE = (
    rf"(?:{_YEAR}\s*)?\d{{1,2}}월(?!\s*\d{{1,2}}일)(?!\s*생)(?!\s*보다)"
    r"(?:\s*\((?:다음\s*해|\d{4}년)\))?"
)
_TO = r"\s*(?:[~∼〜–-]|부터|에서)\s*"
_ITEM = (
    rf"(?:(?:{_YEAR}\s*)?\d{{1,2}}월?{_TO}{_ONE}(?:까지)?"
    rf"|(?:\d{{1,2}}\s*[,·/]\s*){{1,12}}{_ONE}|{_ONE})"
)
_AND = r"\s*(?:,\s*그리고|,|·|/|과|와|하고|및|그리고)\s*"
_LIST = rf"(?<!음력)(?<!음력\s)(?<![\d.]){_ITEM}(?:{_AND}{_ITEM}){{0,12}}"
_MONTHS = re.compile(_LIST)
_ITEMS = re.compile(_ITEM)
_POINT = re.compile(rf"(?P<year>{_YEAR})?\s*(?P<month>\d{{1,2}})월?(?:\s*\((?P<after>[^)]*)\))?")


def _find(year: int, month: int, block: dict[str, Any]) -> int | None:
    return next(
        (m["index"] for m in block["months"] if (m["year"], m["month"]) == (year, month)), None
    )


def _rolling_expand(item: str, block: dict[str, Any], last: list[int]) -> list[int]:
    """Rows of one list item in a rolling block. `last` carries the (year, month) before it, so
    that the 12월 of "2027년 10월과 12월" is not taken for the December in the window."""
    asked = block["target_year"]
    rows: list[int | None] = []
    for p in _POINT.finditer(item):
        label, month = re.sub(r"\s", "", p["year"] or p["after"] or ""), int(p["month"])
        if label == "지난":
            last[:] = [0, 0]  # past, and so is what follows in the list
        elif label in ("지난해", "작년", "전년"):
            last[:] = [asked - 1, month]
        elif label == "올해":
            last[:] = [asked, month]
        elif label in ("다음해", "이듬해", "내년"):
            last[:] = [asked + 1, month]
        elif label[:4].isdigit():
            last[:] = [int(label[:4]), month]
        elif last and last[0]:
            last[:] = [last[0] + (month < last[1]), month]
        elif not last:
            row = next((m for m in block["months"] if m["month"] == month), None)
            rows.append(row["index"] if row else None)
            continue
        rows.append(_find(last[0], last[1], block))
    if re.search(rf"\d월?{_TO}", item) and len(rows) == 2:
        first, end = rows
        return (
            list(range(first, end + 1))
            if first is not None and end is not None and first <= end
            else []
        )
    return [r for r in rows if r is not None]


def _row_index(year: str | None, month: int, block: dict[str, Any]) -> int | None:
    target = block["target_year"]
    label = re.sub(r"\s", "", year or "올해")
    if label in ("올해", "지난"):
        wanted = target
    elif label in ("다음해", "이듬해"):
        wanted = target + 1
    elif label[:4].isdigit():
        wanted = int(label[:4])
    else:  # 지난해, 작년: another year; 내년: depends on when it is read
        return None
    return _find(wanted, month, block)


def _expand(months: str, block: dict[str, Any]) -> list[int]:
    """Row indexes of a month list: "1월, 8~10월과 다음 해 1월" -> [0, 7, 8, 9, 12]."""
    rows: list[int] = []
    if block.get("rolling"):
        last: list[int] = []
        for item in _ITEMS.finditer(months):
            rows += _rolling_expand(item[0], block, last)
        return rows
    for item in _ITEMS.finditer(months):
        points = [
            _row_index(p["year"] or p["after"], int(p["month"]), block)
            for p in _POINT.finditer(item[0])
        ]
        is_range = re.search(rf"\d월?{_TO}", item[0]) is not None
        if is_range and len(points) == 2 and points[0] is not None and points[1] is not None:
            first, last = points[0], points[1]
            if last < first and last == 0:
                last = len(block["months"]) - 1  # "11~1월" ends in the next January
            rows += range(first, last + 1)
        else:
            rows += [p for p in points if p is not None]
    return rows


def mentioned_months(text: str, block: dict[str, Any]) -> list[int]:
    """Month row indexes named in `text`, in order; "5~7월" names three."""
    return [i for m in _MONTHS.finditer(text) for i in _expand(m[0], block)]


def missing_months(text: str, block: dict[str, Any]) -> list[str]:
    """Labels of the year's twelve months (2월 … 다음 해 1월) that `text` never names."""
    named = set(mentioned_months(text, block))
    return [m["label"] for m in block["months"] if not m["prelude"] and m["index"] not in named]


# ---- labels ---------------------------------------------------------------------------------

_TOPIC = r"(?:재물|일|건강|연애)(?:운)?"
_TOPIC_LIST = rf"{_TOPIC}(?:\s*(?:,|·|/|과|와)\s*{_TOPIC}){{0,3}}"
_MARK = r"(?P<mark>기회|안정|보통|주의(?!,\s*또\s*주의))"
_STOP = r"(?=\s*(?:$|[.,·/;:|()!…—–]))"
# What may follow the mark so that it is still a plain label: an ending, then a clause boundary.
_LINK = r"(?:이?지만|이?고|이?며|이?니|인데|이?라서?|이?므로)(?=[\s,])"
_END = rf"(?:이?다{_STOP}|입니다{_STOP}|이?에요{_STOP}|예요{_STOP}|{_LINK}|{_STOP})"
_SHOWN = r"(?:로|으로)\s*(?:표시(?:된다|되고|되며|되지만|돼요)|본다|읽힌다|나온다)"
_AFTER_MARK = (
    rf"(?:\s*표시{_END}|인\s*(?:달|해|때){_END}|\s*달{_END}|의\s*(?:달|해|때){_END}|{_SHOWN}|{_END}"
    rf"|(?=\s+{_TOPIC}\s*[:：]?\s*(?:기회|안정|보통|주의)))"
)
_OF_MONTH = r"\s*(?:(?:에는|에|은|는|이|가|엔)\s+|[:)\]]\s*|\s+|\s*[—–-]\s+|\(\)\s*)"
_SKIP = r"(?:(?:그리고|또한|또|다만|하지만|반면|반대로|한편|특히)[,\s]\s*)?"
_LABEL = re.compile(
    rf"{_SKIP}(?:(?P<months>{_LIST}){_OF_MONTH}"
    r"|(?P<year>(?:올해|내년|한\s*해|\d{4}년)(?:\s*(?:전체|한\s*해|표시))*(?:로?는|은|의)?)\s*"
    r"|(?:이\s*달|(?P<now>이번\s*달))(?:은|에는)\s*)?"
    rf"(?:(?P<topics>{_TOPIC_LIST})(?:의)?(?:\s*표시)?(?:은|는|이|가)?\s*(?:모두\s*|다\s*)?"
    r"(?:[:：=→–—-]\s*)?"
    rf"|(?P<all>(?:네\s*가지(?:가|는)?\s*)?모두\s*))?{_MARK}{_AFTER_MARK}"
)
_CLAUSE_START = re.compile(r"(?:^|(?<=[.!?,·/;|()—–]))\s*(?=\S)")

_GOOD_PHRASE = r"기회인|유리한|안정(?:적)?인"
_CAUTION_PHRASE = r"주의할|주의인|주의해야\s*할|조심할|조심해야\s*할|주의가\s*필요한"
_PHRASE = rf"(?:(?P<good>{_GOOD_PHRASE})|(?P<caution>{_CAUTION_PHRASE}))\s*달"
_FOR_TOPIC = r"(?:에서는?|으?로는?|은|는|이|가|의)?\s*"
_LISTED = re.compile(  # "기회인 달은 8월과 9월", "재물 기회: 5월, 6월"
    rf"{_SKIP}(?:올해\s*)?(?:가장\s*)?(?:(?P<topic>{_TOPIC}){_FOR_TOPIC})?"
    rf"(?:{_PHRASE}(?:은|:|인|이)?|(?P<mark>기회|안정|주의)\s*:)\s*\(?\s*(?P<months>{_LIST})"
)
# What may follow the last month of a list for the list to be complete: "8월이다", "8월뿐이다",
# but not "8월이 지나야" or "8월은 보통".
_LIST_END = re.compile(
    rf"\s*\)?(?:{_END}|이?라(?=[\s,])|뿐|정도|로(?=[\s,])|\s*(?:두|세|네|석|넉)\s*(?:번|달|차례))"
)
# "7월이 지나면": what follows is about a later time.
_PASSED = re.compile(
    r"(?:까지)?(?:만|이|을|를|은)?\s*(?:지나|넘기|넘긴|끝나|이후|이전|전에|뒤|다음)"
)
_NEW_TOPIC = re.compile(rf"{_SKIP}(?P<topic>{_TOPIC})(?:은|는|이|가|도|에서|으?로|\s*쪽)")
_CALLED = re.compile(  # "6월은 주의할 달이다"
    rf"{_SKIP}(?P<months>{_LIST})(?:까지)?(?:은|는|이|가|도)?\s*"
    rf"(?:(?P<topic>{_TOPIC}){_FOR_TOPIC})?(?:특히\s*|모두\s*)?{_PHRASE}"
    rf"(?:{_END}|이\s*이어(?:진다|지고|지며))"
)
# Words that move a sentence away from its month. After another season or month the following
# sentences are uncertain too; a remark about the year ends with its sentence.
_OTHER_SEASON = re.compile(
    r"다음\s*달|지난\s*달|[상하]반기|봄|여름|가을|겨울|연초|연말|작년|내년|이듬해|\d{4}년"
    r"|지난해(?!\s*(?:의\s*)?기운)"  # "아직 지난해 기운" describes January
)
_YEAR_TALK = re.compile(r"올해|한\s*해")
_SENTENCE = re.compile(r"(?<=[.!?。])\s+")
_DECORATION = re.compile(r"[*_`\"'“”‘’<>\[\]○●\u2190-\u2bff\ufe0f\U0001f000-\U0001faff]")
_IN_PARENS = re.compile(rf"({_TOPIC})\s*\(\s*(기회|안정|보통|주의)\s*\)")
_BULLET = re.compile(r"^\s*(?:#{1,6}\s+|[-•]\s+|\d{1,2}[.)]\s+)*")
_HEADING = re.compile(r"^\s*(?:#{1,6}\s|\*\*[^*]+\*\*\s*:?\s*$)")


class _Said(NamedTuple):
    rows: list[int] | None  # None: the year
    topic: str
    mark: str
    year: int | None = None  # which year, when it is not the block's own


def _topics(text: str) -> list[str]:
    return [_TOPIC_CODES[t] for t in re.findall(r"재물|일|건강|연애", text)]


def _starts(sentence: str) -> list[int]:
    return [m.end() for m in _CLAUSE_START.finditer(sentence)]


def _is_past(months: str, block: dict[str, Any]) -> bool:
    """ "지난 12월" in a yearly report: which year is meant is not certain."""
    return not block.get("rolling") and re.search(r"지난\s*\d", months) is not None


def _labels(
    sentence: str,
    block: dict[str, Any],
    context: list[int] | None,
    topic: str | None,
    about_year: bool = False,
) -> list[_Said]:
    """Labels of one sentence. `context` is the month its line or heading is about; with
    `about_year` a label without a month is about the year."""
    said: list[_Said] = []
    lists = list(_MONTHS.finditer(sentence))
    if lists:  # the sentence names its own month(s): use them when there is one list, in front
        plain = len(lists) == 1 and not _is_past(lists[0][0], block)
        passed = _PASSED.match(sentence, lists[0].end())
        context = _expand(lists[0][0], block) if plain and not passed else None
    known_from = lists[0].start() if lists else 0
    rest = _MONTHS.sub("", sentence)
    moved = bool(_OTHER_SEASON.search(rest) or _YEAR_TALK.search(rest))
    about: list[int] | None | str = "unknown" if moved or context is None else context
    if about_year and not lists and not moved:
        about = None
    year: int | None = None
    starts, done = _starts(sentence), 0
    while starts:
        start = starts.pop(0)
        if start < done:
            continue
        m = _LABEL.match(sentence, start)
        if m is None:
            continue
        unread = sentence[done:start].strip(" ,·")
        done = m.end()
        after = len(sentence) - len(sentence[done:].lstrip(" ,"))
        if after not in starts:
            starts.insert(0, after)
        if m["months"]:
            about = "unknown" if _is_past(m["months"], block) else _expand(m["months"], block)
        elif m["year"]:
            number = re.match(r"\d{4}", m["year"])
            year = int(number[0]) if number else None
            if m["year"].startswith("내년"):
                year = block["target_year"] + 1
            known = [block["target_year"], *(y["year"] for y in block.get("years", []))]
            rolling = bool(block.get("rolling"))
            vague = m["year"].startswith("한" if rolling else "내년")
            about = "unknown" if vague or (year is not None and year not in known) else None
        elif m["now"] and block.get("rolling"):
            about = [0]
        elif start < known_from:
            continue
        if about == "unknown" or about == []:
            continue
        if m["topics"]:
            topics = _topics(m["topics"])
        elif m["all"]:
            whole = not sentence[: m.start()].strip() and not sentence[m.end() :].strip(" .")
            topics = list(TOPICS) if whole else []
        else:
            topics = [topic] if topic and m["months"] and not unread else []
        said += [
            _Said(about if isinstance(about, list) else None, t, _MARK_CODES[m["mark"]], year)
            for t in topics
            if m["mark"] != "안정" or t == "health"  # elsewhere 안정 is an ordinary word
        ]
    return said


def _calls(sentence: str, block: dict[str, Any], topic: str | None) -> list[_Said]:
    """Months tied to 기회인 달 / 주의할 달, for the topic named there or the section's."""
    said: list[_Said] = []
    done = 0
    linked = [m.end() for m in re.finditer(rf"달{_LINK}\s*|월{_LINK}\s*", sentence)]
    for start in sorted({*_starts(sentence), *linked}):
        m = _LISTED.match(sentence, start)
        months = m["months"] if m else ""
        if m:
            if _LIST_END.match(sentence, m.end()) is None:
                continue  # "…은 8월이 지나야 온다", "…은 8월, 9월은 보통"
        else:
            m = _CALLED.match(sentence, start)
            months = m["months"] if m else ""
        about = _topics(m["topic"])[0] if m and m["topic"] else topic
        if m is None:
            continue
        named, unread = m.groupdict(), sentence[done:start].strip(" ,·")
        done = m.end()
        if about is None or (unread and not m["topic"]) or _is_past(months, block):
            continue  # an unread clause in front may have changed the subject
        if about != "health" and (named["good"] or "").startswith("안정"):
            continue  # elsewhere 안정 is an ordinary word
        mark = (
            _MARK_CODES[named["mark"]]
            if named.get("mark")
            else ("good" if named["good"] else "caution")
        )
        said.append(_Said(_expand(months, block), about, mark))
    return said


# ---- whole texts ------------------------------------------------------------------------------


def _clean(line: str) -> str:
    return _IN_PARENS.sub(r"\1 \2", _DECORATION.sub("", line))


def _table_row(
    line: str, columns: dict[int, str] | None, block: dict[str, Any]
) -> tuple[dict[int, str] | None, list[_Said]]:
    """Read one table line: a header (topics by column) or a month row with its marks."""
    cells = [c.strip() for c in _clean(line).strip().strip("|").split("|")]
    header = {
        i: _TOPIC_CODES[c.removesuffix("운")]
        for i, c in enumerate(cells)
        if c.removesuffix("운") in _TOPIC_CODES
    }
    if header:
        return header, []
    rows = mentioned_months(cells[0], block)
    marks = {  # column -> (topic named in the cell, mark)
        i: (m[1], _MARK_CODES[m[2]])
        for i, c in enumerate(cells)
        if (m := re.fullmatch(rf"(?:({_TOPIC})\s*)?(기회|안정|보통|주의)", c))
    }
    if len(rows) != 1:
        return columns, []
    if columns is None and len(marks) == len(TOPICS):  # 재물·일·건강·연애, as the guide says
        by_column = dict(zip(marks, TOPICS, strict=True))
    else:
        by_column = columns or {}
    return columns, [
        _Said(rows, _topics(named)[0] if named else by_column[i], mark)
        for i, (named, mark) in marks.items()
        if named or i in by_column
    ]


def _said_in(
    path: str, text: str, block: dict[str, Any], default_topic: str | None
) -> list[tuple[str, _Said]]:
    """Every (sentence, statement) of a text that is plain enough to check."""
    section = path.removeprefix("sections.")
    own_topic = SECTION_TOPIC.get(section) or (default_topic if section != path else None)
    found: list[tuple[str, _Said]] = []
    opened: list[int] | None = None  # the month(s) a line of the monthly section opened
    columns: dict[int, str] | None = None
    for raw in text.splitlines():
        if raw.lstrip().startswith("|"):
            columns, said = _table_row(raw, columns, block)
            found += [(raw, x) for x in said]
            continue
        columns, topic = None, own_topic
        line = _BULLET.sub("", _clean(raw)).strip()
        if section == "monthly":
            lead = _MONTHS.match(line)
            lists = list(_MONTHS.finditer(line))
            if lead is None and _HEADING.match(raw):
                lead = lists[0] if len(lists) == 1 else None
                opened = None
            if lead is not None and _is_past(lead[0], block):
                lead = None
            if lead is not None:
                opened = _expand(lead[0], block) or None
        context = opened
        for sentence in _SENTENCE.split(line):
            if len(sentence) > _MAX_SENTENCE:
                context = None
                continue
            said = _labels(sentence, block, context, topic) + _calls(sentence, block, topic)
            if section == "year_summary" and not said:
                year = _labels(sentence, block, None, None, about_year=True)
                said = year if {x.topic for x in year} == set(TOPICS) else []
            found += [(sentence, x) for x in said]
            subject = _NEW_TOPIC.match(sentence)
            if topic and subject and _topics(subject["topic"])[0] != topic:
                topic = None  # "재물은 다르다. 8월은 기회인 달이다." is about 재물
            months = mentioned_months(sentence, block)
            if _OTHER_SEASON.search(_MONTHS.sub("", sentence)) or set(months) - set(opened or []):
                context = None  # the text moved on: later labels have no certain month
    return found


def _year_row(year: int | None, block: dict[str, Any]) -> dict[str, Any]:
    marks = next((y["marks"] for y in block.get("years", []) if y["year"] == year), block["marks"])
    return {"label": f"{year or block['target_year']}년 한 해", "marks": marks}


def mismatches(
    texts: list[tuple[str, str]], block: dict[str, Any], default_topic: str | None = None
) -> list[tuple[str, str]]:
    """One (path, message) per text that contradicts the server's marks, quoting it.

    `default_topic` is what "기회인 달" means in a section that has no topic of its own."""
    result = []
    for path, text in texts:
        problems: dict[str, None] = {}
        for sentence, said in _said_in(path, text, block, default_topic):
            if said.rows is None:
                rows = [_year_row(said.year, block)]
            else:
                rows = [block["months"][i] for i in said.rows]
            for row in rows:
                if row["marks"][said.topic] != said.mark:
                    quote = sentence.strip()[:_QUOTE_CHARS]
                    problems[
                        f'"{quote}" — {row["label"]} {TOPIC_KO[said.topic]}의 서버 표시는 '
                        f"{mark_ko(said.topic, row['marks'][said.topic])}"
                    ] = None
        if problems:
            result.append((path, "; ".join(problems)))
    return result
