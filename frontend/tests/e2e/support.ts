const API_BASE = process.env.PLAYWRIGHT_API_BASE_URL || "http://localhost:8000";

type Page<T> = {
  items: T[];
  total: number;
  page: number;
  size: number;
};

type ThemeSummary = {
  slug: string;
  name: string;
  description: string | null;
};

type PropositionSummary = {
  id: number;
  type_acronym: string;
  number: number;
  year: number;
  ementa: string;
  themes: ThemeSummary[];
  has_nominal_voting_sessions: boolean;
};

type PropositionDetail = PropositionSummary & {
  voting_sessions: Array<{ id: string }>;
  authors: Array<{ nome: string }>;
  tramitations: Array<{ descricao_tramitacao: string | null }>;
  full_text: string | null;
  full_text_source_url: string | null;
};

type VoteRow = {
  legislator_id: number;
  legislator_name: string | null;
  party: string | null;
  uf: string | null;
  value: string;
};

type VotingSessionDetail = {
  id: string;
  description: string | null;
  proposition: PropositionSummary;
  votes: VoteRow[];
};

type LegislatorSummary = {
  id: number;
  name: string;
  party: string | null;
  uf: string | null;
  legislature_id: number | null;
  photo_url: string | null;
};

type LegislatorDetail = LegislatorSummary & {
  votes: Array<{ voting_session_id: string; proposition_id: number; proposition_label: string }>;
  terms: Array<{ legislature_id: number }>;
  vote_totals_by_year: Array<{ year: number }>;
};

type LegislatorFullProfile = {
  header: {
    name: string;
    civil_name: string | null;
  };
  selected_year: number;
  available_years: number[];
};

export type RealDataContext = {
  proposition: PropositionSummary;
  propositionDetail: PropositionDetail;
  votingSession: VotingSessionDetail;
  deputy: LegislatorDetail;
  deputyFullProfile: LegislatorFullProfile;
  theme: ThemeSummary | null;
  themes: ThemeSummary[];
};

export async function apiGet<T>(path: string, token?: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) {
    throw new Error(`GET ${path} failed with status ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function apiPut<T>(path: string, token: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`PUT ${path} failed with status ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function apiDelete(path: string, token: string): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "DELETE",
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  if (!response.ok) {
    throw new Error(`DELETE ${path} failed with status ${response.status}`);
  }
}

export async function loadRealDataContext(): Promise<RealDataContext> {
  const propositions = await apiGet<Page<PropositionSummary>>(
    "/api/v1/propositions?sort=recent_vote&size=50",
  );
  const proposition = propositions.items.find((item) => item.has_nominal_voting_sessions);
  if (!proposition) {
    throw new Error("No proposition with nominal voting sessions is available for e2e tests.");
  }

  const propositionDetail = await apiGet<PropositionDetail>(`/api/v1/propositions/${proposition.id}`);
  const firstSession = propositionDetail.voting_sessions[0];
  if (!firstSession) {
    throw new Error(`Proposition ${proposition.id} has no stored voting sessions.`);
  }

  const votingSession = await apiGet<VotingSessionDetail>(`/api/v1/voting-sessions/${firstSession.id}`);
  const referenceVote = votingSession.votes.find((vote) => vote.legislator_id) || votingSession.votes[0];
  if (!referenceVote) {
    throw new Error(`Voting session ${votingSession.id} has no vote rows.`);
  }

  const deputy = await apiGet<LegislatorDetail>(`/api/v1/legislators/${referenceVote.legislator_id}`);
  const deputyFullProfile = await apiGet<LegislatorFullProfile>(
    `/api/v1/legislators/${referenceVote.legislator_id}/full-profile`,
  );
  const themes = await apiGet<ThemeSummary[]>("/api/v1/themes");

  return {
    proposition,
    propositionDetail,
    votingSession,
    deputy,
    deputyFullProfile,
    theme: proposition.themes[0] || themes[0] || null,
    themes,
  };
}

export function propositionLabel(proposition: { type_acronym: string; number: number; year: number }): string {
  return `${proposition.type_acronym} ${proposition.number}/${proposition.year}`;
}

export function uniqueToken(label: string): string {
  return `e2e-${label}-${Date.now()}`;
}

export function searchTermFrom(text: string): string {
  const candidate = text
    .split(/\s+/)
    .map((item) => item.replace(/[^\p{L}\p{N}]/gu, ""))
    .find((item) => item.length >= 6);
  return candidate || text.slice(0, 8);
}
