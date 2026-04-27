"""fix_chamber_urls

Revision ID: 9f8992cdba3e
Revises: 0004_themes_legislator_profiles_analytics
Create Date: 2026-04-26 22:35:33.513973
"""
from __future__ import annotations

from alembic import op

revision = '9f8992cdba3e'
down_revision = '0004_themes_legislator_profiles_analytics'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE propositions "
        "SET chamber_url = 'https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao=' || camara_id"  # noqa: E501
    )


def downgrade() -> None:
    pass

