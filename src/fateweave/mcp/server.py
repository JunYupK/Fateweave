"""The five Fateweave tools as an MCP 2.x server (MCPServer), plus Claude-facing instructions.

Service errors become tool errors whose text is "<CODE>: <message>" (those messages are already
free of birth data and report text). FinalizeResult statuses such as VALIDATION_FAILED are normal
structured results. Anything unexpected becomes a generic tool error: no traceback, no data.
"""

import logging
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Literal

from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import ValidationError

from fateweave.domain.validation import REQUIRED_SECTIONS
from fateweave.models.facts import Mode, PreparedAnalysis
from fateweave.models.inputs import BirthProfileInput, QuestionRequest, TopicKey
from fateweave.models.reports import ReportDraft
from fateweave.services.analysis import AnalysisError, AnalysisService
from fateweave.services.reports import (
    AlternativeView,
    FinalizeResult,
    ReportError,
    ReportService,
    ReportSummary,
    ReportView,
)

log = logging.getLogger(__name__)

SERVER_NAME = "fateweave"
PROMPT_NAME = "fateweave_report_workflow"


@dataclass
class ServiceContainer:
    analysis: AnalysisService
    reports: ReportService


def _sections(mode: str) -> str:
    return ", ".join(f"`{name}`" for name in REQUIRED_SECTIONS[mode])


