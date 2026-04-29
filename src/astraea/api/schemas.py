from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Generic, Literal, TypeVar

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from astraea.db.models import LegislatorClaimStatus, UserVoteValue, VoteValue

T = TypeVar("T")
type UserVoteWeight = Literal[0.5, 1.0, 2.0]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


class HealthResponse(BaseModel):
    status: str
    database: str


class ConfidenceLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class SectionState(StrEnum):
    AVAILABLE = "AVAILABLE"
    EMPTY = "EMPTY"
    UNAVAILABLE = "UNAVAILABLE"


class VotingSessionSummary(BaseModel):
    id: str
    start_at: dt.datetime | None
    end_at: dt.datetime | None
    description: str | None
    result: str | None
    participation_rate: float


class VoteValueTotals(BaseModel):
    sim: int = 0
    nao: int = 0
    abstencao: int = 0
    ausencia: int = 0
    total: int = 0


class LatestNominalSessionSummary(VotingSessionSummary):
    vote_totals: VoteValueTotals


class CurrentUserVoteSummary(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    value: UserVoteValue
    weight: float
    updated_at: dt.datetime


class ThemeSummary(BaseModel):
    slug: str
    name: str
    description: str | None


class ThemeDetail(ThemeSummary):
    is_active: bool


class PropositionSummary(BaseModel):
    id: int
    type_acronym: str
    type_code: int | None
    number: int
    year: int
    ementa: str
    chamber_url: str | None
    last_vote_at: dt.datetime | None
    interaction_count: int
    themes: list[ThemeSummary] = Field(default_factory=list)
    has_nominal_voting_sessions: bool = False
    nominal_voting_sessions_count: int = 0
    latest_nominal_session: LatestNominalSessionSummary | None = None
    current_user_vote: CurrentUserVoteSummary | None = None


class PropositionStatusRead(BaseModel):
    data_hora: dt.datetime | None = None
    sequencia: int | None = None
    orgao_sigla: str | None = None
    orgao_uri: str | None = None
    ultimo_relator_uri: str | None = None
    regime: str | None = None
    descricao_tramitacao: str | None = None
    tipo_tramitacao_codigo: str | None = None
    descricao_situacao: str | None = None
    situacao_codigo: int | None = None
    despacho: str | None = None
    url: str | None = None
    ambito: str | None = None
    apreciacao: str | None = None
    state: str


class PropositionAuthorRead(BaseModel):
    uri: str | None = None
    nome: str
    tipo: str | None = None
    ordem_assinatura: int | None = None
    proponente: bool = False


class PropositionTramitationRead(BaseModel):
    data_hora: dt.datetime | None = None
    sequencia: int | None = None
    orgao_sigla: str | None = None
    orgao_uri: str | None = None
    ultimo_relator_uri: str | None = None
    regime: str | None = None
    descricao_tramitacao: str | None = None
    tipo_tramitacao_codigo: str | None = None
    descricao_situacao: str | None = None
    situacao_codigo: int | None = None
    despacho: str | None = None
    url: str | None = None
    ambito: str | None = None
    apreciacao: str | None = None


class PropositionDetail(PropositionSummary):
    voting_sessions: list[VotingSessionSummary] = Field(default_factory=list)
    descricao_tipo: str | None = None
    data_apresentacao: dt.datetime | None = None
    ementa_detalhada: str | None = None
    keywords: list[str] = Field(default_factory=list)
    official_status: PropositionStatusRead | None = None
    authors: list[PropositionAuthorRead] = Field(default_factory=list)
    tramitations: list[PropositionTramitationRead] = Field(default_factory=list)
    full_text: str | None = None
    full_text_status: str = "UNAVAILABLE"
    full_text_source_url: str | None = None


class LegislatorTermRead(BaseModel):
    legislature_id: int
    party: str | None
    uf: str | None
    start_date: dt.date | None
    end_date: dt.date | None


class LegislatorOrgaoRead(BaseModel):
    camara_orgao_id: int
    orgao_sigla: str | None
    orgao_nome: str | None
    cargo: str | None
    start_date: dt.date | None
    end_date: dt.date | None


class LegislatorSummary(BaseModel):
    id: int
    name: str
    party: str | None
    uf: str | None
    legislature_id: int | None
    photo_url: str | None
    is_active: bool = False


class VoteJustificationRead(BaseModel):
    source_url: str
    text: str
    updated_at: dt.datetime


class VoteJustificationWrite(BaseModel):
    source_url: AnyHttpUrl
    text: str = Field(min_length=1, max_length=2000)


class LegislatorVoteRead(BaseModel):
    voting_session_id: str
    proposition_id: int
    proposition_label: str
    vote_date: dt.datetime | None
    value: VoteValue
    party: str | None
    uf: str | None
    justification: VoteJustificationRead | None = None


class LegislatorVoteYearSummary(BaseModel):
    year: int
    propositions_count: int
    voting_sessions_count: int
    vote_totals: VoteValueTotals


class LegislatorDetail(LegislatorSummary):
    email: str | None
    civil_name: str | None
    gender: str | None
    birth_date: dt.date | None
    birth_uf: str | None
    birth_city: str | None
    education: str | None
    website: str | None
    office_info: dict | None
    terms: list[LegislatorTermRead]
    orgaos: list[LegislatorOrgaoRead] = Field(default_factory=list)
    votes: list[LegislatorVoteRead]
    votes_total: int
    votes_page: int
    votes_size: int
    vote_totals: VoteValueTotals
    vote_totals_by_year: list[LegislatorVoteYearSummary] = Field(default_factory=list)


class CountMetricRead(BaseModel):
    state: SectionState
    count: int | None = None
    detail: str | None = None


class LegislatorOfficialLinkRead(BaseModel):
    label: str
    url: str


class LegislatorProfileHeaderRead(BaseModel):
    id: int
    name: str
    civil_name: str | None = None
    photo_url: str | None = None
    party: str | None = None
    uf: str | None = None
    legislature_id: int | None = None
    legislature_period: str | None = None
    mandate_label: str | None = None
    status_label: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    birth_date: dt.date | None = None
    birth_place: str | None = None
    education: str | None = None
    website: str | None = None
    official_page_url: str
    links: list[LegislatorOfficialLinkRead] = Field(default_factory=list)


class LegislatorActivityRead(BaseModel):
    authored_propositions: CountMetricRead
    nominal_votes: CountMetricRead


class MonthlyAmountRead(BaseModel):
    month: int
    amount: float


class CategoryAmountRead(BaseModel):
    category: str
    amount: float


class LegislatorExpenseSummaryRead(BaseModel):
    state: SectionState
    total_spent: float = 0.0
    records_count: int = 0
    monthly_totals: list[MonthlyAmountRead] = Field(default_factory=list)
    top_categories: list[CategoryAmountRead] = Field(default_factory=list)


class LegislatorFullProfile(BaseModel):
    header: LegislatorProfileHeaderRead
    available_years: list[int]
    selected_year: int
    activity: LegislatorActivityRead
    parliamentary_expenses: LegislatorExpenseSummaryRead


class VoteRead(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    legislator_id: int
    legislator_name: str | None
    party: str | None
    uf: str | None
    legislature_id: int | None
    value: VoteValue
    justification: VoteJustificationRead | None = None


class VotingSessionDetail(VotingSessionSummary):
    proposition: PropositionSummary
    votes: list[VoteRead]


class UserProfileRead(BaseModel):
    id: int
    uf: str | None
    first_login_at: dt.datetime


class UserProfileUpdate(BaseModel):
    uf: str = Field(min_length=2, max_length=2)


class UserVoteWrite(BaseModel):
    value: UserVoteValue
    weight: UserVoteWeight | None = None


class UserVoteRead(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    proposition: PropositionSummary
    value: UserVoteValue
    weight: float
    updated_at: dt.datetime


class ThemeWeightWrite(BaseModel):
    weight: UserVoteWeight


class ThemeWeightRead(BaseModel):
    theme: ThemeSummary
    weight: float
    updated_at: dt.datetime | None = None


class SimilarityScope(StrEnum):
    STATE = "STATE"
    NATIONWIDE = "NATIONWIDE"


class SimilarityWeightingMode(StrEnum):
    THEME = "THEME"


class SimilarityResult(BaseModel):
    legislator: LegislatorSummary
    raw_score: float
    smoothed_score: float
    overlap_count: int
    effective_sample_size: float
    wilson_lower: float
    confidence: ConfidenceLevel
    scope: SimilarityScope
    weighting_mode: SimilarityWeightingMode = SimilarityWeightingMode.THEME


class LegislatorClaimRead(BaseModel):
    legislator: LegislatorSummary
    official_subject: str
    status: LegislatorClaimStatus


class UFPropositionAnalytics(BaseModel):
    uf: str
    total_users: int
    for_count: int
    against_count: int
    for_percentage: float
    against_percentage: float
    minimum_group_size: int = 30
