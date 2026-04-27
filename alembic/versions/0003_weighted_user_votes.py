"""Add user vote weights.

Revision ID: 0003_weighted_user_votes
Revises: 0002_phase_2_users_similarity
Create Date: 2026-04-25
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0003_weighted_user_votes"
down_revision = "0002_phase_2_users_similarity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_votes",
        sa.Column("weight", sa.Float(), server_default="1.0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("user_votes", "weight")
