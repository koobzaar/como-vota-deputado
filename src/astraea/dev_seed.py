from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
from collections import defaultdict
from importlib.resources import files
from random import Random
from typing import Any

from faker import Faker
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from astraea.config import get_settings
from astraea.db.models import (
    ETLRun,
    ETLRunStatus,
    Legislator,
    LegislatorClaim,
    LegislatorTerm,
    LegislatorVoteJustification,
    Proposition,
    PropositionTheme,
    Theme,
    User,
    UserThemeWeight,
    UserVote,
    UserVoteValue,
    Vote,
    VoteValue,
    VotingSession,
)

SNAPSHOT_FILE = "dev_seed_snapshot.json"
DEFAULT_FAKE_SEED = 20260427
DEFAULT_THEME_WEIGHT_USERS = 108
SEED_REFERENCE_PROPOSITION_ID = 2001

USER_COUNTS_BY_UF = {
    "SP": 72,
    "RJ": 48,
    "MG": 36,
    "BA": 32,
    "RS": 24,
    "PE": 28,
}

USER_VOTE_PLANS: dict[str, dict[str, tuple[int, int]]] = {
    "educacao_transparencia": {
        "SP": (42, 28),
        "RJ": (34, 18),
        "MG": (26, 14),
        "BA": (18, 10),
        "PE": (10, 6),
    },
    "regras_fiscais": {
        "SP": (28, 12),
        "RJ": (36, 16),
        "MG": (30, 18),
        "RS": (18, 7),
        "PE": (12, 5),
    },
    "financiamento_saude": {
        "SP": (24, 18),
        "RJ": (18, 10),
        "MG": (20, 11),
        "BA": (30, 22),
        "PE": (24, 17),
    },
    "seguranca_publica": {
        "SP": (32, 10),
        "RJ": (30, 12),
        "MG": (24, 9),
        "BA": (16, 4),
        "RS": (12, 5),
    },
    "infraestrutura_regional": {
        "SP": (18, 6),
        "MG": (22, 13),
        "BA": (20, 11),
        "RS": (18, 8),
        "PE": (16, 9),
    },
    "transicao_energetica": {
        "SP": (22, 14),
        "RJ": (16, 8),
        "MG": (18, 10),
        "RS": (20, 13),
        "PE": (14, 8),
    },
    "conectividade_escolar": {
        "SP": (26, 18),
        "RJ": (20, 14),
        "MG": (12, 8),
        "BA": (18, 12),
        "PE": (18, 13),
    },
    "saneamento_bacias": {
        "RJ": (14, 7),
        "MG": (12, 8),
        "BA": (20, 10),
        "RS": (12, 6),
        "PE": (20, 13),
    },
}

INACTIVE_USER_VOTE_PLANS: tuple[tuple[str, str, str, UserVoteValue], ...] = (
    ("dev-sp-071-", "saneamento_bacias", "SP", UserVoteValue.AGAINST),
    ("dev-rj-047-", "infraestrutura_regional", "RJ", UserVoteValue.FOR),
)


async def reset_database(session) -> None:
    for model in (
        LegislatorVoteJustification,
        LegislatorClaim,
        UserThemeWeight,
        PropositionTheme,
        UserVote,
        Vote,
        VotingSession,
        LegislatorTerm,
        User,
        Legislator,
        Proposition,
        Theme,
        ETLRun,
    ):
        await session.execute(delete(model))


def _load_snapshot() -> dict[str, Any]:
    payload = files("astraea").joinpath(SNAPSHOT_FILE).read_text(encoding="utf-8")
    return json.loads(payload)


def _parse_datetime(value: str | None) -> dt.datetime | None:
    if value is None:
        return None
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def _parse_date(value: str | None) -> dt.date | None:
    if value is None:
        return None
    return dt.date.fromisoformat(value)


def _make_faker() -> Faker:
    fake = Faker("pt_BR")
    fake.seed_instance(DEFAULT_FAKE_SEED)
    fake.unique.clear()
    return fake


def _weight_for_vote(rng: Random) -> float:
    return rng.choices([0.5, 1.0, 2.0], weights=[1, 6, 2], k=1)[0]


