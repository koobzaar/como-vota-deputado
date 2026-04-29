export type Page<T> = {
  items: T[];
  total: number;
  page: number;
  size: number;
};

export type ThemeSummary = {
  slug: string;
  name: string;
  description: string | null;
};

export type ThemeDetail = ThemeSummary & {
  is_active: boolean;
};

export type VoteValue = "SIM" | "NAO" | "ABSTENCAO" | "AUSENCIA";
export type UserVoteValue = "FOR" | "AGAINST";
export type WeightValue = 0.5 | 1.0 | 2.0;

export type VoteValueTotals = {
  sim: number;
  nao: number;
  abstencao: number;
  ausencia: number;
  total: number;
};

export type LatestNominalSessionSummary = {
  id: string;
  start_at: string | null;
  end_at: string | null;
  description: string | null;
  result: string | null;
  participation_rate: number;
  vote_totals: VoteValueTotals;
};

export type CurrentUserVoteSummary = {
  value: UserVoteValue;
  weight: number;
  updated_at: string;
};

export type PropositionSummary = {
  id: number;
  type_acronym: string;
  type_code: number | null;
  number: number;
  year: number;
  ementa: string;
  chamber_url: string | null;
  last_vote_at: string | null;
  interaction_count: number;
  themes: ThemeSummary[];
  has_nominal_voting_sessions: boolean;
  nominal_voting_sessions_count: number;
  latest_nominal_session: LatestNominalSessionSummary | null;
  current_user_vote: CurrentUserVoteSummary | null;
};

export type VotingSessionSummary = {
  id: string;
  start_at: string | null;
  end_at: string | null;
  description: string | null;
  result: string | null;
  participation_rate: number;
};

export type PropositionDetail = PropositionSummary & {
  voting_sessions: VotingSessionSummary[];
  descricao_tipo: string | null;
  data_apresentacao: string | null;
  ementa_detalhada: string | null;
  keywords: string[];
  official_status: PropositionStatus | null;
  authors: PropositionAuthor[];
  tramitations: PropositionTramitation[];
  full_text: string | null;
  full_text_status: string;
  full_text_source_url: string | null;
};

export type PropositionStatus = {
  data_hora: string | null;
  sequencia: number | null;
  orgao_sigla: string | null;
  orgao_uri: string | null;
  ultimo_relator_uri: string | null;
  regime: string | null;
  descricao_tramitacao: string | null;
  tipo_tramitacao_codigo: string | null;
  descricao_situacao: string | null;
  situacao_codigo: number | null;
  despacho: string | null;
  url: string | null;
  ambito: string | null;
  apreciacao: string | null;
  state: string;
};

export type PropositionAuthor = {
  uri: string | null;
  nome: string;
  tipo: string | null;
  ordem_assinatura: number | null;
  proponente: boolean;
};

export type PropositionTramitation = {
  data_hora: string | null;
  sequencia: number | null;
  orgao_sigla: string | null;
  orgao_uri: string | null;
  ultimo_relator_uri: string | null;
  regime: string | null;
  descricao_tramitacao: string | null;
  tipo_tramitacao_codigo: string | null;
  descricao_situacao: string | null;
  situacao_codigo: number | null;
  despacho: string | null;
  url: string | null;
  ambito: string | null;
  apreciacao: string | null;
};

export type VoteJustification = {
  source_url: string;
  text: string;
  updated_at: string;
};

export type VoteRead = {
  legislator_id: number;
  legislator_name: string | null;
  party: string | null;
  uf: string | null;
  legislature_id: number | null;
  value: VoteValue;
  justification: VoteJustification | null;
};

export type VotingSessionDetail = VotingSessionSummary & {
  proposition: PropositionSummary;
  votes: VoteRead[];
};

export type LegislatorSummary = {
  id: number;
  name: string;
  party: string | null;
  uf: string | null;
  legislature_id: number | null;
  photo_url: string | null;
  is_active: boolean;
};

export type LegislatorTerm = {
  legislature_id: number;
  party: string | null;
  uf: string | null;
  start_date: string | null;
  end_date: string | null;
};

export type LegislatorOrgao = {
  camara_orgao_id: number;
  orgao_sigla: string | null;
  orgao_nome: string | null;
  cargo: string | null;
  start_date: string | null;
  end_date: string | null;
};

export type LegislatorVote = {
  voting_session_id: string;
  proposition_id: number;
  proposition_label: string;
  vote_date: string | null;
  value: VoteValue;
  party: string | null;
  uf: string | null;
  justification: VoteJustification | null;
};

export type LegislatorVoteYearSummary = {
  year: number;
  propositions_count: number;
  voting_sessions_count: number;
  vote_totals: VoteValueTotals;
};

