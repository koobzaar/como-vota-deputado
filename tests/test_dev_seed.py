from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from astraea.config import get_settings
from astraea.db.base import Base
from astraea.db.models import (
    LegislatorClaim,
    LegislatorVoteJustification,
    Proposition,
    Theme,
    User,
    UserThemeWeight,
    UserVote,
    Vote,
    VoteValue,
    VotingSession,
)
from astraea.dev_seed import seed_database


@pytest.mark.asyncio
async def test_seed_database_populates_and_resets_deterministic_dataset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "dev-seed.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    get_settings.cache_clear()

    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()

    await seed_database(reset=False)
    await seed_database(reset=False)

    async def collect_summary() -> dict[str, object]:
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
        sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        async with sessionmaker() as session:
            proposition_ids = (
                await session.scalars(select(Proposition.camara_id).order_by(Proposition.camara_id))
            ).all()
            theme_slugs = (await session.scalars(select(Theme.slug).order_by(Theme.slug))).all()
            vote_values = set(await session.scalars(select(Vote.value)))
            proposition_2001 = (
                await session.execute(select(Proposition).where(Proposition.camara_id == 2001))
            ).scalar_one()
            proposition_2002 = (
                await session.execute(select(Proposition).where(Proposition.camara_id == 2002))
            ).scalar_one()
            proposition_2009 = (
                await session.execute(select(Proposition).where(Proposition.camara_id == 2009))
            ).scalar_one()
            sample_auth_subjects = (
                await session.scalars(
                    select(User.auth_subject).order_by(User.auth_subject).limit(12)
                )
            ).all()
            analytics_rows = (
                await session.execute(
                    select(User.uf, func.count(UserVote.id))
                    .join(User, UserVote.user_id == User.id)
                    .join(Proposition, UserVote.proposition_id == Proposition.id)
                    .where(
                        Proposition.camara_id == 2001,
                        UserVote.active.is_(True),
                    )
                    .group_by(User.uf)
                    .order_by(User.uf)
                )
            ).all()
            summary = {
                "proposition_ids": proposition_ids,
                "theme_slugs": theme_slugs,
                "vote_values": vote_values,
                "proposition_count": int(
                    (await session.execute(select(func.count()).select_from(Proposition))).scalar()
                ),
                "session_count": int(
                    (
                        await session.execute(
                            select(func.count()).select_from(VotingSession)
                        )
                    ).scalar()
                ),
                "vote_count": int(
                    (await session.execute(select(func.count()).select_from(Vote))).scalar()
                ),
                "user_count": int(
                    (await session.execute(select(func.count()).select_from(User))).scalar()
                ),
                "user_vote_count": int(
                    (await session.execute(select(func.count()).select_from(UserVote))).scalar()
                ),
                "theme_weight_count": int(
                    (
                        await session.execute(
                            select(func.count()).select_from(UserThemeWeight)
                        )
                    ).scalar()
                ),
                "claim_count": int(
                    (
                        await session.execute(
                            select(func.count()).select_from(LegislatorClaim)
                        )
                    ).scalar()
                ),
                "justification_count": int(
                    (
                        await session.execute(
                            select(func.count()).select_from(LegislatorVoteJustification)
                        )
                    ).scalar()
                ),
                "sample_auth_subjects": sample_auth_subjects,
                "analytics_rows": analytics_rows,
                "interaction_counts": (
                    proposition_2001.interaction_count,
                    proposition_2002.interaction_count,
                    proposition_2009.interaction_count,
                ),
                "empty_nominal_sessions": int(
                    (
                        await session.execute(
                            select(func.count())
                            .select_from(VotingSession)
                            .join(Proposition)
                            .where(Proposition.camara_id == 2009)
                        )
                    ).scalar()
                ),
            }
        await engine.dispose()
        return summary

    first_summary = await collect_summary()

    assert first_summary["proposition_ids"] == [
        2001,
        2002,
        2003,
        2004,
        2005,
        2006,
        2007,
        2008,
        2009,
    ]
    assert first_summary["theme_slugs"] == [
        "economia",
        "educacao",
        "infraestrutura",
        "meio-ambiente",
        "saude",
        "seguranca-publica",
    ]
    assert first_summary["vote_values"] == {
        VoteValue.SIM,
        VoteValue.NAO,
        VoteValue.ABSTENCAO,
        VoteValue.AUSENCIA,
    }
    assert first_summary["proposition_count"] == 9
    assert first_summary["session_count"] == 10
    assert first_summary["vote_count"] == 80
    assert first_summary["user_count"] == 240
    assert first_summary["user_vote_count"] == 842
    assert first_summary["theme_weight_count"] == 216
    assert first_summary["claim_count"] == 2
    assert first_summary["justification_count"] == 2
    assert first_summary["interaction_counts"] == (130, 124, 0)
    assert first_summary["empty_nominal_sessions"] == 0
    assert first_summary["analytics_rows"] == [
        ("BA", 18),
        ("MG", 26),
        ("PE", 10),
        ("RJ", 34),
        ("SP", 42),
    ]

    await seed_database(reset=True)
    second_summary = await collect_summary()
    assert second_summary == first_summary

    get_settings.cache_clear()
