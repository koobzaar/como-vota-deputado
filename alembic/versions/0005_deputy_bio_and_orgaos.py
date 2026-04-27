"""deputy_bio_and_orgaos

Revision ID: 0005_deputy_bio_and_orgaos
Revises: 9f8992cdba3e
Create Date: 2026-04-27 02:30:00.000000
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0005_deputy_bio_and_orgaos"
down_revision = "9f8992cdba3e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # New bio columns on legislators
    op.add_column("legislators", sa.Column("civil_name", sa.String(255), nullable=True))
    op.add_column("legislators", sa.Column("gender", sa.String(1), nullable=True))
    op.add_column("legislators", sa.Column("birth_date", sa.Date(), nullable=True))
    op.add_column("legislators", sa.Column("birth_uf", sa.String(2), nullable=True))
    op.add_column("legislators", sa.Column("birth_city", sa.String(120), nullable=True))
    op.add_column("legislators", sa.Column("education", sa.String(120), nullable=True))
    op.add_column("legislators", sa.Column("website", sa.String(500), nullable=True))
    op.add_column("legislators", sa.Column("office_info", sa.JSON(), nullable=True))

    # New table for committee memberships
    op.create_table(
        "legislator_orgaos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "legislator_id",
            sa.Integer(),
            sa.ForeignKey("legislators.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("camara_orgao_id", sa.Integer(), nullable=False, index=True),
        sa.Column("orgao_sigla", sa.String(30), nullable=True),
        sa.Column("orgao_nome", sa.String(255), nullable=True),
        sa.Column("cargo", sa.String(120), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "legislator_id",
            "camara_orgao_id",
            "cargo",
            name="uq_legislator_orgaos_identity",
        ),
    )


def downgrade() -> None:
    op.drop_table("legislator_orgaos")
    op.drop_column("legislators", "office_info")
    op.drop_column("legislators", "website")
    op.drop_column("legislators", "education")
    op.drop_column("legislators", "birth_city")
    op.drop_column("legislators", "birth_uf")
    op.drop_column("legislators", "birth_date")
    op.drop_column("legislators", "gender")
    op.drop_column("legislators", "civil_name")
