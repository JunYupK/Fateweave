"""analysis mode question (고민 질문 답변)

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

_NAME = "ck_analysis_runs_mode"


def upgrade() -> None:
    op.drop_constraint(_NAME, "analysis_runs", type_="check")
    op.create_check_constraint(
        _NAME,
        "analysis_runs",
        "mode IN ('individual','couple','general','yearly','question')",
    )


def downgrade() -> None:
    # Fails while question analyses exist: purge them first (they cannot be represented).
    op.drop_constraint(_NAME, "analysis_runs", type_="check")
    op.create_check_constraint(
        _NAME, "analysis_runs", "mode IN ('individual','couple','general','yearly')"
    )