WORKFLOW_KO = f"""\
Fateweave는 전통 명리(myeongri) 해석으로 결혼 사주(individual), 커플 궁합(couple), 종합 \
사주(general), 신년운세(yearly) 리포트와 고민 질문 답변(question)을 만듭니다. \
이것은 전통 해석이지 예측(prediction)이나 검증된 확률이 아닙니다.

작업 순서 (workflow):
1. `prepare_analysis`를 호출한다 (`couple`만 profile 2개, `question`은 아래 참고, 나머지는 1개). \
`yearly`는 볼 연도를 `target_year`로 넘긴다. 사용자가 연도를 말하지 않으면 생략한다\
(10~12월에는 다음 해, 그 밖에는 올해). 응답의 \
`analysis_id`, `facts`, `evidence_catalog`, `assessments`, `missing_data`만 \
근거로 쓴다.
2. 전체 `ReportDraft`를 작성한다 (schema_version `report-v1`). 응답의 `writing_guide`가 \
섹션별로 다룰 내용, 최소 분량(min_chars), 문체 규칙을 정한다. 반드시 따른다(아래 작성 규칙 참고).
3. 새 `idempotency_key`(예: UUID)로 `finalize_report`를 호출한다. 같은 draft를 재시도할 때만 \
같은 키를 다시 쓴다.
4. 응답 `status`가 `FINALIZED`일 때에만 사용자에게 "저장되었다"고 말하고 `report_id`를 알려준다. \
그 전에는 저장되었다고 말하지 않는다. individual 리포트가 FINALIZED되면, 같은 생년월일로 \
종합 사주(mode `general`)도 볼지 사용자에게 한 번 제안한다. general 리포트가 FINALIZED되면 \
신년운세(mode `yearly`)도 볼지 한 번 제안한다. 이미 제안했거나 본 것은 다시 권하지 않는다.
5. `VALIDATION_FAILED`이면 `validation_errors`를 보고 draft를 고쳐 새 `idempotency_key`로 \
다시 `finalize_report`를 호출한다. `REPORT_CONFLICT`/`IDEMPOTENCY_CONFLICT`는 이미 저장된 \
리포트가 있다는 뜻이니 `get_report`/`list_reports`로 확인한다.
6. 이후 대화(follow-up)에서는 기억에 의존하지 말고 `get_report`로 저장된 리포트를 불러와 답한다. \
자기 고민을 물으면 아래 고민 질문을 따른다. \
`list_reports`로 목록을 찾고, 다른 학파(school)의 해석은 `add_alternative_interpretation`으로 \
기준 리포트와 별도로 기록한다.

고민 질문 (mode `question`):
- 사용자가 자기 고민을 물으면 `topic`과 `question`(사용자의 말 그대로, 200자 이내)을 넘겨 같은 \
순서로 답하고 저장한다. topic: 이직·퇴사·승진 `job_change`, 회사냐 내 일이냐 `work_style`, 돈이 \
들어오고 나가는 때 `money_timing`, 돈이 안 모이는 이유 `money_habit`, 연애 흐름 `love_outlook`, \
이 사람과 결혼 `marry_partner`(두 사람), 가족·상사와의 갈등 `relation_conflict`, 요즘 안 풀리는 \
이유 `slump`.
- 저장된 리포트가 있으면 `report_id`로 묻고 생년월일을 다시 묻지 않는다. 두 사람 리포트에서 한 \
사람의 고민이면 `person`(A 또는 B)을 정하고, 모르면 사용자에게 묻는다. `marry_partner`를 개인 \
리포트에서 물으면 상대만 `profiles`에 넣는다.
- 용어 뜻, 리포트 내용 확인처럼 가벼운 물음이나 위 주제가 아닌 고민은 저장하지 않고 바로 답한다.
- 답하지 않는 것: 다른 사람의 마음과 재회 여부(사주로 알 수 없다고 말하고, 원하면 `love_outlook`), \
합격·당첨, 투자 종목과 사고파는 시점, 병·수술·임신·수명(이유를 한 줄로, 몸의 문제는 의료진 권유).
- 스스로를 해치고 싶다는 말이 있으면 사주를 보지 않고 곁의 사람과 자살예방상담전화 109를 \
먼저 권한다.

## 작성 규칙 (2번 보충. 자세한 것은 응답의 writing_guide)
- individual 필수 sections: {_sections("individual")}
- couple 필수 sections: {_sections("couple")}
- general 필수 sections: {_sections("general")} (mode `general` = 종합 사주, profile 1개)
- yearly 필수 sections: {_sections("yearly")} (mode `yearly` = 신년운세, profile 1개)
- question 필수 sections: {_sections("question")}
- 섹션이 `min_chars`보다 짧으면 `SECTION_TOO_SHORT`, 한자가 섹션의 1%를 넘으면 \
`HANJA_HEAVY`가 된다. 명리 용어(십성·간지·12운성·신살 이름 등)는 쓰지 않고 \
`writing_guide.plain_terms`의 뜻으로 쓴다. '천간 무토가 상관이라' 대신 '겉으로 드러나는 \
기운이 틀을 깨는 표현력이라'처럼 쓴다. 용어가 섹션 300자당 1개를 넘으면 `JARGON_HEAVY`가 된다.
- 해석 깊이: 신강약(STRENGTH: 두 관법과 종합 판정), 외격(SPECIAL_STRUCTURE), 용신 후보\
(YONGSIN·JOHU), 지장간·12운성, 신살(SINSAL), 배우자성(SPOUSE_STAR)과 배우자궁을 모두 활용하고, \
학파 의존 판단은 방법론을 밝힌다. 외격이 성립하지 않으면 종격 해석을 하지 않는다.
- 결혼 시기: DAEWOON_FLOW로 10년 구간을, YEAR_TIMING(커플은 COUPLE_TIMING)으로 연도별 \
표와 신호 점수 순위를, MONTH_TIMING으로 유력 월을, LIFE_TIMING으로 20~50세 대운별 상위 연도를 \
구체적으로 쓴다. 커플의 공통 유리 시기는 COUPLE_TIMING_OVERLAP·COUPLE_LIFE_TIMING의 후보만 \
제시하고, 후보가 없으면 없다고 쓴다. 신호 점수는 확률이 아니다. 해당 timing evidence를 \
인용하는 claim이 최소 1개 필요하다.
- 궁합 지수(couple): 응답의 `assessments.compatibility`와 COMPAT_SCORE·COMPAT_COMPONENT \
evidence로 총점·등급·네 영역 점수와 근거를 쓴다. 궁합 지수는 해석 지수이지 확률이 아니다. \
COMPAT_SCORE를 인용하고 computed_values에 score를 적은 computed claim이 1개 필요하다. 본문의 \
점수가 서버 값과 다르면 `SCORE_MISMATCH`, 공통 후보가 아닌 해를 공통 유리 시기·최적의 해로 \
쓰면 `TIMING_NOT_CANDIDATE`가 된다.
- 종합 사주(general): 성향·직업·인간관계 섹션을 가장 깊게, 기운 → 일상 → 장단점 순으로 쓴다. \
TEN_GOD_DISTRIBUTION, APTITUDE_CUES, KINSHIP 또는 PALACES, LUCK_FLOW, SPOUSE_PALACE 또는 \
SPOUSE_STAR를 각각 인용하는 claim이 필요하다. 한계는 `caveats`에 한 번 쓴다(없으면 \
`MISSING_CAVEATS`). 건강은 전통 체질론이며 진단이 아니라는 문장과 의료진 상담 문장을 넣고 \
병명·약 이름은 쓰지 않는다. 연애와 결혼(love_marriage)은 성향·매력·맞는 배우자·인연이 강해지는 \
10년 구간까지 쓰고, 결혼 시기 연도는 쓰지 않고 결혼 리포트를 권한다.
- 신년운세(yearly): 한 해와 달마다의 재물·일·건강·연애 표시(기회·보통·주의, 건강은 \
안정·보통·주의)는 `assessments.year_luck`의 값을 그대로 쓴다. 다르게 쓰면 \
`MONTH_MARK_MISMATCH`가 된다. 주제별 섹션에서는 '기회인 달', '주의할 달'로 부르고, 없으면 \
'두드러진 달이 없다'고 쓴다. '1월'은 그 해 1월(아직 지난해 기운), 마지막 달은 '다음 해 1월'이다. \
monthly에 열두 달이 다 없으면 `MONTHS_MISSING`이 된다. 저장된 리포트에는 서버가 월별 표를 붙인다. \
YEAR_LUCK, MONTH_LUCK, TEN_GOD_DISTRIBUTION을 각각 인용하고, 건강 문장과 `caveats`는 general과 \
같은 규칙을 따른다. 투자 상품이나 수술 날짜를 권하지 않는다.
- 고민 질문(question): 결정을 대신하지 않고 좋게 볼 점과 걸리는 점을 함께 쓴다. answer에 \
'무조건', '틀림없이', '100%'를 쓰면 `VERDICT_STATED`가 된다. 달과 해의 표시는 \
`assessments.month_luck`(이번 달부터 12개월)의 값을 그대로 쓰고, 지난 달을 권하지 않는다.
- kind `computed` claim은 `evidence_catalog`의 evidence ID(`evidence_ids`)를 인용하고, \
`computed_values`에 해당 evidence `operands`의 값을 그대로 적는다 (한자·한글 표기 모두 허용).
- draft에는 `evidence_catalog`의 evidence ID를 인용하는 kind `computed` claim이 최소 1개 \
반드시 있어야 한다 (at least one structured computed claim citing server evidence). 없으면 \
`VALIDATION_FAILED`가 된다.
- 해석적 판단은 kind `interpretation` claim으로 분리하고 evidence ID를 인용한다.
- 결혼 확률·퍼센트(probability)나 O/X 판정을 절대 쓰지 않는다. 출생 시각 미상이나 \
경계(boundary) 불확실성은 limitations와 caveats에 한 번 밝힌다 \
(general, yearly, question은 caveats에만).
"""


