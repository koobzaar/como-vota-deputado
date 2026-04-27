"""Add normalized legislator search fields.

Revision ID: 0007_legislator_normalized_search
Revises: 0006_user_vote_active_flag
Create Date: 2026-04-27 18:00:00.000000
"""
from __future__ import annotations

import re
import unicodedata

import sqlalchemy as sa

from alembic import op

revision = "0007_legislator_normalized_search"
down_revision = "0006_user_vote_active_flag"
branch_labels = None
depends_on = None


def _normalize_key(value: str | None) -> str | None:
    if not value:
        return None
    normalized = unicodedata.normalize("NFKD", value)
    no_accents = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_accents).strip().upper()


def upgrade() -> None:
    op.add_column("legislators", sa.Column("name_normalized", sa.String(255), nullable=True))
    op.add_column(
        "legislators",
        sa.Column("current_party_normalized", sa.String(40), nullable=True),
    )
    op.create_index("ix_legislators_name_normalized", "legislators", ["name_normalized"])
    op.create_index(
        "ix_legislators_current_party_normalized",
        "legislators",
        ["current_party_normalized"],
    )

    connection = op.get_bind()
    rows = connection.execute(
        sa.text("select id, name, current_party from legislators")
    ).mappings()
    for row in rows:
        connection.execute(
            sa.text(
                "update legislators "
                "set name_normalized = :name_normalized, "
                "current_party_normalized = :current_party_normalized "
                "where id = :id"
            ),
            {
                "id": row["id"],
                "name_normalized": _normalize_key(row["name"]),
                "current_party_normalized": _normalize_key(row["current_party"]),
            },
        )


def downgrade() -> None:
    op.drop_index("ix_legislators_current_party_normalized", table_name="legislators")
    op.drop_index("ix_legislators_name_normalized", table_name="legislators")
    op.drop_column("legislators", "current_party_normalized")
    op.drop_column("legislators", "name_normalized")
