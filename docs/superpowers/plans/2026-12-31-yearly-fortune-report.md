# Yearly Fortune Report (`yearly`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `yearly` analysis mode (신년운세) for a chosen year, with server-decided 기회·보통·주의 marks per month for money, work, health and love that a report cannot contradict.

**Architecture:** `domain/yearly.py` computes 13 months from real solar terms, scores each incoming pillar under `year-luck-v1`, and builds the evidence catalog plus an `assessments.year_luck` block. `domain/month_marks.py` checks prose and tables against that block. The mode is then threaded through storage (Alembic 0003), the service (`target_year`), the guide, the renderer and MCP, following the `general` mode.

**Tech Stack:** Python 3.12, uv, pydantic, SQLAlchemy async + Alembic, PostgreSQL, korean-saju 0.3.0, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-31-yearly-fortune-report-design.md`

## Global Constraints

- Scoring version `year-luck-v1`; `RULE_VERSION` stays `rules-v6`. Individual, couple and general catalogs, guides and validation do not change.
- Thresholds (good / caution): money ≥ 2 / ≤ −1, work ≥ 3 / ≤ −2, health ≥ 2 / ≤ −2, love ≥ 4 / ≤ −1.
- Marks are codes `good` / `neutral` / `caution`; Korean 기회 / 보통 / 주의, and health `good` is 안정.
- Months run from 절입 to the day before the next 절입, in KST dates. The first row is the target year's January (previous year's 丑월), marked `prelude`.
- Evidence text is plain Korean without hanja. No real birth data in tests. Never put the connector key anywhere (CLAUDE.md).
- `target_year` range: current year −1 to +5; default is next year from October, otherwise the current year.
- Before each commit: `uv run ruff check .` and the tests the task names. DB tests need `TEST_DATABASE_URL`.

## Review Focus

1. "1월" written in a 2027 report means January 2027, and "다음 해 1월" / "2028년 1월" the last row — test in Task 4.
2. A correct report that puts the month in a heading and the marks on the next lines, or writes "5~7월", must be read correctly — test in Task 4.
3. An honest mixed sentence ("5월은 돈 들어올 기회지만 건강은 주의") must not be rejected when it matches the server — test in Task 4.
4. A person with no good month in a topic can still finish a report that says so — test in Task 4.
5. Someone born in January before 입춘 gets the zodiac branch of the previous year for 삼재 — test in Task 2.

---

### Task 1: Months and `year-luck-v1` marks

**Files:**
- Create: `src/fateweave/domain/yearly.py`
- Modify: `src/fateweave/domain/manse.py` (one public helper)
- Test: `tests/unit/test_yearly_marks.py`

**Interfaces:**
- Consumes: `timing.signals`, `timing.natal_relations`, `timing.month_pillars`, `timing.year_pillar`, `depth.favorable_elements`, `depth.johu`, `depth.strength_consensus`, `depth.pillars`.
- Produces:
  - `manse.term_date(year: int, name: str) -> date`: KST calendar date of a solar term, from `_SOURCE`.
  - `yearly.YEAR_LUCK_VERSION = "year-luck-v1"`, `yearly.TOPICS = ("money", "work", "health", "love")`, `yearly.TOPIC_KO = {"money": "재물", "work": "일", "health": "건강", "love": "연애"}`.
  - `yearly.mark_ko(topic: str, mark: str) -> str`.
  - `yearly.luck_months(target_year: int) -> list[dict]`: 13 rows `{"index": 0..12, "year": int, "month": int, "label": str, "pillar": str, "starts": "YYYY-MM-DD", "ends": "YYYY-MM-DD", "prelude": bool}`. Labels are "1월", "2월", …, "12월", "다음 해 1월".
  - `yearly.marks(chart, pillar: str) -> dict[topic, {"mark": str, "points": int, "plus": list[str], "minus": list[str]}]`.

- [ ] **Step 1: Write the failing tests.** `chart(date, time, gender)` is the helper of `tests/unit/test_general_evidence.py`.

```python
def test_months_follow_solar_terms():
    rows = luck_months(2027)
    assert len(rows) == 13
    assert (rows[0]["label"], rows[0]["pillar"], rows[0]["prelude"]) == ("1월", "辛丑", True)
    assert (rows[0]["starts"], rows[0]["ends"]) == ("2027-01-05", "2027-02-03")
    assert (rows[1]["label"], rows[1]["pillar"], rows[1]["starts"]) == ("2월", "壬寅", "2027-02-04")
    assert (rows[10]["label"], rows[10]["starts"]) == ("11월", "2027-11-08")
    assert (rows[12]["label"], rows[12]["year"], rows[12]["pillar"]) == ("다음 해 1월", 2028, "癸丑")
    assert (rows[12]["starts"], rows[12]["ends"]) == ("2028-01-06", "2028-02-03")
    for a, b in pairwise(rows):
        assert date.fromisoformat(a["ends"]) + timedelta(days=1) == date.fromisoformat(b["starts"])

