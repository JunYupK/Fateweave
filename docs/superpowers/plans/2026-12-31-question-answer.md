# Question Answers (`question`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a reader ask one of eight kinds of personal question from a saved report (or from birth data), and save a short answer that is checked against server evidence.

**Architecture:** `domain/question.py` defines the eight topics and picks evidence from the existing general, yearly and couple builders; timing topics get a rolling window of twelve months from today. `prepare_analysis` gains a question request that can reuse the stored profiles of a report. Validation, rendering and listing follow the `yearly` mode, and no new MCP tool is added.

**Tech Stack:** Python 3.12, uv, pydantic, SQLAlchemy async + Alembic, PostgreSQL, korean-saju 0.3.0, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-31-question-answer-design.md`

## Global Constraints

- Topics, in order: `job_change`, `work_style`, `money_timing`, `money_habit`, `love_outlook`, `marry_partner`, `relation_conflict`, `slump`. Only `marry_partner` takes two people.
- Sections: answer 40/150, reasons 300/600, counterpoints 150/300, self_check 80/200 (min/target).
- `question` is 1–200 characters after trimming. It is stored in the snapshot and never logged.
- `RULE_VERSION` stays `rules-v6`, marks stay `year-luck-v1`. The evidence, guides and validation of the other four modes do not change.
- No real birth data in tests. Never put the connector key anywhere (CLAUDE.md).
- Before each commit: `uv run ruff check .` and the tests the task names. DB tests need `TEST_DATABASE_URL`.

## Review Focus

1. Asked on 1–4 January, before 소한, the current month is still last December and nothing earlier appears — test in Task 1.
2. In a window that starts in August, "3월" means next year's March and "올해" means the calendar year of asking — test in Task 2.
3. A question asked from a couple report without saying whose it is must be refused with a message naming A and B — test in Task 3.
4. A question text with line breaks, `#` or `|` must not break the saved Markdown — test in Task 4.
5. Deleting a person deletes their question answers, and a dry run says how many reports would go — test in Task 3.

---

### Task 1: Topics, rolling months and evidence

**Files:**
- Create: `src/fateweave/domain/question.py`
- Modify: `src/fateweave/domain/yearly.py` (reusable drafts), `src/fateweave/domain/couple.py` only if a filter helper is needed
- Test: `tests/unit/test_question_evidence.py`

**Interfaces:**
- Consumes: `yearly.luck_months`, `yearly.marks`, `rules.build_evidence`, `general.GENERAL_RULES`, `build_couple_evidence`, `build_couple_assessments`.
- Produces:
  - `yearly.rolling_months(today: date) -> list[dict]`: 12 rows with the `luck_months` keys, index 0–11, label "2027년 3월", `prelude` False; row 0 contains `today`.
  - `yearly.month_luck_rule(rows)` and `yearly.year_luck_rule(years)`: rule functions for `build_evidence`. `build_yearly_evidence` uses them and its output is unchanged.
  - `question.Topic(NamedTuple)`: `key, people: int, mark_topics: tuple[str, ...], rules: tuple[str, ...], citations: tuple[tuple[str, ...], ...], hint: str`; `question.TOPICS: dict[str, Topic]`; `question.TopicKey` literal lives in `models/inputs.py`.
  - `question.build_question(topic: str, charts: list[ChartSnapshot], today: date) -> tuple[list[Evidence], dict[str, Any], dict[str, str]]`: catalog, assessments, scoring_versions.
  - `assessments["month_luck"]`: `{"scoring_version", "rolling": True, "as_of", "target_year", "evidence_id", "marks", "years": [{"year", "marks", "evidence_id"}], "months": [...]}`. `target_year` is `today.year` and `marks` are that year's. Months have the `year_luck` shape plus `"current": bool`.

- [ ] **Step 1: Write the failing tests.**

```python
@pytest.mark.parametrize(("today", "first", "last"), [
    (date(2026, 12, 31), (2026, 12), (2027, 11)),
    (date(2027, 1, 3), (2026, 12), (2027, 11)),     # Review Focus 1
    (date(2027, 1, 5), (2027, 1), (2027, 12)),
    (date(2027, 2, 4), (2027, 2), (2028, 1)),
    (date(2026, 8, 15), (2026, 8), (2027, 7)),
])
def test_rolling_months(today, first, last): ...    # 12 distinct month names, contiguous dates, row 0 contains today

def test_rolling_marks_equal_the_yearly_report(zi):
    # zi = 1990-03-12 10:30 male. Marks from 2026-12: gnnn gcng ngnn ngnn nnnn cnnn cncc ccnc gnng gcnn gnnn gnng
def test_block_years():      # on 2026-12-31: target_year 2026 (money/health/love caution, work neutral), years [2026, 2027]
def test_topic_catalogs(zi): # every topic: exactly its rules plus the shared ones; cited rules are present; no marriage-year rules for one person
def test_timing_topics_have_marks_and_others_do_not(zi)
def test_marry_partner(jia, gui): # COMPAT_SCORE present, assessments keys as the couple mode, subjects A and B
def test_unknown_hour_works_for_every_topic()
def test_yearly_catalog_is_unchanged(zi):   # ids and texts of build_yearly_evidence equal a stored digest taken before the refactor
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_question_evidence.py -q` → FAIL.
- [ ] **Step 3: Implement.** Take the yearly digest (`rules.evidence_digest`) before touching `yearly.py`. Shared one-person rules: PILLARS, ELEMENTS, STRENGTH, YONGSIN, JOHU, TEN_GOD_DISTRIBUTION, LUCK_FLOW. Extra rules by topic:

