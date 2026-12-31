"""analysis mode yearly (신년운세 리포트)

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_NAME = "ck_analysis_runs_mode"


def upgrade() -> None:
    op.drop_constraint(_NAME, "analysis_runs", type_="check")
    op.create_check_constraint(
        _NAME, "analysis_runs", "mode IN ('individual','couple','general','yearly')"
    )


def downgrade() -> None:
    # Fails while yearly analyses exist: purge them first (they cannot be represented).
    op.drop_constraint(_NAME, "analysis_runs", type_="check")
    op.create_check_constraint(_NAME, "analysis_runs", "mode IN ('individual','couple','general')")