# points per topic (money, work, health, love) for 丁未 (the year), 辛丑, then 壬寅 … 癸丑
NEUTRAL = [(-1,-2,-1,-2),(3,-2,0,6),(0,3,0,1),(0,3,-1,0),(1,1,0,2),(-1,1,-1,0),(-2,0,-3,-3),
           (-1,-2,-1,-2),(3,0,0,4),(3,-4,0,3),(3,0,0,2),(2,2,0,4),(0,1,0,1),(1,0,0,2)]
WEAK = [(0,-1,1,0),(2,-3,-1,4),(0,4,0,3),(1,3,1,2),(2,2,1,1),(0,2,2,0),(-1,-1,2,3),
        (0,-1,1,0),(2,-1,-3,-1),(2,-3,-1,1),(2,-1,-1,4),(1,1,-2,6),(-1,1,-2,0),(0,-1,-1,0)]

@pytest.mark.parametrize(("birth", "expected"), [
    (("1990-03-12", time(10, 30), "male"), NEUTRAL),   # 庚午 己卯 丙子 癸巳, 中和
    (("1990-01-01", time(16, 30), "male"), WEAK),      # 己巳 丙子 丙寅 丙申, 身弱
])
def test_points_match_the_rule_table(birth, expected):
    pillars = ["丁未", *(m["pillar"] for m in luck_months(2027))]
    got = [tuple(marks(chart(*birth), p)[k]["points"] for k in TOPICS) for p in pillars]
    assert got == expected

def test_thresholds_and_cues():
    m = marks(chart("1990-03-12", time(10, 30), "male"), "丙午")
    assert {k: v["mark"] for k, v in m.items()} == {
        "money": "caution", "work": "neutral", "health": "caution", "love": "caution"}
    assert "ROB_STAR" in m["money"]["minus"] and "DAY_SEAT_CHUNG" in m["health"]["minus"]
    assert mark_ko("health", "good") == "안정" and mark_ko("money", "good") == "기회"

def test_marks_are_not_one_sided():
    # 60 seeded synthetic births, 12 months of 2027: no topic gives one mark above 85%.
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_yearly_marks.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement.** Points and thresholds are spec §5. Cue codes:
  - money: plus WEALTH_STAR 2, OUTPUT_STAR 1; minus ROB_STAR 2, or PEER_STAR 1 when there is no 劫財; WEALTH_SEAT_CHUNG 1.
  - work: plus OFFICE_STAR 2, SEAL_STAR 1; minus HURTING_STAR 2; MONTH_SEAT_CHUNG 2, or MONTH_SEAT_HYEONG 1 when there is no 沖.
  - health: plus SEASON_RELIEF 1; minus DAY_SEAT_CHUNG 2, DAY_SEAT_HYEONG 1, PRESSURE_STAR 1, OVERLOAD 1.
  - All three: FAVORABLE 1 (health uses FAVORABLE_BOTH 2 when both characters match), UNFAVORABLE 1 when candidates exist and none match.
  - love: `timing.signals(chart, pillar, favorable=…)` cues, cautions and signal as they are.
  - The CHUNG/HYEONG checks use relations 沖 and 刑 only, never 三刑.
- [ ] **Step 4: Run** → PASS. If a pinned value differs, recheck the table by hand before touching the test.
- [ ] **Step 5: Commit** `feat(yearly): solar-term months and year-luck-v1 marks`.

### Task 2: Yearly evidence catalog and block

**Files:** Modify `src/fateweave/domain/yearly.py`, `src/fateweave/domain/assessments.py` (`scoring_versions`); Test `tests/unit/test_yearly_evidence.py`

