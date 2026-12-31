"""Deterministic end-to-end report workflow: no LLM, no network, synthetic births only.

The real Claude chat / ChatGPT handoff is a manual acceptance checklist (scripts/acceptance.md).
"""

import re
import uuid
from datetime import date, time

from helpers import invalid_draft, run_deterministic_e2e, valid_draft
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from fateweave.domain.yearly import TOPICS, mark_ko
from fateweave.models.inputs import BirthProfileInput
from fateweave.services.analysis import AnalysisService
from fateweave.services.reports import ReportService
from fateweave.storage.db import make_sessionmaker

EVIDENCE_ID = re.compile(r"E-[A-Za-z0-9]+-[A-Za-z0-9_]+-[0-9a-f]{8}")


def _births(mode: str) -> list[BirthProfileInput]:
    first = BirthProfileInput(
        birth_date="1990-01-01",
        calendar="solar",
        birth_time=time(9, 0),
        gender_for_daewoon="female",
        longitude=127.0,
    )
    if mode != "couple":
        return [first]
    second = BirthProfileInput(
        birth_date="1992-05-15",
        calendar="solar",
        birth_time=None,
        gender_for_daewoon="male",
        longitude=127.0,
    )
    return [first, second]


async def _count(engine: AsyncEngine, table: str) -> int:
    async with engine.connect() as conn:
        return (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()


async def test_individual_complete_without_external_llm(engine: AsyncEngine):
    report_id = await run_deterministic_e2e(engine, "individual", _births("individual"))
    assert isinstance(report_id, uuid.UUID)
    assert await _count(engine, "report_versions") == 1


async def test_couple_complete_without_external_llm(engine: AsyncEngine):
    report_id = await run_deterministic_e2e(engine, "couple", _births("couple"))
    assert isinstance(report_id, uuid.UUID)
    assert await _count(engine, "report_versions") == 1


async def test_general_complete_without_external_llm(engine: AsyncEngine):
    report_id = await run_deterministic_e2e(engine, "general", _births("general"))
    view = await ReportService(make_sessionmaker(engine)).get_report(report_id)
    md = view.content
    assert md.startswith("# 종합 사주 리포트")
    headings = ["핵심 요약", "타고난 성향과 기질", "직업과 적성", "재물운", "건강 체질",
                "인간관계와 가족", "연애와 결혼", "대운으로 본 인생 흐름",
                "올해와 가까운 몇 년"]  # fmt: skip
    positions = [md.index(f"## {h}") for h in headings]
    assert positions == sorted(positions)
    assert view.scoring_versions == {}


async def test_yearly_complete_without_external_llm(engine: AsyncEngine):
    report_id = await run_deterministic_e2e(engine, "yearly", _births("yearly"))
    sessionmaker = make_sessionmaker(engine)
    reports = ReportService(sessionmaker)
    view = await reports.get_report(report_id)
    prepared = await AnalysisService(sessionmaker).get_prepared(view.analysis_id)
    assert prepared is not None
    md = view.content
    assert isinstance(md, str) and md.startswith("# 2027년 신년운세 리포트")
    assert view.target_year == 2027 and "- year_luck_version: year-luck-v1" in md

    # The server's own table follows the monthly section and equals the stored marks.
    table = md.split("### 월별 표시 (서버 계산)")[1].split("\n## ")[0]
    assert md.index("## 월별 흐름") < md.index("### 월별 표시") < md.index("## 주장 목록")
    rows = [
        [c.strip() for c in line.strip("|").split("|")]
        for line in table.splitlines()
        if line.startswith("|")
    ]
    assert rows[0] == ["달", "기간", "재물", "일", "건강", "연애"]
    months = prepared.assessments["year_luck"]["months"]
    assert len(rows) == 2 + 13
    for row, month in zip(rows[2:], months, strict=True):
        assert row[0].startswith(month["label"])
        assert row[2:] == [mark_ko(t, month["marks"][t]) for t in TOPICS]
    assert "지난해 기운" in rows[2][0] and "1월 5일~2월 3일" in rows[2][1]

    draft = valid_draft(prepared, caveats=["고쳐 쓴 주의사항이다."])
    await reports.create_correction(report_id, draft, "문구 정정")
    corrected = await reports.get_report(report_id)
    assert corrected.version == 2 and "### 월별 표시 (서버 계산)" in str(corrected.content)


async def test_invalid_report_leaves_prepared_state(engine: AsyncEngine):
    """An invalid draft stores no report. Per Task 9 semantics the run is marked
    VALIDATION_FAILED (error list + attempt count recorded) rather than staying PREPARED;
    it is never FINALIZED, and a later valid draft can still finalize it."""
    sessionmaker = make_sessionmaker(engine)
    prepared = await AnalysisService(
        sessionmaker, clock=lambda: date(2026, 10, 25)
    ).prepare_analysis("individual", _births("individual"))
    reports = ReportService(sessionmaker)

    result = await reports.finalize_report(
        prepared.analysis_id, invalid_draft(prepared), "e2e-invalid"
    )
    assert result.status == "VALIDATION_FAILED" and result.validation_errors
    assert result.report_id is None
    assert await _count(engine, "report_versions") == 0
    async with engine.connect() as conn:
        status, attempts = (
            await conn.execute(
                text("SELECT status, attempt_count FROM analysis_runs WHERE id = :i"),
                {"i": prepared.analysis_id},
            )
        ).one()
    assert status == "VALIDATION_FAILED" and attempts == 1

    ok = await reports.finalize_report(prepared.analysis_id, valid_draft(prepared), "e2e-valid")
    assert ok.status == "FINALIZED"


async def test_chatgpt_export_has_no_broken_evidence_refs(engine: AsyncEngine):
    for mode in ("individual", "couple"):
        report_id = await run_deterministic_e2e(engine, mode, _births(mode))
        sessionmaker = make_sessionmaker(engine)
        view = await ReportService(sessionmaker).get_report(report_id, format="markdown")
        assert isinstance(view.content, str)
        prepared = await AnalysisService(sessionmaker).get_prepared(view.analysis_id)
        assert prepared is not None
        catalog = {e.id for e in prepared.evidence_catalog}

        _, _, appendix = view.content.partition("## 부록: 인용 근거")
        assert appendix, "markdown has an evidence appendix"
        appendix_ids = set(re.findall(r"^### (E-\S+)$", appendix, flags=re.M))
        referenced = set(EVIDENCE_ID.findall(view.content))
        assert referenced, "markdown cites evidence"
        assert referenced <= catalog, f"{mode}: unknown evidence ids {referenced - catalog}"
        assert referenced <= appendix_ids, f"{mode}: ids missing from appendix"
