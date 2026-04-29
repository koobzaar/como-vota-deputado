"""Widen legislator orgao names.

Revision ID: 0008_legislator_orgao_nome_text
Revises: 0007_legislator_normalized_search
Create Date: 2026-04-29 00:00:00.000000
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0008_legislator_orgao_nome_text"
down_revision = "0007_legislator_normalized_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("legislator_orgaos") as batch_op:
        batch_op.alter_column(
            "orgao_nome",
            type_=sa.Text(),
            existing_type=sa.String(length=255),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("legislator_orgaos") as batch_op:
        batch_op.alter_column(
            "orgao_nome",
            type_=sa.String(length=255),
            existing_type=sa.Text(),
            existing_nullable=True,
        )