export type LegislatorDetail = LegislatorSummary & {
  email: string | null;
  civil_name: string | null;
  gender: string | null;
  birth_date: string | null;
  birth_uf: string | null;
  birth_city: string | null;
  education: string | null;
  website: string | null;
  office_info: {
    nome: string | null;
    predio: string | null;
    sala: string | null;
    andar: string | null;
    telefone: string | null;
    email: string | null;
  } | null;
  terms: LegislatorTerm[];
  orgaos: LegislatorOrgao[];
  votes: LegislatorVote[];
  votes_total: number;
  votes_page: number;
  votes_size: number;
  vote_totals: VoteValueTotals;
  vote_totals_by_year: LegislatorVoteYearSummary[];
};

export type SectionState = "AVAILABLE" | "EMPTY" | "UNAVAILABLE";

export type CountMetric = {
  state: SectionState;
  count: number | null;
  detail: string | null;
};

export type LegislatorOfficialLink = {
  label: string;
  url: string;
};

export type LegislatorProfileHeader = {
  id: number;
  name: string;
  civil_name: string | null;
  photo_url: string | null;
  party: string | null;
  uf: string | null;
  legislature_id: number | null;
  legislature_period: string | null;
  mandate_label: string | null;
  status_label: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  birth_date: string | null;
  birth_place: string | null;
  education: string | null;
  website: string | null;
  official_page_url: string;
  links: LegislatorOfficialLink[];
};

export type LegislatorSpeech = {
  occurred_at: string | null;
  speech_type: string | null;
  summary: string | null;
  keywords: string[];
  text_url: string | null;
  audio_url: string | null;
  video_url: string | null;
};

export type LegislatorEvent = {
  id: number;
  description_type: string | null;
  description: string | null;
  started_at: string | null;
  ended_at: string | null;
  situation: string | null;
  organ_labels: string[];
  location: string | null;
  record_url: string | null;
};

export type LegislatorAuthoredProposition = {
  id: number;
  label: string;
  ementa: string | null;
  presented_at: string | null;
};

export type LegislatorActivity = {
  authored_propositions: CountMetric;
  nominal_votes: CountMetric;
};

export type LegislatorMembership = {
  camara_orgao_id: number;
  orgao_sigla: string | null;
  orgao_nome: string | null;
  cargo: string | null;
  start_date: string | null;
  end_date: string | null;
};

export type LegislatorMembershipSection = {
  state: SectionState;
  titular: LegislatorMembership[];
  suplente: LegislatorMembership[];
  others: LegislatorMembership[];
};

export type LegislatorRole = {
  title: string;
  bancada_name: string | null;
  bancada_type: string | null;
  started_at: string | null;
  ended_at: string | null;
};

export type LegislatorRolesSection = {
  state: SectionState;
  items: LegislatorRole[];
};

export type LegislatorOccupation = {
  title: string | null;
  entity: string | null;
  entity_uf: string | null;
  entity_country: string | null;
  start_year: number | null;
  end_year: number | null;
};

export type LegislatorProfession = {
  title: string;
  cod_tipo_profissao: number | null;
  recorded_at: string | null;
};

export type LegislatorHistoricalStatus = {
  occurred_at: string | null;
  legislature_id: number | null;
  party: string | null;
  uf: string | null;
  status: string | null;
  electoral_condition: string | null;
  description: string | null;
};

export type LegislatorFrente = {
  id: number;
  title: string;
  legislature_id: number | null;
};

export type MonthlyAmount = {
  month: number;
  amount: number;
};

export type CategoryAmount = {
  category: string;
  amount: number;
};

export type LegislatorExpenseSummary = {
  state: SectionState;
  total_spent: number;
  records_count: number;
  monthly_totals: MonthlyAmount[];
  top_categories: CategoryAmount[];
};

export type LegislatorFullProfile = {
  header: LegislatorProfileHeader;
  available_years: number[];
  selected_year: number;
  activity: LegislatorActivity;
  parliamentary_expenses: LegislatorExpenseSummary;
};

export type UserProfile = {
  id: number;
  uf: string | null;
  first_login_at: string;
};

export type UserVote = {
  proposition: PropositionSummary;
  value: UserVoteValue;
  weight: number;
  updated_at: string;
};

export type ThemeWeight = {
  theme: ThemeSummary;
  weight: number;
  updated_at: string | null;
};

export type SimilarityResult = {
  legislator: LegislatorSummary;
  raw_score: number;
  smoothed_score: number;
  overlap_count: number;
  effective_sample_size: number;
  wilson_lower: number;
  confidence: "LOW" | "MEDIUM" | "HIGH";
  scope: "STATE" | "NATIONWIDE";
  weighting_mode: "THEME";
};

export type UFAnalytics = {
  uf: string;
  total_users: number;
  for_count: number;
  against_count: number;
  for_percentage: number;
  against_percentage: number;
  minimum_group_size: number;
};