**Interfaces:**
- Consumes: `rules.build_evidence`, `general.GENERAL_RULES`, Task 1.
- Produces:
  - `yearly.samjae(year_branch: str, target_year: int) -> {"applies": bool, "stage": "enter" | "stay" | "leave" | None}`.
  - `yearly.build_yearly_evidence(chart, target_year: int) -> list[Evidence]`, subject `self`. It is GENERAL_RULES minus PALACES, KINSHIP and APTITUDE_CUES, plus `YEAR_LUCK` ×1, `SAMJAE` ×1, `MONTH_LUCK` ×13 (operands = the month row plus `"marks"`).
  - `yearly.year_luck_block(catalog, target_year) -> dict`: `{"scoring_version", "target_year", "year_pillar", "evidence_id", "marks": {topic: mark}, "months": [{index, year, month, label, starts, ends, prelude, evidence_id, "marks": {topic: mark}}]}`.
  - `scoring_versions("yearly") == {"year_luck": "year-luck-v1"}`.

- [ ] **Step 1: Write the failing tests.**

```python
@pytest.mark.parametrize(("branch", "stages"), [
    ("卯", {2025: "enter", 2026: "stay", 2027: "leave", 2028: None}),
    ("酉", {2027: None, 2031: "enter", 2032: "stay", 2033: "leave"}),
    ("戌", {2028: "enter", 2029: "stay", 2030: "leave"}),
    ("子", {2034: "enter", 2035: "stay", 2036: "leave"}),
])
def test_samjae(branch, stages): ...   # applies is (stage is not None)

def test_samjae_uses_the_ipchun_year():          # Review Focus 5
    snap = chart("1988-01-20", time(12, 0), "male")   # before 입춘: 丁卯, not 戊辰
    ev = by_rule(build_yearly_evidence(snap, 2027), "SAMJAE")[0]
    assert ev.operands["year_branch"] == "卯" and ev.operands["stage"] == "leave"

def test_catalog_contents(zi):
    codes = Counter(e.rule_code for e in build_yearly_evidence(zi, 2027))
    assert (codes["YEAR_LUCK"], codes["MONTH_LUCK"], codes["SAMJAE"]) == (1, 13, 1)
    assert not set(codes) & {"PALACES", "KINSHIP", "APTITUDE_CUES", "YEAR_TIMING"}

def test_block_matches_evidence(zi): ...         # marks, labels and evidence ids equal the MONTH_LUCK items, in order
def test_new_text_is_plain_korean(zi): ...       # no hanja in the three new rules; a both-sides month names both its plus and minus cues
def test_unknown_hour_and_boundary(zi): ...      # hour None works; a chart whose alternative day pillar differs gets BOUNDARY_ASSUMPTION on MONTH_LUCK
def test_other_catalogs_unchanged(zi): ...       # YEAR_LUCK, MONTH_LUCK, SAMJAE absent from general and individual catalogs
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_yearly_evidence.py -q` → FAIL.
- [ ] **Step 3: Implement.** `YEAR_LUCK`, `MONTH_LUCK` and `SAMJAE` are rule_derived.
  - `zi` in tests is the chart computed with `sewoon_start_year=2027, sewoon_years=1`.
  - 삼재 by birth-year branch: 亥卯未 → 巳午未 years, 寅午戌 → 申酉戌, 巳酉丑 → 亥子丑, 申子辰 → 寅卯辰 (enter, stay, leave).
  - Every cue code has a plain-Korean phrase in `yearly.CUE_KO`. For love, translate the timing codes there too, because `timing.CUE_KO` uses jargon.
  - The version string appears in the assumptions, with "design hypothesis, not calibrated, not a probability".
- [ ] **Step 4: Run** the file and `tests/unit` → PASS.
- [ ] **Step 5: Commit** `feat(yearly): evidence catalog, 삼재 and the year_luck block`.

### Task 3: Mode, storage and `target_year`

**Files:**
- Create: `alembic/versions/0003_yearly_mode.py`
- Modify: `src/fateweave/models/facts.py` (`Mode`), `src/fateweave/storage/tables.py`, `src/fateweave/services/analysis.py`, `src/fateweave/domain/guide.py` (sections, so `writing_guide("yearly")` exists)
- Test: `tests/integration/test_storage.py`, `tests/integration/test_analysis.py`, `tests/unit/test_yearly_guide.py`

