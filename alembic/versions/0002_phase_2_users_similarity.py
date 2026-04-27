"""Add Phase 2 users and user votes.

Revision ID: 0002_phase_2_users_similarity
Revises: 0001_initial
Create Date: 2026-04-25
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002_phase_2_users_similarity"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("auth_subject", sa.String(length=255), nullable=False),
        sa.Column("uf", sa.String(length=2), nullable=True),
        sa.Column(
            "first_login_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("auth_subject", name="uq_users_auth_subject"),
    )
    op.create_index("ix_users_auth_subject", "users", ["auth_subject"])
    op.create_index("ix_users_uf", "users", ["uf"])

    op.create_table(
        "user_votes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("proposition_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["proposition_id"], ["propositions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "proposition_id", name="uq_user_votes_user_proposition"),
    )
    op.create_index("ix_user_votes_proposition_id", "user_votes", ["proposition_id"])
    op.create_index("ix_user_votes_user_id", "user_votes", ["user_id"])
    op.create_index("ix_user_votes_value", "user_votes", ["value"])


def downgrade() -> None:
    op.drop_index("ix_user_votes_value", table_name="user_votes")
    op.drop_index("ix_user_votes_user_id", table_name="user_votes")
    op.drop_index("ix_user_votes_proposition_id", table_name="user_votes")
    op.drop_table("user_votes")
    op.drop_index("ix_users_uf", table_name="users")
    op.drop_index("ix_users_auth_subject", table_name="users")
    op.drop_table("users")