| topic | extra rules | mark_topics | citations |
|---|---|---|---|
| job_change | APTITUDE_CUES, GYEOKGUK, SPECIAL_STRUCTURE, SINSAL, YEAR_FLOW, YEAR_LUCK, MONTH_LUCK | work | MONTH_LUCK |
| work_style | APTITUDE_CUES, GYEOKGUK, SPECIAL_STRUCTURE, SINSAL | – | APTITUDE_CUES |
| money_timing | YEAR_FLOW, YEAR_LUCK, MONTH_LUCK | money | MONTH_LUCK |
| money_habit | TEN_GODS, HIDDEN_STEMS, BRANCH_RELATIONS, STEM_RELATIONS | – | TEN_GOD_DISTRIBUTION |
| love_outlook | SPOUSE_STAR, SPOUSE_PALACE, SINSAL, YEAR_FLOW, YEAR_LUCK, MONTH_LUCK | love | MONTH_LUCK |
| relation_conflict | PALACES, KINSHIP, BRANCH_RELATIONS, STEM_RELATIONS | – | PALACES or KINSHIP |
| slump | YEAR_FLOW, YEAR_LUCK, MONTH_LUCK | all four | LUCK_FLOW; MONTH_LUCK |

  `marry_partner`: every COUPLE_* and COMPAT_* item, plus PILLARS, ELEMENTS, STRENGTH, SPOUSE_STAR and SPOUSE_PALACE of A and B; citation COMPAT_SCORE.
- [ ] **Step 4: Run** the file and `tests/unit` → PASS.
- [ ] **Step 5: Commit** `feat(question): topics, rolling twelve months and evidence`.

### Task 2: Writing guide and validation

**Files:** Modify `src/fateweave/domain/guide.py`, `src/fateweave/domain/month_marks.py`, `src/fateweave/domain/validation.py`, `src/fateweave/models/facts.py` (`Mode`, `Inquiry`), `src/fateweave/models/inputs.py`; Create `tests/unit/data/question_answers.json`; Test `tests/unit/test_question_validation.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `models.facts.Inquiry(BaseModel)`: `topic: TopicKey, question: str, source_report_id: UUID | None`; `PreparedAnalysis.inquiry: Inquiry | None = None`; `Mode` includes `"question"`.
  - `guide.writing_guide(mode, topic: str | None = None)`: for `question` it adds `topic`, `topic_hint` and that topic's `required_citations`, and leaves out `required_timing_rule`.
  - `month_marks.mismatches(texts, block, default_topic: str | None = None)`: `default_topic` is the topic of "기회인 달" in a question's sections. With a `rolling` block a month without a year is the one row with that month.

- [ ] **Step 1: Write the failing tests.** The JSON holds one realistic answer per topic, written for zi (or jia × gui) as of 2026-12-31, each with its question and four sections.

```python
@pytest.mark.parametrize("topic", TOPICS)
def test_realistic_answers_pass(topic): assert check(topic) == []
def test_sections_and_lengths(): ...                       # spec §7 values
def test_month_mark_is_checked():
    assert check("job_change", reasons_extra="기회인 달은 7월이다.") == ["MONTH_MARK_MISMATCH"]
    assert check("job_change", reasons_extra="기회인 달은 2월과 3월이다.") == []
def test_months_resolve_in_a_rolling_window():             # Review Focus 2, today = 2026-08-15
    assert mentioned_months("3월, 2027년 3월, 올해 9월, 다음 해 1월", block) == [7, 7, 1, 5]
    assert mentioned_months("올해 3월, 지난 2월", block) == []       # already past
def test_yearly_report_months_are_unchanged(): ...          # existing yearly tests keep passing
def test_marry_partner_uses_the_couple_checks():           # wrong score → SCORE_MISMATCH; a year outside the candidates → TIMING_NOT_CANDIDATE
def test_verdict_words():
    for word in ("무조건", "틀림없이", "100%"): assert "VERDICT_STATED" in check("job_change", answer=f"{word} 옮기는 편이 좋아 보이는 흐름이다. 다만 시기는 고르는 편이 낫다.")
    assert check("job_change", counterpoints_extra="무조건 옮겨야 한다는 뜻은 아니다.") == []
