"""add_missing_columns

Revision ID: 0002
Revises: b501cc4b007b
Create Date: 2026-11-27

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision = "0002"
down_revision = "b501cc4b007b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add extra_data column to analysis_runs (JSONB, not null, default {})
    # This column exists in the SQLAlchemy model but was missing from the initial schema
    op.add_column(
        "analysis_runs",
        sa.Column(
            "extra_data", JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )

    # Add base_sha column to pull_requests (nullable text)
    # This column exists in the SQLAlchemy model but was missing from the initial schema
    op.add_column(
        "pull_requests",
        sa.Column("base_sha", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analysis_runs", "extra_data")
    op.drop_column("pull_requests", "base_sha")
