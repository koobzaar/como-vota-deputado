"""Initial Phase 1 schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-04-25
"""
# ruff: noqa: E501
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "legislators",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("camara_id", sa.BigInteger(), nullable=False),
        sa.Column("uri", sa.String(length=500), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("current_party", sa.String(length=40), nullable=True),
        sa.Column("current_uf", sa.String(length=2), nullable=True),
        sa.Column("current_legislature_id", sa.Integer(), nullable=True),
        sa.Column("photo_url", sa.String(length=500), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("camara_id", name="uq_legislators_camara_id"),
    )
    op.create_index("ix_legislators_camara_id", "legislators", ["camara_id"])
    op.create_index("ix_legislators_current_party", "legislators", ["current_party"])
    op.create_index("ix_legislators_current_uf", "legislators", ["current_uf"])

    op.create_table(
        "propositions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("camara_id", sa.BigInteger(), nullable=False),
        sa.Column("uri", sa.String(length=500), nullable=True),
        sa.Column("type_acronym", sa.String(length=20), nullable=False),
        sa.Column("type_code", sa.Integer(), nullable=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("ementa", sa.Text(), nullable=False),
        sa.Column("chamber_url", sa.String(length=500), nullable=True),
        sa.Column("last_vote_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("interaction_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("camara_id", name="uq_propositions_camara_id"),
    )
    op.create_index("ix_propositions_camara_id", "propositions", ["camara_id"])
    op.create_index("ix_propositions_type_acronym", "propositions", ["type_acronym"])
    op.create_index("ix_propositions_year", "propositions", ["year"])
    op.create_index("ix_propositions_last_vote_at", "propositions", ["last_vote_at"])

    op.create_table(
        "etl_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("propositions_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("voting_sessions_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("votes_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("errors", sa.JSON(), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
    )

    op.create_table(
        "legislator_terms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("legislator_id", sa.Integer(), nullable=False),
        sa.Column("legislature_id", sa.Integer(), nullable=False),
        sa.Column("party", sa.String(length=40), nullable=True),
        sa.Column("uf", sa.String(length=2), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["legislator_id"], ["legislators.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "legislator_id",
            "legislature_id",
            "party",
            "uf",
            name="uq_legislator_terms_identity",
        ),
    )
    op.create_index("ix_legislator_terms_legislature_id", "legislator_terms", ["legislature_id"])

    op.create_table(
        "voting_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("camara_id", sa.String(length=120), nullable=False),
        sa.Column("uri", sa.String(length=500), nullable=True),
        sa.Column("proposition_id", sa.Integer(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("participation_rate", sa.Float(), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["proposition_id"], ["propositions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("camara_id", name="uq_voting_sessions_camara_id"),
    )
    op.create_index("ix_voting_sessions_camara_id", "voting_sessions", ["camara_id"])
    op.create_index("ix_voting_sessions_start_at", "voting_sessions", ["start_at"])

    op.create_table(
        "votes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("voting_session_id", sa.Integer(), nullable=False),
        sa.Column("legislator_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.String(length=20), nullable=False),
        sa.Column("party", sa.String(length=40), nullable=True),
        sa.Column("uf", sa.String(length=2), nullable=True),
        sa.Column("legislature_id", sa.Integer(), nullable=True),
        sa.Column("legislator_name", sa.String(length=255), nullable=True),
        sa.Column("raw_payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["legislator_id"], ["legislators.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["voting_session_id"], ["voting_sessions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("voting_session_id", "legislator_id", name="uq_votes_session_legislator"),
    )
    op.create_index("ix_votes_value", "votes", ["value"])
    op.create_index("ix_votes_legislature_id", "votes", ["legislature_id"])


def downgrade() -> None:
    op.drop_table("votes")
    op.drop_table("voting_sessions")
    op.drop_table("legislator_terms")
    op.drop_table("etl_runs")
    op.drop_table("propositions")
    op.drop_table("legislators")
