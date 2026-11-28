"""add_extra_data_to_jsonb_obj_check

Revision ID: a6b1dafcdf4e
Revises: 0002
Create Date: 2026-11-29 00:44:12.246570

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a6b1dafcdf4e"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Drop the existing ck_run_jsonb_obj constraint
    op.execute("ALTER TABLE analysis_runs DROP CONSTRAINT IF EXISTS ck_run_jsonb_obj")
    # Recreate it with extra_data included
    op.execute("""
        ALTER TABLE analysis_runs ADD CONSTRAINT ck_run_jsonb_obj
        CHECK (jsonb_typeof(risk_profile) = 'object'
               AND jsonb_typeof(score_breakdown) = 'object'
               AND jsonb_typeof(checkpoint) = 'object'
               AND jsonb_typeof(config_snapshot) = 'object'
               AND jsonb_typeof(extra_data) = 'object')
    """)


def downgrade() -> None:
    # Drop the constraint with extra_data
    op.execute("ALTER TABLE analysis_runs DROP CONSTRAINT IF EXISTS ck_run_jsonb_obj")
    # Recreate the original constraint without extra_data
    op.execute("""
        ALTER TABLE analysis_runs ADD CONSTRAINT ck_run_jsonb_obj
        CHECK (jsonb_typeof(risk_profile) = 'object'
               AND jsonb_typeof(score_breakdown) = 'object'
               AND jsonb_typeof(checkpoint) = 'object'
               AND jsonb_typeof(config_snapshot) = 'object')
    """)