**Interfaces:**
- Produces:
  - `AnalysisService.prepare_analysis(mode, profiles, horizon_years=10, target_year: int | None = None)`. A yearly run stores `start_year = target_year`, `horizon_years = 1`, `assessments = {"year_luck": block}`.
  - `guide.SECTIONS["yearly"]`, keys and lengths from spec §7: year_summary 400/800, year_theme 600/1200, money 1000/1800, work 700/1300, year_health 400/800, love 600/1200, monthly 1300/2500.
  - `TIMING_RULES["yearly"] = "MONTH_LUCK"`, `guide.YEARLY_REQUIRED_CITATIONS = (("YEAR_LUCK",), ("MONTH_LUCK",), ("TEN_GOD_DISTRIBUTION",))`, exposed as `required_citations`, and `YEARLY_STYLE_RULES` from spec §8.

- [ ] **Step 1: Write the failing tests.**
  - storage: mode `yearly` is accepted; `test_migration_0003_round_trip` mirrors the 0002 test (downgrade to "0002" fails with a yearly row, then succeeds). The 0002 round-trip test keeps passing.
  - analysis: with clock 2026-12-31 the default year is 2027; with 2027-03-02 it is 2027; with 2027-10-01 it is 2028. `target_year` 2025 and 2032 with clock 2026-12-31 → 2025 accepted, 2032 `INVALID_INPUT`. `target_year` with mode `general` → `INVALID_INPUT`. Two profiles → `INVALID_INPUT`. The stored snapshot round-trips through `get_prepared`.
  - guide: the seven sections in order, minimum total 5000, `required_citations`, plain terms present, a rule that tells Claude not to write its own month judgement, and no "limitations" rule.
- [ ] **Step 2: Run** the three files → FAIL.
- [ ] **Step 3: Implement.** The style rules state:
  - use the server's marks as given, in the order 재물·일·건강·연애
  - call months 기회인 달 or 주의할 달, and say 두드러진 달이 없다 when there are none
  - "1월" is the target year's January; the last month is "다음 해 1월"
  - pair every 주의 with what to look after; mention 삼재 once, only when it applies
  - name no investment product, trade date or surgery date
  - write love for both single and coupled readers when unknown, and send marriage timing to the marriage report
- [ ] **Step 4: Run** → PASS, plus `tests/unit`.
- [ ] **Step 5: Commit** `feat(yearly): mode, target_year and writing guide (alembic 0003)`.

### Task 4: Validation against the server's marks

**Files:**
- Create: `src/fateweave/domain/month_marks.py`
- Modify: `src/fateweave/domain/validation.py`
- Test: `tests/unit/test_yearly_validation.py`

**Interfaces:**
- Consumes: the `year_luck` block (Task 2), `YEARLY_REQUIRED_CITATIONS` (Task 3).
- Produces:
  - `month_marks.mentioned_months(text: str, block: dict) -> list[int]`: month row indexes, ranges expanded.
  - `month_marks.mismatches(sections: dict[str, str], block: dict) -> list[tuple[str, str]]`: `(path, message)`.
  - `month_marks.missing_months(text: str, block: dict) -> list[str]`: labels of rows 1–12 not mentioned.
  - `validation._check_caveats(draft)`, `_check_health(draft, key)` and `_check_citations(draft, catalog, groups)`, split out of `_check_general` and used by both modes.

- [ ] **Step 1: Write the failing tests.** Use the zi chart for 2027. Its marks: 5월 money caution, 6월 money/health/love caution, 8월 money and love good, 9월 money good and work caution, 2월 work good; health has no good month.