async def seed_database(*, reset: bool = False) -> None:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    snapshot = _load_snapshot()
    fake = _make_faker()
    rng = Random(DEFAULT_FAKE_SEED)
    try:
        async with session_factory() as session:
            async with session.begin():
                if reset:
                    await reset_database(session)

                existing = await session.scalar(
                    select(Proposition).where(
                        Proposition.camara_id == SEED_REFERENCE_PROPOSITION_ID
                    )
                )
                if existing is not None:
                    print("Development seed already exists. Use --reset to replace it.")
                    return

                themes: dict[str, Theme] = {}
                for item in snapshot["themes"]:
                    theme = Theme(
                        slug=item["slug"],
                        name=item["name"],
                        description=item["description"],
                        is_active=True,
                    )
                    themes[item["slug"]] = theme
                session.add_all(themes.values())

                legislators: dict[str, Legislator] = {}
                for item in snapshot["legislators"]:
                    legislator = Legislator(
                        camara_id=item["camara_id"],
                        uri=item["uri"],
                        name=item["name"],
                        civil_name=item.get("civil_name"),
                        current_party=item["current_party"],
                        current_uf=item["current_uf"],
                        current_legislature_id=item["current_legislature_id"],
                        photo_url=item.get("photo_url"),
                        email=item.get("email"),
                        gender=item.get("gender"),
                        birth_date=_parse_date(item.get("birth_date")),
                        birth_uf=item.get("birth_uf"),
                        birth_city=item.get("birth_city"),
                        education=item.get("education"),
                        website=item.get("website"),
                        office_info=item.get("office_info"),
                    )
                    legislators[item["key"]] = legislator
                session.add_all(legislators.values())
                await session.flush()

                session.add_all(
                    [
                        LegislatorTerm(
                            legislator_id=legislator.id,
                            legislature_id=item["current_legislature_id"],
                            party=item["current_party"],
                            uf=item["current_uf"],
                            start_date=_parse_date(item.get("term_start_date")),
                            end_date=_parse_date(item.get("term_end_date")),
                        )
                        for item in snapshot["legislators"]
                        for legislator in [legislators[item["key"]]]
                    ]
                )

                propositions: dict[str, Proposition] = {}
                proposition_theme_pairs: list[PropositionTheme] = []
                for item in snapshot["propositions"]:
                    proposition = Proposition(
                        camara_id=item["camara_id"],
                        uri=item["uri"],
                        type_acronym=item["type_acronym"],
                        type_code=item["type_code"],
                        number=item["number"],
                        year=item["year"],
                        ementa=item["ementa"],
                        chamber_url=item["chamber_url"],
                        last_vote_at=_parse_datetime(item.get("last_vote_at")),
                        interaction_count=0,
                        raw_payload=item["raw_payload"],
                    )
                    propositions[item["key"]] = proposition
                    for slug in item["theme_slugs"]:
                        proposition_theme_pairs.append(
                            PropositionTheme(
                                proposition=proposition,
                                theme=themes[slug],
                            )
                        )
                session.add_all(propositions.values())
                session.add_all(proposition_theme_pairs)
                await session.flush()

                sessions_by_key: dict[str, VotingSession] = {}
                vote_rows: list[Vote] = []
                for item in snapshot["voting_sessions"]:
                    voting_session = VotingSession(
                        camara_id=item["camara_id"],
                        uri=item.get("uri"),
                        proposition_id=propositions[item["proposition_key"]].id,
                        start_at=_parse_datetime(item.get("start_at")),
                        end_at=_parse_datetime(item.get("end_at")),
                        description=item.get("description"),
                        result=item.get("result"),
                        participation_rate=item["participation_rate"],
                        raw_payload=item.get("raw_payload"),
                    )
                    sessions_by_key[item["key"]] = voting_session
                    session.add(voting_session)
                await session.flush()

                for item in snapshot["voting_sessions"]:
                    voting_session = sessions_by_key[item["key"]]
                    for legislator_key, value in item["votes"].items():
                        legislator = legislators[legislator_key]
                        vote_rows.append(
                            Vote(
                                voting_session_id=voting_session.id,
                                legislator_id=legislator.id,
                                value=VoteValue(value),
                                party=legislator.current_party,
                                uf=legislator.current_uf,
                                legislature_id=legislator.current_legislature_id,
                                legislator_name=legislator.name,
                                raw_payload={
                                    "snapshot_session_key": item["key"],
                                    "snapshot_legislator_key": legislator_key,
                                },
                            )
                        )
                session.add_all(vote_rows)
                await session.flush()

                for item in snapshot["claims"]:
                    session.add(
                        LegislatorClaim(
                            legislator_id=legislators[item["legislator_key"]].id,
                            official_subject=item["official_subject"],
                        )
                    )

                for item in snapshot["justifications"]:
                    matching_vote = next(
                        vote
                        for vote in vote_rows
                        if vote.voting_session_id == sessions_by_key[item["session_key"]].id
                        and vote.legislator_id == legislators[item["legislator_key"]].id
                    )
                    session.add(
                        LegislatorVoteJustification(
                            vote_id=matching_vote.id,
                            legislator_id=legislators[item["legislator_key"]].id,
                            source_url=item["source_url"],
                            text=item["text"],
                        )
                    )

                users_by_uf: dict[str, list[User]] = defaultdict(list)
                generated_users: list[User] = []
                base_first_login = dt.datetime(2024, 1, 1, 12, tzinfo=dt.UTC)
                for uf, count in USER_COUNTS_BY_UF.items():
                    for index in range(count):
                        user = User(
                            auth_subject=f"dev-{uf.lower()}-{index:03d}-{fake.unique.user_name()}",
                            uf=uf,
                            first_login_at=base_first_login
                            + dt.timedelta(days=index, minutes=len(generated_users)),
                        )
                        generated_users.append(user)
                        users_by_uf[uf].append(user)
                session.add_all(generated_users)
                await session.flush()

                user_votes: list[UserVote] = []
                interaction_counts: dict[str, int] = defaultdict(int)
                for proposition_key, uf_plan in USER_VOTE_PLANS.items():
                    proposition = propositions[proposition_key]
                    for uf, (total_count, for_count) in uf_plan.items():
                        selected_users = rng.sample(users_by_uf[uf], total_count)
                        rng.shuffle(selected_users)
                        for position, user in enumerate(selected_users):
                            user_votes.append(
                                UserVote(
                                    user_id=user.id,
                                    proposition_id=proposition.id,
                                    value=(
                                        UserVoteValue.FOR
                                        if position < for_count
                                        else UserVoteValue.AGAINST
                                    ),
                                    weight=_weight_for_vote(rng),
                                    active=True,
                                )
                            )
                            interaction_counts[proposition_key] += 1
                session.add_all(user_votes)

                # Keep a small set of inactive rows in the dev dataset so soft-delete
                # behavior is visible without changing active interaction counts.
                for auth_subject_prefix, proposition_key, uf, value in INACTIVE_USER_VOTE_PLANS:
                    user = next(
                        candidate
                        for candidate in users_by_uf[uf]
                        if candidate.auth_subject.startswith(auth_subject_prefix)
                    )
                    user_votes.append(
                        UserVote(
                            user_id=user.id,
                            proposition_id=propositions[proposition_key].id,
                            value=value,
                            weight=_weight_for_vote(rng),
                            active=False,
                        )
                    )
                session.add_all(user_votes[len(user_votes) - len(INACTIVE_USER_VOTE_PLANS) :])

                theme_slugs = list(themes)
                weighted_users = generated_users[:DEFAULT_THEME_WEIGHT_USERS]
                theme_weights: list[UserThemeWeight] = []
                for user in weighted_users:
                    preferred_slug, downweighted_slug = rng.sample(theme_slugs, 2)
                    theme_weights.append(
                        UserThemeWeight(
                            user_id=user.id,
                            theme_id=themes[preferred_slug].id,
                            weight=2.0,
                        )
                    )
                    theme_weights.append(
                        UserThemeWeight(
                            user_id=user.id,
                            theme_id=themes[downweighted_slug].id,
                            weight=0.5,
                        )
                    )
                session.add_all(theme_weights)

                for key, proposition in propositions.items():
                    proposition.interaction_count = interaction_counts.get(key, 0)

                nominal_propositions = {
                    item["proposition_key"] for item in snapshot["voting_sessions"]
                }
                session.add(
                    ETLRun(
                        status=ETLRunStatus.SUCCESS,
                        started_at=dt.datetime(2024, 6, 20, 9, tzinfo=dt.UTC),
                        finished_at=dt.datetime(2024, 6, 20, 9, 5, tzinfo=dt.UTC),
                        start_date=dt.date(2024, 1, 1),
                        end_date=dt.date(2024, 6, 20),
                        propositions_count=len(nominal_propositions),
                        voting_sessions_count=len(snapshot["voting_sessions"]),
                        votes_count=len(vote_rows),
                        errors=None,
                        message="Offline development snapshot imported successfully.",
                    )
                )
    finally:
        await engine.dispose()

    print("Development seed complete.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed Astraea with a deterministic offline snapshot and Faker metadata."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing data before seeding.",
    )
    args = parser.parse_args()
    asyncio.run(seed_database(reset=args.reset))


if __name__ == "__main__":
    main()