def test_missing_citation_and_caveats(): ...               # each topic's citation; blank caveats → MISSING_CAVEATS
def test_other_guides_are_unchanged(): ...                 # digests of the four guides taken before the change
```

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
  - "지난 N월" and a month of 올해 before the window resolve to nothing, so they are not checked.
  - `TIMING_RULES` has no `question` entry; `validate_report` reads it with `.get`.
  - `VERDICT_STATED` looks only at `answer`: `무조건|틀림없이|100\s*%`.
  - `QUESTION_STYLE_RULES` cover spec §8: no order to do or not do something, no guess about another person's mind or fault, no fear, one thing the reader can do even when the answer is unfavourable, months only from the window, and limits in caveats.
- [ ] **Step 4: Run** the file and `tests/unit` → PASS.
- [ ] **Step 5: Commit** `feat(question): writing guide and answer validation`.

### Task 3: Storage, service and reused profiles

**Files:** Create `alembic/versions/0004_question_mode.py`; Modify `src/fateweave/storage/tables.py`, `src/fateweave/storage/repository.py`, `src/fateweave/services/analysis.py`, `src/fateweave/models/inputs.py`; Test `tests/integration/test_storage.py`, `tests/integration/test_question.py`

**Interfaces:**
- Produces:
  - `models.inputs.QuestionRequest(BaseModel)`: `topic: TopicKey, question: str, report_id: UUID | None = None, person: Literal["A", "B"] | None = None`. The question is trimmed and must be 1–200 characters.
  - `AnalysisRepository.birth_inputs(ids: list[UUID]) -> dict[UUID, dict]`.
  - `AnalysisService.prepare_analysis(mode, profiles, horizon_years=10, target_year=None, inquiry: QuestionRequest | None = None)`.

- [ ] **Step 1: Write the failing tests.**
  - storage: mode `question` accepted; the mode-migration round trip runs for `("question", "0003")` too.
  - From an individual, general, yearly or question report: no profile is added (`birth_profiles` count unchanged), the run points at the same participant, `source_report_id` is stored, and facts equal the source's natal pillars.
  - From a couple report: `person="B"` uses B; no person → `INVALID_INPUT` naming A and B (Review Focus 3); `marry_partner` uses both; `person="A"` plus one profile works for `marry_partner`.
  - An individual report plus the partner's profile for `marry_partner` adds one profile.
  - Birth data only works; no person at all, too many people, `person` with a one-person report, and a missing inquiry → `INVALID_INPUT`. An inquiry or empty profiles with another mode → `INVALID_INPUT`. An unknown report → `REPORT_NOT_FOUND`.
  - Purging the profile deletes the question run and report; the dry run counts them (Review Focus 5).
  - A failing calculation logs no question text (`caplog`).
- [ ] **Step 2: Run** the two files → FAIL.
- [ ] **Step 3: Implement.** Resolve people first (report participants, narrowed by `person`, then new profiles), then check the count against `TOPICS[topic].people`. Charts use `sewoon_start_year=today.year` with 2 years, and 10 for `marry_partner`. Store new profiles only.
- [ ] **Step 4: Run** → PASS, plus `tests/integration`.
- [ ] **Step 5: Commit** `feat(question): ask from a saved report (alembic 0004)`.

### Task 4: Saved answer, listing, MCP and docs

**Files:** Modify `src/fateweave/services/reports.py`, `src/fateweave/mcp/server.py`, `README.md`, `tests/integration/helpers.py`; Test `tests/integration/test_question.py`, `tests/integration/test_mcp.py`

**Interfaces:**
- Produces: Markdown title = the question; after `reasons` a `### 앞으로 12개월 (서버 계산)` table with only the topic's mark columns; `ReportView` and `ReportSummary` gain `question: str | None` and `source_report_id: UUID | None`; MCP `prepare_analysis(mode, profiles=[], horizon_years=10, target_year=None, topic=None, question=None, report_id=None, person=None)`.

- [ ] **Step 1: Write the failing tests.**
  - A question finalizes for every topic; the title is the question; the table has 12 rows and the topic's columns, or is absent for topics without marks; the current month is labelled "(이번 달)".
  - A question "이직\n# 할까 | 말까" is one heading line and leaves the rest of the document intact (Review Focus 4).
  - `list_reports(mode="question")` returns the question and source; other modes return null for both.
  - MCP: the schema has the new inputs and `profiles` is optional; asking through the MCP client with only a `report_id` works end to end; instructions name the eight topics, when to answer directly instead, the refused questions, 109, and that birth data is not asked again when a report exists; the tool list is still five.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Collapse whitespace in the title and escape a leading `#`. Update README and set the spec status to 구현 완료. Note in README that `purge-report` on an answer removes the person and all their reports.
- [ ] **Step 4: Run** `uv run ruff check .` and all tests → PASS.
- [ ] **Step 5: Commit** `feat(question): save, list and expose question answers`. After the whole-branch review, open one PR. After merge, confirm migration 0004 and "connector URL ok" in the Deploy log.
