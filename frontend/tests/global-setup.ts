import { execFileSync } from "child_process";
import path from "path";

type PropositionPage = {
  items: Array<{ has_nominal_voting_sessions: boolean }>;
};

const REPO_ROOT =
  path.basename(process.cwd()) === "frontend" ? path.resolve(process.cwd(), "..") : process.cwd();
const API_BASE = "http://localhost:8000";
const RESET_SQL = `
TRUNCATE TABLE
  legislator_vote_justifications,
  legislator_claims,
  user_theme_weights,
  user_votes,
  votes,
  voting_sessions,
  proposition_themes,
  themes,
  legislators,
  propositions,
  users,
  etl_runs
RESTART IDENTITY CASCADE;
`.trim();

async function waitForBackend() {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${API_BASE}/health`);
      if (response.ok) {
        return;
      }
    } catch {
      // Keep polling until the API container is ready.
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error(`Backend is not reachable at ${API_BASE}. Start docker compose first.`);
}

function dockerComposeExec(args: string[]) {
  execFileSync("docker", ["compose", "exec", "-T", ...args], {
    cwd: REPO_ROOT,
    stdio: "inherit",
  });
}

async function hasVotablePropositions() {
  const response = await fetch(`${API_BASE}/api/v1/propositions?sort=recent_vote&size=20`);
  if (!response.ok) {
    throw new Error(`Failed to inspect proposition catalog after ETL: ${response.status}`);
  }
  const body = (await response.json()) as PropositionPage;
  return body.items.some((item) => item.has_nominal_voting_sessions);
}

async function bootstrapRealData() {
  dockerComposeExec([
    "postgres",
    "psql",
    "-U",
    "astraea",
    "-d",
    "astraea",
    "-v",
    "ON_ERROR_STOP=1",
    "-c",
    RESET_SQL,
  ]);

  const currentYear = new Date().getUTCFullYear();
  const candidateYears = [currentYear, currentYear - 1, currentYear - 2, currentYear - 3];

  for (const year of candidateYears) {
    dockerComposeExec([
      "api",
      "astraea-etl",
      "--start-date",
      `${year}-01-01`,
      "--end-date",
      `${year}-12-31`,
      "--max-propositions",
      "600",
    ]);
    if (await hasVotablePropositions()) {
      return;
    }
  }

  throw new Error(
    `Real-data bootstrap did not load any votable propositions from the candidate years ${candidateYears.join(", ")}.`,
  );
}

export default async function globalSetup() {
  await waitForBackend();
  await bootstrapRealData();
}
