"""Add themes, verified profiles, and public analytics support.

Revision ID: 0004_themes_legislator_profiles_analytics
Revises: 0003_weighted_user_votes
Create Date: 2026-04-25
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0004_themes_legislator_profiles_analytics"
down_revision = "0003_weighted_user_votes"
branch_labels = None
depends_on = None

THEMES = [
    ("economia", "Economia", "Economic policy, markets, credit, and public spending."),
    ("educacao", "Educacao", "Education policy and educational institutions."),
    ("seguranca", "Seguranca", "Public security, criminal justice, and policing."),
    ("meio-ambiente", "Meio ambiente", "Environmental policy and climate-related issues."),
    ("saude", "Saude", "Health policy and public health systems."),
    ("direitos-humanos", "Direitos humanos", "Civil rights and human rights policy."),
    ("infraestrutura", "Infraestrutura", "Infrastructure, transport, logistics, and utilities."),
    (
        "administracao-publica",
        "Administracao publica",
        "State administration and public governance.",
    ),
    ("tributacao", "Tributacao", "Taxes, fees, fiscal policy, and revenue collection."),
    ("trabalho", "Trabalho", "Labor policy and employment relations."),
    ("outros", "Outros", "Fallback category for propositions without a more specific theme."),
]


def timestamp_column(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "themes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        timestamp_column("created_at"),
        timestamp_column("updated_at"),
        sa.UniqueConstraint("slug", name="uq_themes_slug"),
    )
    op.create_index("ix_themes_slug", "themes", ["slug"])

    themes_table = sa.table(
        "themes",
        sa.column("slug", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_active", sa.Boolean),
    )
    op.bulk_insert(
        themes_table,
        [
            {
                "slug": slug,
                "name": name,
                "description": description,
                "is_active": True,
            }
            for slug, name, description in THEMES
        ],
    )

    op.create_table(
        "proposition_themes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("proposition_id", sa.Integer(), nullable=False),
        sa.Column("theme_id", sa.Integer(), nullable=False),
        timestamp_column("created_at"),
        timestamp_column("updated_at"),
        sa.ForeignKeyConstraint(["proposition_id"], ["propositions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["theme_id"], ["themes.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("proposition_id", "theme_id", name="uq_proposition_themes_identity"),
    )
    op.create_index(
        "ix_proposition_themes_proposition_id",
        "proposition_themes",
        ["proposition_id"],
    )
    op.create_index("ix_proposition_themes_theme_id", "proposition_themes", ["theme_id"])

    op.create_table(
        "user_theme_weights",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("theme_id", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Float(), server_default="1.0", nullable=False),
        timestamp_column("created_at"),
        timestamp_column("updated_at"),
        sa.CheckConstraint("weight in (0.5, 1.0, 2.0)", name="ck_user_theme_weights_allowed"),
        sa.ForeignKeyConstraint(["theme_id"], ["themes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "theme_id", name="uq_user_theme_weights_user_theme"),
    )
    op.create_index("ix_user_theme_weights_theme_id", "user_theme_weights", ["theme_id"])
    op.create_index("ix_user_theme_weights_user_id", "user_theme_weights", ["user_id"])

    op.create_table(
        "legislator_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("legislator_id", sa.Integer(), nullable=False),
        sa.Column("official_subject", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="APPROVED", nullable=False),
        timestamp_column("created_at"),
        timestamp_column("updated_at"),
        sa.ForeignKeyConstraint(["legislator_id"], ["legislators.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "legislator_id",
            "official_subject",
            name="uq_legislator_claims_identity",
        ),
    )
    op.create_index("ix_legislator_claims_legislator_id", "legislator_claims", ["legislator_id"])
    op.create_index(
        "ix_legislator_claims_official_subject",
        "legislator_claims",
        ["official_subject"],
    )

    op.create_table(
        "legislator_vote_justifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vote_id", sa.Integer(), nullable=False),
        sa.Column("legislator_id", sa.Integer(), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        timestamp_column("created_at"),
        timestamp_column("updated_at"),
        sa.ForeignKeyConstraint(["legislator_id"], ["legislators.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vote_id"], ["votes.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("vote_id", name="uq_legislator_vote_justifications_vote_id"),
    )
    op.create_index(
        "ix_legislator_vote_justifications_legislator_id",
        "legislator_vote_justifications",
        ["legislator_id"],
    )
    op.create_index(
        "ix_legislator_vote_justifications_vote_id",
        "legislator_vote_justifications",
        ["vote_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_legislator_vote_justifications_vote_id",
        table_name="legislator_vote_justifications",
    )
    op.drop_index(
        "ix_legislator_vote_justifications_legislator_id",
        table_name="legislator_vote_justifications",
    )
    op.drop_table("legislator_vote_justifications")
    op.drop_index("ix_legislator_claims_official_subject", table_name="legislator_claims")
    op.drop_index("ix_legislator_claims_legislator_id", table_name="legislator_claims")
    op.drop_table("legislator_claims")
    op.drop_index("ix_user_theme_weights_user_id", table_name="user_theme_weights")
    op.drop_index("ix_user_theme_weights_theme_id", table_name="user_theme_weights")
    op.drop_table("user_theme_weights")
    op.drop_index("ix_proposition_themes_theme_id", table_name="proposition_themes")
    op.drop_index("ix_proposition_themes_proposition_id", table_name="proposition_themes")
    op.drop_table("proposition_themes")
    op.drop_index("ix_themes_slug", table_name="themes")
    op.drop_table("themes")