```python
def test_valid_yearly_draft_passes(): ...
def test_direct_mark_mismatch():      assert "MONTH_MARK_MISMATCH" in check(monthly_extra="6월은 재물 기회인 달이다.")
def test_direct_mark_match():         assert check(monthly_extra="8월: 재물 기회, 일 보통.") == []
def test_heading_carries_the_month():                                   # Review Focus 2
    assert check(monthly_extra="### 6월\n재물 주의 · 건강 주의") == []
    assert "MONTH_MARK_MISMATCH" in check(monthly_extra="### 6월\n재물 기회")
def test_table_rows_are_checked():
    assert check(monthly_extra="| 9월 | 기회 | 주의 | 보통 | 보통 |") == []
    assert "MONTH_MARK_MISMATCH" in check(monthly_extra="| 9월 | 주의 | 주의 | 보통 | 보통 |")
def test_topic_section_months():
    assert check(money_extra="기회인 달은 8~10월이다.") == []           # ranges expand
    assert "MONTH_MARK_MISMATCH" in check(money_extra="기회인 달은 6월이다.")
    assert "MONTH_MARK_MISMATCH" in check(money_extra="주의할 달은 8월이다.")
def test_mixed_and_negated_sentences():                                # Review Focus 3
    assert check(monthly_extra="8월은 재물 기회지만 건강은 보통이다.") == []
    assert check(money_extra="6월은 기회인 달이 아니다.") == []
def test_no_good_month_can_be_said():                                  # Review Focus 4
    assert check(year_health_extra="올해 건강은 두드러진 달이 없다.") == []
def test_january_means_the_target_year():                              # Review Focus 1
    assert mentioned_months("1월과 다음 해 1월, 2028년 1월", BLOCK) == [0, 12, 12]
def test_words_that_are_not_months():
    assert mentioned_months("3개월 동안, 음력 5월, 6월생", BLOCK) == []
def test_months_missing():            # monthly without 11월 → ["MONTHS_MISSING"], message names 11월
def test_citations_caveats_health():  # each of the three groups, blank caveats, a health text without disclaimer
```

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
  - A month token is `(다음 해|YYYY년)? N월`. Skip it after 음력 or before 생. "a~b월" and "a월~b월" expand. A year other than the target or the next is ignored.
  - Work line by line, then by sentence. A line that is a heading, or starts with a month, sets the current month for later lines without one.
  - Direct marks: topic label (재물, 일, 건강, 연애; optional 운 and particle, not inside another word) followed by 기회, 안정, 보통 or 주의. Checked when exactly one month applies.
  - Table rows: first cell one month, then four mark cells in TOPICS order.
  - Topic sections (money, work, year_health → health, love): good phrases "기회인 달", "좋은 달", "유리한 달", "안정적인 달"; caution phrases "주의할 달", "조심할 달", "주의가 필요한 달". Skip sentences with both kinds or with a negation. A direct-mark check on the same sentence is not repeated.
  - One error per section and message; the message gives the server's mark in Korean.
- [ ] **Step 4: Run** the file and `tests/unit` → PASS (general validation unchanged).
- [ ] **Step 5: Commit** `feat(yearly): reject reports that contradict the month marks`.

### Task 5: Report rendering, listing, MCP and docs

**Files:** Modify `src/fateweave/services/reports.py`, `src/fateweave/mcp/server.py`, `README.md`, `tests/integration/helpers.py`; Test `tests/integration/test_e2e_flow.py`, `tests/integration/test_reports.py`, `tests/integration/test_mcp.py`

**Interfaces:**
- Produces: Markdown title `# {year}년 신년운세 리포트`; a table headed `### 월별 표시 (서버 계산)` right after the `monthly` section with columns 달·기간·재물·일·건강·연애; `ReportView.target_year` and `ReportSummary.target_year` (`int | None`, null for other modes); MCP `prepare_analysis(..., target_year: int | None = None)`.

- [ ] **Step 1: Write the failing tests.**
  - e2e: a yearly report finalizes with clock 2026-12-31. The title says 2027, the table has 13 rows, and its marks equal the block. A correction (version 2) keeps the table.
  - reports: listing by mode `yearly` returns `target_year` 2027; an individual report returns null; an unknown mode's error text names all four modes.
  - mcp: the tool schema has `target_year` and mode `yearly`; the instructions contain "yearly 필수 sections", "target_year", `MONTH_MARK_MISMATCH` and the one-time offer after a general report.
  - `helpers.valid_draft` supports yearly: the citations, a caveat, the health disclaimer, and all twelve months in `monthly`.
- [ ] **Step 2: Run** `tests/integration` → FAIL.
- [ ] **Step 3: Implement.** The renderer reads `prepared.assessments["year_luck"]`. Update the README rules section and set the spec status to 구현 완료.
- [ ] **Step 4: Run** `uv run ruff check .` and all tests → PASS.
- [ ] **Step 5: Commit** `feat(yearly): render, list and expose the yearly report`. After the whole-branch review, open one PR. After merge, confirm the Deploy log shows migration 0003 and "connector URL ok".
