from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from astraea.db.base import Base, TimestampMixin
from astraea.text import normalize_key


class VoteValue(StrEnum):
    SIM = "SIM"
    NAO = "NAO"
    ABSTENCAO = "ABSTENCAO"
    AUSENCIA = "AUSENCIA"


class ETLRunStatus(StrEnum):
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class UserVoteValue(StrEnum):
    FOR = "FOR"
    AGAINST = "AGAINST"


class LegislatorClaimStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


class Theme(TimestampMixin, Base):
    __tablename__ = "themes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    proposition_links: Mapped[list[PropositionTheme]] = relationship(
        back_populates="theme",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    user_weights: Mapped[list[UserThemeWeight]] = relationship(
        back_populates="theme",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class Legislator(TimestampMixin, Base):
    __tablename__ = "legislators"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    camara_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    uri: Mapped[str | None] = mapped_column(String(500))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    name_normalized: Mapped[str | None] = mapped_column(String(255), index=True)
    civil_name: Mapped[str | None] = mapped_column(String(255))
    current_party: Mapped[str | None] = mapped_column(String(40), index=True)
    current_party_normalized: Mapped[str | None] = mapped_column(String(40), index=True)
    current_uf: Mapped[str | None] = mapped_column(String(2), index=True)
    current_legislature_id: Mapped[int | None] = mapped_column(Integer)
    photo_url: Mapped[str | None] = mapped_column(String(500))
    email: Mapped[str | None] = mapped_column(String(255))
    gender: Mapped[str | None] = mapped_column(String(1))
    birth_date: Mapped[dt.date | None] = mapped_column(Date)
    birth_uf: Mapped[str | None] = mapped_column(String(2))
    birth_city: Mapped[str | None] = mapped_column(String(120))
    education: Mapped[str | None] = mapped_column(String(120))
    website: Mapped[str | None] = mapped_column(String(500))
    office_info: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    terms: Mapped[list[LegislatorTerm]] = relationship(
        back_populates="legislator",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    votes: Mapped[list[Vote]] = relationship(back_populates="legislator", lazy="selectin")
    orgaos: Mapped[list[LegislatorOrgao]] = relationship(
        back_populates="legislator",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    claims: Mapped[list[LegislatorClaim]] = relationship(
        back_populates="legislator",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    justifications: Mapped[list[LegislatorVoteJustification]] = relationship(
        back_populates="legislator",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @validates("name")
    def _normalize_name(self, _key: str, value: str) -> str:
        self.name_normalized = normalize_key(value)
        return value

    @validates("current_party")
    def _normalize_current_party(self, _key: str, value: str | None) -> str | None:
        self.current_party_normalized = normalize_key(value) if value else None
        return value


class LegislatorTerm(TimestampMixin, Base):
    __tablename__ = "legislator_terms"
    __table_args__ = (
        UniqueConstraint(
            "legislator_id",
            "legislature_id",
            "party",
            "uf",
            name="uq_legislator_terms_identity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    legislator_id: Mapped[int] = mapped_column(ForeignKey("legislators.id", ondelete="CASCADE"))
    legislature_id: Mapped[int] = mapped_column(Integer, index=True)
    party: Mapped[str | None] = mapped_column(String(40))
    uf: Mapped[str | None] = mapped_column(String(2))
    start_date: Mapped[dt.date | None] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date)

    legislator: Mapped[Legislator] = relationship(back_populates="terms")


class LegislatorOrgao(TimestampMixin, Base):
    """Committee / organ membership for a legislator, ingested from /deputados/{id}/orgaos."""

    __tablename__ = "legislator_orgaos"
    __table_args__ = (
        UniqueConstraint(
            "legislator_id",
            "camara_orgao_id",
            "cargo",
            name="uq_legislator_orgaos_identity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    legislator_id: Mapped[int] = mapped_column(
        ForeignKey("legislators.id", ondelete="CASCADE"), index=True
    )

    camara_orgao_id: Mapped[int] = mapped_column(Integer, index=True)
    orgao_sigla: Mapped[str | None] = mapped_column(String(30))
    orgao_nome: Mapped[str | None] = mapped_column(String(255))
    cargo: Mapped[str | None] = mapped_column(String(120))
    start_date: Mapped[dt.date | None] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date)

    legislator: Mapped[Legislator] = relationship(back_populates="orgaos")


class Proposition(TimestampMixin, Base):
    __tablename__ = "propositions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    camara_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    uri: Mapped[str | None] = mapped_column(String(500))
    type_acronym: Mapped[str] = mapped_column(String(20), index=True)
    type_code: Mapped[int | None] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    year: Mapped[int] = mapped_column(Integer, index=True)
    ementa: Mapped[str] = mapped_column(Text)
    chamber_url: Mapped[str | None] = mapped_column(String(500))
    last_vote_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    interaction_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    voting_sessions: Mapped[list[VotingSession]] = relationship(
        back_populates="proposition",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    user_votes: Mapped[list[UserVote]] = relationship(back_populates="proposition", lazy="selectin")
    theme_links: Mapped[list[PropositionTheme]] = relationship(
        back_populates="proposition",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class VotingSession(TimestampMixin, Base):
    __tablename__ = "voting_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    camara_id: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    uri: Mapped[str | None] = mapped_column(String(500))
    proposition_id: Mapped[int] = mapped_column(ForeignKey("propositions.id", ondelete="CASCADE"))
    start_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    description: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    participation_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    proposition: Mapped[Proposition] = relationship(
        back_populates="voting_sessions",
        lazy="selectin",
    )
    votes: Mapped[list[Vote]] = relationship(
        back_populates="voting_session",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class Vote(TimestampMixin, Base):
    __tablename__ = "votes"
    __table_args__ = (
        UniqueConstraint("voting_session_id", "legislator_id", name="uq_votes_session_legislator"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    voting_session_id: Mapped[int] = mapped_column(
        ForeignKey("voting_sessions.id", ondelete="CASCADE")
    )
    legislator_id: Mapped[int] = mapped_column(ForeignKey("legislators.id", ondelete="CASCADE"))
    value: Mapped[VoteValue] = mapped_column(String(20), index=True)
    party: Mapped[str | None] = mapped_column(String(40))
    uf: Mapped[str | None] = mapped_column(String(2))
    legislature_id: Mapped[int | None] = mapped_column(Integer, index=True)
    legislator_name: Mapped[str | None] = mapped_column(String(255))
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    voting_session: Mapped[VotingSession] = relationship(back_populates="votes", lazy="selectin")
    legislator: Mapped[Legislator] = relationship(back_populates="votes", lazy="selectin")
    justification: Mapped[LegislatorVoteJustification | None] = relationship(
        back_populates="vote",
        cascade="all, delete-orphan",
        lazy="selectin",
        uselist=False,
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    auth_subject: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    uf: Mapped[str | None] = mapped_column(String(2), index=True)
    first_login_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: dt.datetime.now(dt.UTC),
    )

    votes: Mapped[list[UserVote]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    theme_weights: Mapped[list[UserThemeWeight]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class UserVote(TimestampMixin, Base):
    __tablename__ = "user_votes"
    __table_args__ = (
        UniqueConstraint("user_id", "proposition_id", name="uq_user_votes_user_proposition"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    proposition_id: Mapped[int] = mapped_column(
        ForeignKey("propositions.id", ondelete="CASCADE"),
        index=True,
    )
    value: Mapped[UserVoteValue] = mapped_column(String(20), index=True, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
        nullable=False,
    )

    user: Mapped[User] = relationship(back_populates="votes")
    proposition: Mapped[Proposition] = relationship(back_populates="user_votes", lazy="selectin")


class PropositionTheme(TimestampMixin, Base):
    __tablename__ = "proposition_themes"
    __table_args__ = (
        UniqueConstraint("proposition_id", "theme_id", name="uq_proposition_themes_identity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposition_id: Mapped[int] = mapped_column(
        ForeignKey("propositions.id", ondelete="CASCADE"),
        index=True,
    )
    theme_id: Mapped[int] = mapped_column(ForeignKey("themes.id", ondelete="CASCADE"), index=True)

    proposition: Mapped[Proposition] = relationship(back_populates="theme_links")
    theme: Mapped[Theme] = relationship(back_populates="proposition_links", lazy="selectin")


class UserThemeWeight(TimestampMixin, Base):
    __tablename__ = "user_theme_weights"
    __table_args__ = (
        UniqueConstraint("user_id", "theme_id", name="uq_user_theme_weights_user_theme"),
        CheckConstraint("weight in (0.5, 1.0, 2.0)", name="ck_user_theme_weights_allowed"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    theme_id: Mapped[int] = mapped_column(ForeignKey("themes.id", ondelete="CASCADE"), index=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    user: Mapped[User] = relationship(back_populates="theme_weights")
    theme: Mapped[Theme] = relationship(back_populates="user_weights", lazy="selectin")


class LegislatorClaim(TimestampMixin, Base):
    __tablename__ = "legislator_claims"
    __table_args__ = (
        UniqueConstraint("legislator_id", "official_subject", name="uq_legislator_claims_identity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    legislator_id: Mapped[int] = mapped_column(
        ForeignKey("legislators.id", ondelete="CASCADE"),
        index=True,
    )
    official_subject: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    status: Mapped[LegislatorClaimStatus] = mapped_column(
        String(20),
        default=LegislatorClaimStatus.APPROVED,
        nullable=False,
    )

    legislator: Mapped[Legislator] = relationship(back_populates="claims", lazy="selectin")


class LegislatorVoteJustification(TimestampMixin, Base):
    __tablename__ = "legislator_vote_justifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vote_id: Mapped[int] = mapped_column(
        ForeignKey("votes.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    legislator_id: Mapped[int] = mapped_column(
        ForeignKey("legislators.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    vote: Mapped[Vote] = relationship(back_populates="justification", lazy="selectin")
    legislator: Mapped[Legislator] = relationship(back_populates="justifications", lazy="selectin")


class ETLRun(Base):
    __tablename__ = "etl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[ETLRunStatus] = mapped_column(String(20), nullable=False)
    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: dt.datetime.now(dt.UTC),
    )
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    start_date: Mapped[dt.date | None] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date)
    propositions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    voting_sessions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    votes_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    message: Mapped[str | None] = mapped_column(Text)
