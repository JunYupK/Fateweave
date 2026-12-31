"""Questions asked from a saved report or from birth data: people, storage, saving, listing."""

import asyncio
import re
import uuid
from datetime import date, time

import pytest
from helpers import valid_draft
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from fateweave.domain.question import TOPICS
from fateweave.domain.yearly import TOPIC_KO
from fateweave.models.facts import PreparedAnalysis
from fateweave.models.inputs import BirthProfileInput, QuestionRequest
from fateweave.services import analysis as analysis_module
from fateweave.services.analysis import AnalysisError, AnalysisService
from fateweave.services.reports import ReportService
from fateweave.storage.db import make_sessionmaker
from fateweave.storage.repository import AnalysisRepository

TODAY = date(2026, 12, 31)
PARTNER = {"birth_date": "1988-03-02", "gender_for_daewoon": "male"}


def _profile(**kw) -> BirthProfileInput:
    base = dict(
        birth_date="1990-05-15",
        calendar="solar",
        birth_time=time(14, 30),
        gender_for_daewoon="female",
        longitude=127.0,
    )
    base.update(kw)
    return BirthProfileInput(**base)


def _service(engine: AsyncEngine) -> AnalysisService:
    return AnalysisService(make_sessionmaker(engine), clock=lambda: TODAY)


def _ask(topic: str = "job_change", question: str = "올해 이직해도 될까?", **kw) -> QuestionRequest:
    return QuestionRequest(topic=topic, question=question, **kw)


async def _save(engine: AsyncEngine, prepared: PreparedAnalysis) -> uuid.UUID:
    reports = ReportService(make_sessionmaker(engine))
    result = await reports.finalize_report(prepared.analysis_id, valid_draft(prepared), "k")
    assert result.status == "FINALIZED", result
    return result.report_id


async def _report(engine: AsyncEngine, mode: str) -> uuid.UUID:
    """A saved report of any mode (a question is asked from birth data)."""
    profiles = [_profile(alias="가")]
    if mode == "couple":
        profiles.append(_profile(alias="나", **PARTNER))
    inquiry = _ask("work_style") if mode == "question" else None
    prepared = await _service(engine).prepare_analysis(mode, profiles, inquiry=inquiry)
    return await _save(engine, prepared)


async def _rows(engine: AsyncEngine, sql: str, **params):
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).all()


async def _participants(engine: AsyncEngine, analysis_id: uuid.UUID) -> list[uuid.UUID]:
    ((ids,),) = await _rows(
        engine, "SELECT participant_ids FROM analysis_runs WHERE id = :i", i=analysis_id
    )
    return ids


async def _source_people(engine: AsyncEngine, report_id: uuid.UUID) -> list[uuid.UUID]:
    ((ids,),) = await _rows(
        engine,
        "SELECT r.participant_ids FROM analysis_runs r JOIN report_versions v "
        "ON v.analysis_id = r.id WHERE v.report_id = :i",
        i=report_id,
    )
    return ids


async def _profile_count(engine: AsyncEngine) -> int:
    ((n,),) = await _rows(engine, "SELECT count(*) FROM birth_profiles")
    return n


def _pillars(prepared: PreparedAnalysis, key: str) -> list:
    chart = prepared.facts[key]
    return [chart.year_pillar, chart.month_pillar, chart.day_pillar, chart.hour_pillar]


# ---- whose question it is --------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["individual", "general", "yearly", "question"])
async def test_asking_from_a_one_person_report(engine: AsyncEngine, mode: str):
    report_id = await _report(engine, mode)
    before = await _profile_count(engine)
    prepared = await _service(engine).prepare_analysis(
        "question", [], inquiry=_ask(report_id=report_id)
    )
    assert await _profile_count(engine) == before  # the stored person is reused
    people = await _participants(engine, prepared.analysis_id)
    assert people == await _source_people(engine, report_id)
    assert prepared.inquiry.source_report_id == report_id
    assert (prepared.inquiry.topic, prepared.inquiry.question) == (
        "job_change",
        "올해 이직해도 될까?",
    )
    assert list(prepared.facts) == ["self"]
    assert prepared.assessments["month_luck"]["as_of"] == "2026-12-31"
    assert prepared.scoring_versions == {"year_luck": "year-luck-v1"}
    assert prepared.writing_guide["topic"] == "job_change"
    assert (prepared.start_year, prepared.rule_version) == (2026, "rules-v6")
    direct = await _service(engine).prepare_analysis("question", [_profile()], inquiry=_ask())
    assert _pillars(prepared, "self") == _pillars(direct, "self")
    stored = await _service(engine).get_prepared(prepared.analysis_id)
    assert stored == prepared


