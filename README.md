# Astraea

Astraea is a public-interest backend for Brazilian legislative transparency. It ingests official data from the Câmara dos Deputados Dados Abertos API, stores nominal voting records in PostgreSQL, exposes public legislative data, and computes personalized voter-legislator similarity scores.

The backend is deliberately non-editorial. It stores official proposition summaries verbatim, preserves distinct legislative vote states, and does not classify, summarize, or interpret legislation.

Full backend documentation is available in [docs/backend.md](docs/backend.md).

## Current Scope

- Python 3.12+ with FastAPI.
- PostgreSQL with SQLAlchemy 2 async ORM and Alembic migrations.
- REST-only ETL against `https://dadosabertos.camara.leg.br/api/v2`.
- Public JSON API under `/api/v1`.
- Development bearer authentication for user profile/vote/similarity endpoints.
- Curated proposition themes and user theme weights.
- Theme-weighted Bayesian-smoothed similarity ranking with Wilson confidence metadata.
- Mock verified legislator vote justifications with required source URLs.
- Public proposition-by-UF analytics with k-anonymity threshold.
- No real Google OAuth, real official legislator auth, Senate data, jabuti detection, or editorial content.

## Local Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
docker compose up -d postgres
alembic upgrade head
uvicorn astraea.main:app --reload
```

Run the backend API and PostgreSQL together with Docker Compose:

```bash
docker compose up --build api postgres
```

Load recent real Câmara data:

```bash
docker compose exec api astraea-etl --start-date 2025-01-01 --end-date 2025-12-31 --max-propositions 600
docker compose exec api astraea-etl --start-date 2024-01-01 --end-date 2024-12-31 --max-propositions 600
```

The ETL now processes each year recent-first, so bounded runs populate real recently-voted propositions
before older proposition shells.

Run the development frontend:

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

Run tests:

```bash
pytest
ruff check .
cd frontend
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

## Public Endpoints

- `GET /health`
- `GET /api/v1/propositions`
- `GET /api/v1/propositions/{id}`
- `GET /api/v1/voting-sessions/{id}`
- `GET /api/v1/legislators`
- `GET /api/v1/legislators/{id}`
- `GET /api/v1/themes`
- `GET /api/v1/themes/{slug}`
- `GET /api/v1/analytics/propositions/{id}/uf`

## Authenticated Endpoints

Development auth uses `Authorization: Bearer <stable-subject>` while `ASTRAEA_MOCK_AUTH_ENABLED=true`.

- `GET /api/v1/me`
- `PUT /api/v1/me`
- `PUT /api/v1/me/votes/{proposition_id}`
- `GET /api/v1/me/votes`
- `GET /api/v1/me/theme-weights`
- `PUT /api/v1/me/theme-weights/{theme_slug}`
- `GET /api/v1/me/similarity`
- `GET /api/v1/legislators/me`
- `PUT /api/v1/legislators/me/votes/{voting_session_id}/justification`
- `DELETE /api/v1/legislators/me/votes/{voting_session_id}/justification`

User votes accept `value` plus optional `weight`, where `weight` must be `0.5`, `1.0`, or `2.0`.
When omitted, new votes default to `1.0` and updates preserve the existing weight.

## Data Integrity Rules

- Câmara IDs and URIs are preserved for traceability.
- Proposition ementas are stored verbatim.
- Legislative votes remain distinct: `SIM`, `NAO`, `ABSTENCAO`, `AUSENCIA`.
- Abstention and absence are never merged.
- Participation rate is stored per voting session and used in the absence penalty.
- Secrets are loaded from environment variables only.

The mathematical contract is documented in [docs/similarity.md](docs/similarity.md).