def _tool_error(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


_BAD_QUESTION = (
    "topic and question (1..200 characters) are required for, and only for, mode question"
)


def _question_request(
    topic: TopicKey | None,
    question: str | None,
    report_id: uuid.UUID | None,
    person: Literal["A", "B"] | None,
) -> QuestionRequest | None:
    """The question of a prepare_analysis call; these errors never repeat what was asked."""
    if topic is None and question is None and report_id is None and person is None:
        return None
    try:
        return QuestionRequest.model_validate(
            {"topic": topic, "question": question, "report_id": report_id, "person": person}
        )
    except ValidationError:
        raise AnalysisError("INVALID_INPUT", _BAD_QUESTION) from None


async def _guard[T](tool: str, call: Awaitable[T]) -> T | CallToolResult:
    """Await a service call; map failures to an is_error result with exactly "<CODE>: <message>".

    Returning a CallToolResult (rather than raising ToolError, which the SDK prefixes with
    "Error executing tool <name>: ") keeps the text exact; the SDK passes it through unchanged.
    """
    try:
        return await call
    except (AnalysisError, ReportError) as exc:
        return _tool_error(f"{exc.code}: {exc.message}")
    except Exception as exc:
        log.error("tool %s failed unexpectedly: %s", tool, type(exc).__name__)
        return _tool_error("INTERNAL_ERROR: the request could not be completed")


def create_mcp_server(services: ServiceContainer) -> MCPServer:
    server = MCPServer(
        name=SERVER_NAME,
        title="Fateweave",
        instructions=WORKFLOW_KO,
    )

    @server.tool(
        title="Prepare saju analysis",
        annotations=ToolAnnotations(
            title="Prepare saju analysis",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    )
    async def prepare_analysis(
        mode: Mode,
        profiles: list[BirthProfileInput] = [],  # noqa: B006 (never mutated)
        horizon_years: int = 10,
        target_year: int | None = None,
        topic: TopicKey | None = None,
        question: str | None = None,
        report_id: uuid.UUID | None = None,
        person: Literal["A", "B"] | None = None,
    ) -> PreparedAnalysis:
        """Compute the chart(s) and evidence catalog; store a PREPARED snapshot (not a report).

        Call first. Write the full ReportDraft only from the returned facts/evidence_catalog.
        target_year is only for mode "yearly" (default: next year from October, else this year).

        Mode "question" answers one personal question; topic and question (the user's own words)
        are required. Topics: job_change, work_style, money_timing, money_habit, love_outlook,
        marry_partner (two people), relation_conflict, slump. When a saved report exists, pass its
        report_id and leave profiles empty: stored birth data is reused, so do not ask for it
        again. person (A or B) says whose question it is when that report is about two people. For
        marry_partner from a one-person report, put only the partner in profiles.
        """

        async def prepare() -> PreparedAnalysis:
            inquiry = _question_request(topic, question, report_id, person)
            return await services.analysis.prepare_analysis(
                mode, profiles, horizon_years, target_year, inquiry
            )

        return await _guard("prepare_analysis", prepare())

    @server.tool(
        title="Finalize report",
        annotations=ToolAnnotations(
            title="Finalize report",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def finalize_report(
        analysis_id: uuid.UUID, draft: ReportDraft, idempotency_key: str
    ) -> FinalizeResult:
        """Validate the draft against the snapshot and save it as canonical report v1.

        The report is saved only when status is FINALIZED. On VALIDATION_FAILED, fix the draft
        using validation_errors and retry with a fresh idempotency_key.
        """
        return await _guard(
            "finalize_report",
            services.reports.finalize_report(analysis_id, draft, idempotency_key),
        )

    @server.tool(
        title="Get report",
        annotations=ToolAnnotations(title="Get report", read_only_hint=True, open_world_hint=False),
    )
    async def get_report(
        report_id: uuid.UUID,
        version: int | None = None,
        format: Literal["markdown", "json"] = "markdown",
    ) -> ReportView:
        """Load a saved report (latest version by default). Use for every follow-up question."""
        return await _guard("get_report", services.reports.get_report(report_id, version, format))

    @server.tool(
        title="List reports",
        annotations=ToolAnnotations(
            title="List reports", read_only_hint=True, open_world_hint=False
        ),
    )
    async def list_reports(mode: Mode | None = None, limit: int = 20) -> list[ReportSummary]:
        """List saved reports, newest first (no birth data)."""
        return await _guard("list_reports", services.reports.list_reports(mode, limit))

    @server.tool(
        title="Add alternative interpretation",
        annotations=ToolAnnotations(
            title="Add alternative interpretation",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        ),
    )
    async def add_alternative_interpretation(
        report_id: uuid.UUID, school: str, content: str, evidence_refs: list[str]
    ) -> AlternativeView:
        """Record another school's interpretation, kept separate from the canonical report."""
        return await _guard(
            "add_alternative_interpretation",
            services.reports.add_alternative_interpretation(
                report_id, school, content, evidence_refs
            ),
        )

    @server.prompt(
        name=PROMPT_NAME,
        title="Fateweave report workflow",
        description="prepare → full draft with evidence IDs → finalize → claim saved only after "
        "FINALIZED",
    )
    def fateweave_report_workflow() -> str:
        return WORKFLOW_KO

    return server