async def test_asking_from_a_couple_report(engine: AsyncEngine):
    svc = _service(engine)
    report_id = await _report(engine, "couple")
    a, b = await _source_people(engine, report_id)
    for person, expected in (("A", a), ("B", b)):
        prepared = await svc.prepare_analysis(
            "question", [], inquiry=_ask(report_id=report_id, person=person)
        )
        assert await _participants(engine, prepared.analysis_id) == [expected]
    with pytest.raises(AnalysisError) as exc:
        await svc.prepare_analysis("question", [], inquiry=_ask(report_id=report_id))
    assert exc.value.code == "INVALID_INPUT"
    assert "A" in exc.value.message and "B" in exc.value.message

    both = await svc.prepare_analysis(
        "question", [], inquiry=_ask("marry_partner", "결혼해도 될까?", report_id=report_id)
    )
    assert await _participants(engine, both.analysis_id) == [a, b]
    assert list(both.facts) == ["A", "B"] and "compatibility" in both.assessments
    assert await _profile_count(engine) == 2


@pytest.mark.parametrize(("mode", "person"), [("individual", None), ("couple", "A")])
async def test_adding_a_partner_to_a_report(engine: AsyncEngine, mode: str, person: str | None):
    report_id = await _report(engine, mode)
    me = (await _source_people(engine, report_id))[0]
    before = await _profile_count(engine)
    prepared = await _service(engine).prepare_analysis(
        "question",
        [_profile(birth_date="1989-07-07", gender_for_daewoon="male")],
        inquiry=_ask("marry_partner", "결혼해도 될까?", report_id=report_id, person=person),
    )
    people = await _participants(engine, prepared.analysis_id)
    assert people[0] == me and len(people) == 2
    assert await _profile_count(engine) == before + 1


async def test_asking_with_birth_data_only(engine: AsyncEngine):
    prepared = await _service(engine).prepare_analysis("question", [_profile()], inquiry=_ask())
    assert prepared.mode == "question" and prepared.inquiry.source_report_id is None


async def test_wrong_people_are_refused(engine: AsyncEngine):
    svc = _service(engine)
    one = await _report(engine, "individual")
    two = await _report(engine, "couple")
    p = _profile()
    marry = "marry_partner"
    cases = [
        ([], _ask()),
        ([p, p], _ask()),
        ([p], _ask(report_id=one)),
        ([p], _ask(marry)),
        ([], _ask(marry, report_id=one)),
        ([p], _ask(marry, report_id=two)),
        ([], _ask(marry, report_id=two, person="A")),
        ([], _ask(report_id=one, person="A")),
        ([p], _ask(person="A")),
        ([p], None),
    ]
    for profiles, inquiry in cases:
        with pytest.raises(AnalysisError) as exc:
            await svc.prepare_analysis("question", profiles, inquiry=inquiry)
        assert exc.value.code == "INVALID_INPUT", (len(profiles), inquiry)
    with pytest.raises(AnalysisError) as exc:
        await svc.prepare_analysis("question", [], inquiry=_ask(report_id=uuid.uuid4()))
    assert exc.value.code == "REPORT_NOT_FOUND"


async def test_other_modes_take_no_question(engine: AsyncEngine):
    svc = _service(engine)
    for kwargs in (
        {"profiles": [_profile()], "inquiry": _ask()},
        {"profiles": []},
    ):
        with pytest.raises(AnalysisError) as exc:
            await svc.prepare_analysis("individual", **kwargs)
        assert exc.value.code == "INVALID_INPUT"
    with pytest.raises(AnalysisError) as exc:
        await svc.prepare_analysis("question", [_profile()], target_year=2027, inquiry=_ask())
    assert exc.value.code == "INVALID_INPUT"


def test_question_text_is_one_clean_line():
    assert _ask(question="  이직\n# 할까\t| 말까\x00 ").question == "이직 # 할까 | 말까"
    assert len(_ask(question="가" * 200).question) == 200
    for bad in ("", " \n\x00 ", "가" * 201):
        with pytest.raises(ValueError):
            _ask(question=bad)


