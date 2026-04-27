"""Add user vote active flag for soft deletes.

Revision ID: 0006_user_vote_active_flag
Revises: 0005_deputy_bio_and_orgaos
Create Date: 2026-04-27 15:00:00.000000
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0006_user_vote_active_flag"
down_revision = "0005_deputy_bio_and_orgaos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_votes",
        sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("user_votes", "active")