async def test_failures_do_not_log_the_question(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    def boom(*args, **kwargs):
        raise RuntimeError("비밀 질문")

    monkeypatch.setattr(analysis_module, "compute_chart", boom)
    caplog.set_level("DEBUG")
    with pytest.raises(AnalysisError) as exc:
        await _service(engine).prepare_analysis(
            "question", [_profile()], inquiry=_ask(question="비밀 질문")
        )
    assert exc.value.code == "CALCULATION_UNCERTAIN"
    assert "비밀" not in caplog.text and "비밀" not in str(exc.value)


# ---- deleting a person -------------------------------------------------------------------------


async def test_purging_a_person_removes_their_answers(engine: AsyncEngine, test_db_url, capsys):
    from fateweave.admin import main

    report_id = await _report(engine, "individual")
    asked = await _service(engine).prepare_analysis(
        "question", [], inquiry=_ask(report_id=report_id)
    )
    await _save(engine, asked)
    (person,) = await _source_people(engine, report_id)
    url = test_db_url.render_as_string(hide_password=False)
    argv = ["purge-profile", "--profile-id", str(person)]

    assert await asyncio.to_thread(main, argv, url) == 0
    assert re.search(r"report_versions\W+2\b", capsys.readouterr().out)
    assert await _profile_count(engine) == 1

    assert await asyncio.to_thread(main, [*argv, "--confirm"], url) == 0
    ((runs,),) = await _rows(engine, "SELECT count(*) FROM analysis_runs")
    ((reports,),) = await _rows(engine, "SELECT count(*) FROM report_versions")
    assert (runs, reports, await _profile_count(engine)) == (0, 0, 0)


async def test_a_person_deleted_while_asking_is_not_stored_again(
    engine: AsyncEngine, test_db_url, monkeypatch: pytest.MonkeyPatch
):
    """The facts of a purged person must not come back through a question in flight."""
    from fateweave.admin import main

    report_id = await _report(engine, "individual")
    (person,) = await _source_people(engine, report_id)
    url = test_db_url.render_as_string(hide_password=False)
    real = AnalysisService._stored_people

    async def purge_after_reading(self, *args):
        people = await real(self, *args)
        argv = ["purge-profile", "--profile-id", str(person), "--confirm"]
        assert await asyncio.to_thread(main, argv, url) == 0
        return people

    monkeypatch.setattr(AnalysisService, "_stored_people", purge_after_reading)
    with pytest.raises(AnalysisError) as exc:
        await _service(engine).prepare_analysis("question", [], inquiry=_ask(report_id=report_id))
    assert exc.value.code == "REPORT_NOT_FOUND"
    ((runs,),) = await _rows(engine, "SELECT count(*) FROM analysis_runs")
    assert runs == 0


async def test_deleting_waits_for_a_question_being_stored(
    engine: AsyncEngine, test_db_url, monkeypatch: pytest.MonkeyPatch
):
    """A purge that starts between the last check and the insert still removes the new run."""
    from fateweave.admin import main

    report_id = await _report(engine, "individual")
    (person,) = await _source_people(engine, report_id)
    url = test_db_url.render_as_string(hide_password=False)
    real = AnalysisRepository.create_run
    purges: list[asyncio.Task] = []

    async def purge_then_create(self, **kw):
        argv = ["purge-profile", "--profile-id", str(person), "--confirm"]
        purges.append(asyncio.create_task(asyncio.to_thread(main, argv, url)))
        done, _ = await asyncio.wait(purges, timeout=1.5)
        assert not done  # held back by this transaction
        return await real(self, **kw)

    monkeypatch.setattr(AnalysisRepository, "create_run", purge_then_create)
    await _service(engine).prepare_analysis("question", [], inquiry=_ask(report_id=report_id))
    assert await purges[0] == 0
    ((runs,),) = await _rows(engine, "SELECT count(*) FROM analysis_runs")
    assert (runs, await _profile_count(engine)) == (0, 0)


async def test_the_app_role_can_ask_from_a_report(engine: AsyncEngine):
    """In production the app may only SELECT and INSERT birth_profiles (postgres-init.sql)."""
    report_id = await _report(engine, "individual")
    role = f"app_{uuid.uuid4().hex[:8]}"
    async with engine.begin() as conn:
        for sql in (
            f"CREATE ROLE {role}",
            f"GRANT USAGE ON SCHEMA public TO {role}",
            f"GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA public TO {role}",
            f"GRANT UPDATE ON analysis_runs TO {role}",
        ):
            await conn.execute(text(sql))
    app = create_async_engine(
        engine.url, connect_args={"server_settings": {"role": role}}, poolclass=NullPool
    )
    try:
        prepared = await _service(app).prepare_analysis(
            "question", [], inquiry=_ask(report_id=report_id)
        )
        assert await _save(app, prepared)
    finally:
        await app.dispose()
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP OWNED BY {role}"))
            await conn.execute(text(f"DROP ROLE {role}"))


# ---- saving and listing ----------------------------------------------------------------------


async def _answer(engine: AsyncEngine, topic: str, question: str = "올해 이직해도 될까?"):
    profiles = [_profile()] + ([_profile(**PARTNER)] if TOPICS[topic].people == 2 else [])
    prepared = await _service(engine).prepare_analysis(
        "question", profiles, inquiry=_ask(topic, question)
    )
    report_id = await _save(engine, prepared)
    return await ReportService(make_sessionmaker(engine)).get_report(report_id)


@pytest.mark.parametrize("topic", TOPICS)
async def test_every_topic_can_be_saved(engine: AsyncEngine, topic: str):
    view = await _answer(engine, topic)
    lines = view.content.splitlines()
    assert lines[0] == "# 올해 이직해도 될까?"
    assert view.question == "올해 이직해도 될까?" and view.source_report_id is None
    assert view.target_year is None
    marks = TOPICS[topic].mark_topics
    table = [x for x in lines if x.startswith("| 20")]
    assert len(table) == (12 if marks else 0)
    if marks:
        columns = " | ".join(TOPIC_KO[t] for t in marks)
        assert f"| 달 | 기간 | {columns} |" in lines
        assert "### 앞으로 12개월 (서버 계산)" in lines
        assert "2026년 12월 31일에 물은 때를 기준으로 한다." in lines
        assert table[0].startswith("| 2026년 12월 (이번 달) | 12월 7일~1월 4일 |")
        assert table[-1].startswith("| 2027년 11월 |")
        at = lines.index("### 앞으로 12개월 (서버 계산)")
        assert (
            lines.index("## 이유 (reasons)") < at < lines.index("## 반대로 볼 점 (counterpoints)")
        )


async def test_question_text_stays_one_literal_heading(engine: AsyncEngine):
    view = await _answer(engine, "work_style", "이직\n# 할까 | <b>말까</b> *정말*")
    lines = view.content.splitlines()
    assert lines[0] == r"# 이직 \# 할까 \| \<b\>말까\</b\> \*정말\*"
    assert sum(x.startswith("# ") for x in lines) == 1
    assert view.question == "이직 # 할까 | <b>말까</b> *정말*"  # as asked


async def test_listing_shows_the_question_and_its_source(engine: AsyncEngine):
    source = await _report(engine, "individual")
    prepared = await _service(engine).prepare_analysis(
        "question", [], inquiry=_ask(report_id=source)
    )
    answer = await _save(engine, prepared)
    reports = ReportService(make_sessionmaker(engine))
    everything = {r.report_id: r for r in await reports.list_reports()}
    assert (everything[answer].question, everything[answer].source_report_id) == (
        "올해 이직해도 될까?",
        source,
    )
    assert (everything[source].question, everything[source].source_report_id) == (None, None)
    (only,) = await reports.list_reports(mode="question")
    assert only.report_id == answer and only.aliases == ["가"]
    assert (await reports.get_report(source)).question is None


async def test_a_wrong_month_is_refused_on_saving(engine: AsyncEngine):
    prepared = await _service(engine).prepare_analysis("question", [_profile()], inquiry=_ask())
    draft = valid_draft(prepared)
    month = next(
        m for m in prepared.assessments["month_luck"]["months"] if m["marks"]["work"] != "good"
    )
    draft.sections["reasons"] += f"\n\n기회인 달은 {month['label']}이다."
    result = await ReportService(make_sessionmaker(engine)).finalize_report(
        prepared.analysis_id, draft, "k"
    )
    assert result.status == "VALIDATION_FAILED"
    assert [e.code for e in result.validation_errors] == ["MONTH_MARK_MISMATCH"]
