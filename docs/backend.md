# Astraea Backend Documentation

This document is the canonical backend reference for Astraea. It describes the implemented backend as it exists in this repository: architecture, data model, ETL behavior, public API, authenticated API, similarity math, configuration, migrations, tests, and the major product decisions behind each part.

The backend is intentionally non-editorial. It does not summarize legislation, judge whether a bill is good or bad, detect `jabutis`, rank deputies globally, or infer opinions that were not recorded. It stores official public data from the Brazilian Chamber of Deputies and computes transparent mathematical similarity between a user and legislators.

## Current Implementation Status

Implemented:

- FastAPI application with versioned API prefix `/api/v1`.
- PostgreSQL-oriented async SQLAlchemy ORM models.
- Alembic migrations for legislative data, users, votes, and weighted user preferences.
- Câmara dos Deputados Dados Abertos REST client.
- Incremental-style idempotent ETL service and CLI entrypoint.
- Public read API for propositions, voting sessions, and legislators.
- Development bearer authentication for user-specific endpoints.
- User profile with declared Brazilian UF.
- User proposition votes with persisted importance weights.
- Curated thematic categories and per-user theme weights.
- Theme-weighted voter-legislator similarity ranking.
- Mock verified legislator profile flow and sourced vote justifications.
- Public proposition-by-UF analytics with `k >= 30` anonymity.
- Bayesian smoothing and Wilson confidence metadata.
- Automated tests for API, ETL, Câmara client, migrations, normalizers, and similarity math.

Not implemented yet:

- Real Google OAuth token validation.
- Production rate limiting.
- Production authorization scopes.
- Real-time Câmara updates or webhooks.
- Senate data.
- Editorial commentary, summaries, fact checking, or `jabuti` classification.
- Global platform-wide ranking that claims any legislator is objectively better than another.

## Repository Map

Important paths:

| Path | Purpose |
| --- | --- |
| `src/astraea/main.py` | FastAPI app factory, middleware, router registration, uvicorn entrypoint. |
| `src/astraea/config.py` | Environment-backed settings. |
| `src/astraea/api/deps.py` | Database session dependency and development bearer auth dependency. |
| `src/astraea/api/schemas.py` | Pydantic response/request schemas shared by routes. |
| `src/astraea/api/v1/*.py` | Versioned API route modules. |
| `src/astraea/db/models.py` | SQLAlchemy ORM models and enum values. |
| `src/astraea/camara/client.py` | Thin async HTTP client for Câmara Dados Abertos. |
| `src/astraea/camara/normalizers.py` | API payload normalization helpers. |
| `src/astraea/etl/service.py` | Câmara ETL service and persistence logic. |
| `src/astraea/etl/cli.py` | `astraea-etl` command line entrypoint. |
| `src/astraea/similarity.py` | Pure similarity math engine. |
| `alembic/versions/*.py` | Database migrations. |
| `tests/*.py` | Test suite. |
| `docs/similarity.md` | Compact mathematical contract for the scoring algorithm. |

## Runtime Stack

The backend is a Python 3.12 project.

Core dependencies:

| Dependency | Role |
| --- | --- |
| FastAPI | HTTP API framework and OpenAPI generation. |
| SQLAlchemy async ORM | Database modeling and async query execution. |
| Alembic | Database migrations. |
| asyncpg | PostgreSQL async driver. |
| httpx | Async HTTP client for Câmara API requests and API tests. |
| pydantic-settings | Environment-backed application settings. |
| uvicorn | Development ASGI server. |
| pytest / pytest-asyncio | Test runner. |
| aiosqlite | SQLite async test database driver. |
| ruff | Linting. |

The application is PostgreSQL-oriented in production, but tests use SQLite through `aiosqlite`.

## Configuration

Settings live in `src/astraea/config.py` and are loaded from environment variables, including `.env` during local development.

| Setting | Environment Variable | Default | Meaning |
| --- | --- | --- | --- |
| `environment` | `ASTRAEA_ENVIRONMENT` | `development` | Logical runtime environment. |
| `database_url` | `DATABASE_URL` | `postgresql+asyncpg://astraea:astraea@localhost:5432/astraea` | SQLAlchemy async database URL. |
| `api_v1_prefix` | hardcoded setting | `/api/v1` | API version prefix. |
| `cors_origins_raw` | `ASTRAEA_CORS_ORIGINS` | localhost origins | Comma-separated allowed CORS origins. |
| `camara_base_url` | `CAMARA_BASE_URL` | `https://dadosabertos.camara.leg.br/api/v2` | Base URL for Câmara Dados Abertos. |
| `camara_timeout_seconds` | `CAMARA_TIMEOUT_SECONDS` | `30.0` | Câmara HTTP timeout. |
| `camara_max_retries` | `CAMARA_MAX_RETRIES` | `3` | Câmara retry count after failures. |
| `global_mean_similarity` | `ASTRAEA_GLOBAL_MEAN_SIMILARITY` | `0.48` | Bayesian prior mean for similarity smoothing. |
| `bayesian_prior_strength` | `ASTRAEA_BAYESIAN_PRIOR_STRENGTH` | `4.0` | Bayesian pseudo-count used in smoothing. |
| `mock_auth_enabled` | `ASTRAEA_MOCK_AUTH_ENABLED` | `true` | Enables development bearer auth behavior. |

Design decisions:

- Secrets are loaded only from environment variables.
- `.env.example` documents required variables with placeholder values.
- The app does not commit any real credentials.
- Similarity constants are configurable because they affect ranking behavior and may need calibration as real usage data accumulates.

## Application Startup

`create_app()` in `src/astraea/main.py` constructs the FastAPI app.

Startup behavior:

- Builds an async SQLAlchemy engine from `DATABASE_URL`.
- Builds an `async_sessionmaker` with `expire_on_commit=False`.
- Stores settings, engine, and sessionmaker on `app.state`.
- Registers CORS middleware.
- Registers `/health`.
- Registers versioned API routes under `/api/v1`.
- Disposes the engine on shutdown.

Current CORS behavior:

- `allow_origins` comes from `ASTRAEA_CORS_ORIGINS`.
- `allow_credentials` is `False`.
- Allowed methods are `GET`, `PUT`, `DELETE`, and `OPTIONS`.
- All headers are accepted.

Decision:

- The API is versioned from the beginning to allow future breaking changes without disrupting existing consumers.
- `PUT` is used for user vote upserts because the operation is idempotent at the resource level: a user has one current vote per proposition.

## Authentication Model

Authentication is implemented as a development bearer-token placeholder in `src/astraea/api/deps.py`.

Current behavior:

- Authenticated endpoints require `Authorization: Bearer <stable-subject>`.
- The bearer token string is treated as the stable `auth_subject`.
- If a user with that `auth_subject` exists, it is returned.
- If no user exists, one is created automatically.
- The user record stores only `auth_subject`, `uf`, timestamps, and first login time.
- No email, full name, profile photo, or Google metadata is stored.

Failure behavior:

| Condition | Status | Detail |
| --- | --- | --- |
| Missing bearer token | `401` | `Missing bearer token` |
| Empty bearer token | `401` | `Invalid bearer token` |
| `ASTRAEA_MOCK_AUTH_ENABLED=false` | `501` | `Authentication provider is not configured` |

Decision:

- The placeholder allows business logic, tests, and frontend integration to progress without committing to a production OAuth implementation.
- The real production implementation should replace token validation behind `get_current_user` without changing route business logic.
- User data collection is intentionally minimal because political preferences are sensitive data under LGPD.
- Verified-legislator endpoints currently use a mock official bearer subject in the form `official:<camara_id>`.
- A real official authentication provider should replace this mock while preserving the claim/justification domain model.

## Database Model

Models are defined in `src/astraea/db/models.py`.

### `Legislator`

Represents a federal deputy known to Câmara Dados Abertos.

Important fields:

| Field | Meaning |
| --- | --- |
| `id` | Internal database primary key. |
| `camara_id` | Câmara deputy identifier, unique and exposed through API responses. |
| `uri` | Câmara API URI when available. |
| `name` | Deputy name. |
| `name_normalized` | Accent-insensitive uppercase search key for deputy name. |
| `current_party` | Current or most recently observed party acronym. |
| `current_party_normalized` | Accent-insensitive uppercase search key for party filtering. |
| `current_uf` | Current or most recently observed state acronym. |
| `current_legislature_id` | Current or most recently observed legislature ID. |
| `photo_url` | Câmara profile image URL when available. |
| `email` | Câmara public email when available. |

Relationships:

- `terms`: legislative term snapshots.
- `votes`: individual voting-session records.

Decision:

- API responses use `camara_id`, not internal `id`, so clients can cross-reference official Câmara data.
- Party and UF are stored both on the legislator and on each vote because affiliations can change over time.

### `LegislatorTerm`

Stores observed party/UF/legislature combinations for a legislator.

Important fields:

| Field | Meaning |
| --- | --- |
| `legislator_id` | Internal FK to `legislators`. |
| `legislature_id` | Câmara legislature identifier, such as `56` or `57`. |
| `party` | Party acronym during that observed term. |
| `uf` | State acronym during that observed term. |
| `start_date`, `end_date` | Optional term boundaries, currently usually null from ETL snapshots. |

Constraint:

- Unique on `(legislator_id, legislature_id, party, uf)`.

Decision:

- The table preserves historical term context without pretending to fully solve every party-switching edge case.

### `LegislatorOrgao`

Stores Câmara organ and committee membership rows for a legislator.

Important fields:

| Field | Meaning |
| --- | --- |
| `legislator_id` | Internal FK to `legislators`. |
| `camara_orgao_id` | Official Câmara organ identifier. |
| `orgao_sigla` | Official short organ acronym. |
| `orgao_nome` | Official organ name, stored as text because some committee names exceed 255 characters. |
| `cargo` | Membership role, such as titular or suplente. |
| `start_date`, `end_date` | Membership date range when provided by Câmara. |

### `Proposition`

Represents a Câmara proposition that has at least one nominal voting session ingested by the platform.

Important fields:

| Field | Meaning |
| --- | --- |
| `id` | Internal database primary key. |
| `camara_id` | Official Câmara proposition identifier, unique and exposed through API responses. |
| `uri` | Câmara API URI. |
| `type_acronym` | Proposition type, such as `PL`, `PEC`, `PLP`, `MPV`. |
| `type_code` | Câmara numeric type code when available. |
| `number` | Official proposition number. |
| `year` | Official proposition year. |
| `ementa` | Official summary, stored verbatim. |
| `chamber_url` | Official Câmara web page URL. |
| `last_vote_at` | Most recent nominal voting session timestamp known to the platform, nullable for catalog-only propositions. |
| `interaction_count` | Number of distinct users with an active vote for the proposition. |
| `raw_payload` | Raw Câmara payload for auditability. |

Relationships:

- `voting_sessions`: nominal voting sessions.
- `user_votes`: user preference records.

Decision:

- The platform stores `ementa` verbatim and does not translate, summarize, classify, or editorialize it.
- `interaction_count` supports organic sorting by platform engagement without editorial curation.

### `UserVote`

Represents the current persisted lifecycle record for one user/proposition preference.

Important fields:

| Field | Meaning |
| --- | --- |
| `value` | Current user preference, `FOR` or `AGAINST`. |
| `weight` | Legacy per-proposition importance weight. |
| `active` | Soft-delete flag. Inactive rows remain stored but must not appear in API responses, analytics, or similarity calculations. |

### `VotingSession`

Represents one nominal voting event.

Important fields:

| Field | Meaning |
| --- | --- |
| `camara_id` | Câmara voting identifier, unique and exposed through API responses. |
| `proposition_id` | Internal FK to `propositions`. |
| `start_at`, `end_at` | Voting timestamps when available. |
| `description` | Official voting description. |
| `result` | Official voting result text when available. |
| `participation_rate` | Ratio of non-absent recorded voters to active deputies. |
| `raw_payload` | Raw Câmara payload for auditability. |

Relationships:

- `proposition`: parent proposition.
- `votes`: individual deputy votes.

Decision:

- `participation_rate` is computed at ETL time because it is required by the similarity algorithm’s absence penalty.

### `Vote`

Represents a legislator’s action in one voting session.

Allowed values:

| Value | Meaning |
| --- | --- |
| `SIM` | Deputy voted yes. |
| `NAO` | Deputy voted no. |
| `ABSTENCAO` | Deputy formally abstained or registered obstruction mapped to formal non-yes/no action. |
| `AUSENCIA` | Deputy was absent or computed absent from the active roster. |

Important fields:

| Field | Meaning |
| --- | --- |
| `voting_session_id` | Internal FK to `voting_sessions`. |
| `legislator_id` | Internal FK to `legislators`. |
| `value` | One of the four vote states. |
| `party`, `uf`, `legislature_id` | Vote-time context snapshot. |
| `legislator_name` | Vote-time name snapshot. |
| `raw_payload` | Raw Câmara vote payload or computed absence marker. |

Constraint:

- Unique on `(voting_session_id, legislator_id)`.

Decision:

- Abstention and absence must never be merged. The similarity algorithm treats them differently.

### `User`

Represents a citizen account as known to the platform.

Important fields:

| Field | Meaning |
| --- | --- |
| `auth_subject` | Stable authentication subject, currently the development bearer string. |
| `uf` | Declared Brazilian state of residence. |
| `first_login_at` | Timestamp of first account creation. |

Relationships:

- `votes`: user proposition preferences.

Decision:

- The backend intentionally does not store email, full name, profile photo, or OAuth metadata.

### `UserVote`

Represents one user’s current preference on one proposition.

Important fields:

| Field | Meaning |
| --- | --- |
| `user_id` | Internal FK to `users`. |
| `proposition_id` | Internal FK to `propositions`. |
| `value` | `FOR` or `AGAINST`. |
| `weight` | User-declared importance, one of `0.5`, `1.0`, or `2.0`. |

Constraint:

- Unique on `(user_id, proposition_id)`.

Decision:

- Users only have binary proposition preferences.
- Users can update a preference, and only the latest preference is stored.
- Proposition weights are preserved for backward compatibility, but the default similarity endpoint now uses theme weights.

### `Theme`

Represents a curated descriptive category for propositions.

Important fields:

| Field | Meaning |
| --- | --- |
| `slug` | Stable API identifier, such as `economia` or `educacao`. |
| `name` | Human-readable category name. |
| `description` | Short neutral description. |
| `is_active` | Whether the theme is exposed by public endpoints. |

Decision:

- Themes are curated metadata, not editorial judgments.
- The backend does not infer themes with AI.

### `PropositionTheme`

Maps propositions to one or more themes.

Constraint:

- Unique on `(proposition_id, theme_id)`.

Decision:

- The many-to-many mapping supports propositions that legitimately touch multiple policy areas.

### `UserThemeWeight`

Stores one user's importance weight for a theme.

Allowed weights:

- `0.5`
- `1.0`
- `2.0`

Decision:

- Category weighting replaces proposition-level weighting in the default similarity calculation because it is more usable for citizens.

### `LegislatorClaim`

Links a verified official subject to a legislator profile.

Current statuses:

- `PENDING`
- `APPROVED`
- `REJECTED`
- `REVOKED`

Decision:

- The current implementation auto-creates approved claims for mock official bearer subjects, but the table is ready for a stricter provider later.

### `LegislatorVoteJustification`

Stores one optional sourced justification for a legislator's vote.

Important fields:

| Field | Meaning |
| --- | --- |
| `vote_id` | Vote being justified, unique. |
| `legislator_id` | Legislator who provided the justification. |
| `source_url` | Required public HTTP/HTTPS source URL. |
| `text` | Legislator-provided explanation text. |

Decision:

- This is the only user-generated content layer currently accepted because it is attributable to the legislator and source-bound.

### `ETLRun`

Records ETL execution metadata.

Important fields:

| Field | Meaning |
| --- | --- |
| `status` | `RUNNING`, `SUCCESS`, or `FAILED`. |
| `started_at`, `finished_at` | Execution timestamps. |
| `start_date`, `end_date` | Requested date range. |
| `propositions_count` | Processed propositions count. |
| `voting_sessions_count` | Processed sessions count. |
| `votes_count` | Processed votes count, including computed absences. |
| `errors` | Structured per-entity errors when recoverable. |
| `message` | Top-level failure message when the run fails. |

Decision:

- ETL runs are auditable and can fail without corrupting previously stored data.

## Migrations

Current migrations:

| Revision | Purpose |
| --- | --- |
| `0001_initial` | Legislative data schema: legislators, terms, propositions, sessions, votes, ETL runs. |
| `0002_phase_2_users_similarity` | Users and binary user votes. |
| `0003_weighted_user_votes` | Persisted user vote weights. |
| `0004_themes_legislator_profiles_analytics` | Themes, theme weights, verified legislator claims, vote justifications, and seeded default themes. |

Migration command:

```bash
alembic upgrade head
```

Decision:

- Every schema change must have a migration.
- Tests include an Alembic upgrade check against SQLite to catch migration syntax and metadata issues.

## Câmara API Client

The Câmara transport client lives in `src/astraea/camara/client.py`.

Responsibilities:

- Send async HTTP GET requests to Dados Abertos.
- Accept JSON responses only.
- Validate that collection responses contain list-like `dados`.
- Follow pagination using `links` entries where `rel == "next"`.
- Retry transient HTTP or JSON failures using exponential backoff.
- Expose thin endpoint helpers:
  - `iter_propositions`
  - `get_proposition`
  - `iter_proposition_votings`
  - `get_voting_session`
  - `iter_voting_votes`
  - `iter_deputies`

Decision:

- The client stays close to the Câmara API shape.
- Application-specific mapping belongs in ETL and normalizers, not in the transport layer.

## Normalization

Normalization helpers live in `src/astraea/camara/normalizers.py`.

Important behavior:

- Text vote values are normalized by stripping accents and uppercasing.
- `SIM`, `S`, `YES` map to `VoteValue.SIM`.
- `NAO`, `NÃO`, `N`, `NO` map to `VoteValue.NAO`.
- `ABSTENCAO`, `ABSTENÇÃO`, and `ABSTENCAO TOTAL` map to `VoteValue.ABSTENCAO`.
- `OBSTRUCAO` and `OBSTRUÇÃO` map to `VoteValue.ABSTENCAO`.
- `AUSENCIA`, `AUSÊNCIA`, and `AUSENTE` map to `VoteValue.AUSENCIA`.
- Datetime strings are parsed as timezone-aware UTC when no timezone is supplied.
- Legislature ID is inferred from voting year when missing, using Câmara's modern
  four-year legislature sequence from legislature `48` in `1987` onward.

Decision:

- Obstruction is preserved as a formal non-yes/no parliamentary action within the current four-state domain by mapping it to `ABSTENCAO`.
- The raw payload remains stored so this mapping remains auditable.

## ETL Pipeline

The ETL service lives in `src/astraea/etl/service.py`.

CLI usage:

```bash
astraea-etl --start-date 2019-01-01 --end-date 2019-12-31 --max-propositions 10
```

The CLI prints progress by default, including current phase, year, file counts, throughput, and cumulative ETL totals. Use `--quiet` to suppress progress lines and print only the final summary. PostgreSQL runs use bulk upserts by default; tune chunk size with `--batch-size 5000` if memory or database parameter limits require a smaller batch.

Default date range:

- Start: `2019-01-01`.
- End: current UTC date.

High-level flow:

1. Create an `ETLRun` with status `RUNNING`.
2. Infer Câmara legislatures overlapping the selected date range and sync only those deputy rosters. For example, `2019-01-01..2026-04-29` syncs legislatures `56` and `57`; a 2019-only run syncs `56`.
3. Enrich deputy bio fields from `/deputados/{id}` only when stored bio fields are still empty.
4. Upsert committee memberships from the official bulk files `orgaosDeputados-L{legislatura}.json`, one file per synced legislature. If one of those files fails, the ETL records an error and continues with proposition and vote ingestion.
5. Iterate years from `start_date.year` to `end_date.year`.
6. For each year in the date range, read the official yearly proposition file `proposicoes-{ano}.json`.
7. Upsert every proposition in the file, including propositions with no nominal voting sessions.
8. For each voting year in the date range, read the official yearly voting file `votacoes-{ano}.json` and filter sessions by the selected date range.
9. Use `votacoesProposicoes` to map each voting to affected propositions without walking `/votacoes` discovery endpoints.
10. Use `votacoesVotos` as the source for individual deputy vote rows; after in-range voting IDs are known, `votacoesVotos-{ano}.json` and `votacoesProposicoes-{ano}.json` are loaded concurrently.
11. Enrich missing or incomplete mapped propositions from the official `/proposicoes/{id}` detail endpoint before storing voting sessions; never create new `0/0` placeholder propositions from sparse vote-mapping rows.
12. Fetch active deputies for the voting session legislature when materializing computed absences. If a legislature cannot be inferred, official vote rows are still stored and computed absences are skipped with an ETL warning.
13. Upsert legislators and their observed term snapshots.
14. Upsert official vote records.
15. Insert computed `AUSENCIA` records for active deputies missing from the vote list.
16. Compute participation rate.
17. Update proposition `last_vote_at` only when a nominal voting session is stored.
18. Mark the run as `SUCCESS` or `FAILED`.

Idempotency model:

- Propositions are upserted by `camara_id`.
- Voting sessions are upserted by `camara_id`.
- Legislators are upserted by `camara_id`.
- Votes are upserted by `(voting_session_id, legislator_id)`.
- Legislator terms are upserted by `(legislator_id, legislature_id, party, uf)`.
- Rerunning ETL repairs existing incomplete propositions by reloading official detail data before processing their voting mappings.

Backfill runbook:

1. Run Alembic migrations to the current head.
2. Run `astraea-etl --start-date 2001-01-01 --end-date YYYY-12-31` for full modern Câmara coverage. The official files have all propositions from 2001 onward; earlier years have partial historical coverage according to Câmara's published dataset notes.
3. For a narrow repair, run the same command with the affected date range. Upserts make repeat runs safe.
4. Use `--max-propositions` only for development sampling, not for production repair.

Operational source choice:

- Yearly Câmara files are the broad discovery source for proposition catalog and voting ingestion.
- REST detail endpoints may be used for targeted enrichment, but the ETL should not enumerate propositions or voting sessions by per-entity REST calls during full backfill.
- Deputy rosters are range-scoped by overlapping legislature instead of syncing every historical deputy or only the current Chamber.
- Deputy committee memberships come from official `orgaosDeputados-L{legislatura}.json` bulk files instead of serialized per-deputy `/deputados/{id}/orgaos` REST calls during ETL startup.

Participation rate:

```text
participation_rate = actual_non_absent_votes / active_deputy_count
```

Fallback:

- If active roster data is unavailable, denominator falls back to the number of deputies present in the raw vote list.

Computed absences:

- Câmara vote endpoints may not return an explicit absence row for every active deputy.
- The ETL expands the active deputy roster and materializes absent deputies as `VoteValue.AUSENCIA`.
- Computed absence rows use raw payload marker `{"computed": true, "source": "active_roster"}`.

Decision:

- Absence needs to be materialized during ETL so the similarity engine can distinguish “legislator absent” from “data not joined in this query”.
- The ETL is intentionally not real-time. It is suitable for scheduled or manual refresh.

## Similarity Algorithm

The implementation lives in `src/astraea/similarity.py`.

The API-level matching code lives in `GET /api/v1/me/similarity`.

### Inputs

For a user and legislator pair, the algorithm considers only propositions where:

- The user has a `UserVote`.
- The legislator has at least one `Vote` in a voting session attached to that proposition.

User vote values:

| API Value | Internal Position |
| --- | --- |
| `FOR` | `+1` |
| `AGAINST` | `-1` |

Legislator vote values:

| Stored Value | Meaning |
| --- | --- |
| `SIM` | `+1` |
| `NAO` | `-1` |
| `ABSTENCAO` | midpoint |
| `AUSENCIA` | dynamic absence penalty |

Theme weights:

| Weight | Meaning |
| --- | --- |
| `0.5` | Low importance. |
| `1.0` | Normal importance. |
| `2.0` | High importance. |

The default similarity endpoint resolves a proposition's effective weight from its themes:

- One theme: use the user's weight for that theme.
- Multiple themes: use the arithmetic mean of the user's weights for those themes.
- Missing user theme weight: default to `1.0`.
- Unthemed proposition: default to `1.0`.
- Legacy per-proposition `UserVote.weight` remains stored but is not used by the default theme-weighted ranking.

### Accordance Function

For each session:

| User Preference | Legislator Vote | Accordance |
| --- | --- | --- |
| Same side | Same side | `1.0` |
| Opposite sides | Opposite sides | `0.0` |
| Any side | `ABSTENCAO` | `0.5` |
| Any side | `AUSENCIA` | `0.5 * (1 - participation_rate^2)` |

Decision:

- Abstention is a formal parliamentary action and is treated as neutral.
- Absence is treated as Missing Not At Random and receives a stronger penalty when session participation is high.

### Proposition Aggregation

Users vote on propositions, but a proposition can have multiple voting sessions.

The backend computes:

```text
proposition_accordance = mean(session_accordance_values_for_that_proposition)
```

Decision:

- Each proposition counts once in `overlap_count`.
- This prevents a proposition with many voting sessions from overpowering propositions with one voting session.

### Weighted Raw Similarity

For proposition-level accordances `A_i` and effective theme weights `w_i`:

```text
observed_sum = sum(w_i * A_i)
effective_sample_size = sum(w_i)
raw_score = observed_sum / effective_sample_size
```

Decision:

- Weighting is topologically invariant. If all weights are multiplied by the same positive constant, the raw similarity score does not change.
- The current closed theme-weight scale avoids arbitrary unbounded influence while still allowing issue salience.

### Bayesian Smoothing

The ranking score is:

```text
smoothed_score =
  (observed_sum + prior_strength * global_mean)
  / (effective_sample_size + prior_strength)
```

Defaults:

- `global_mean = 0.48`.
- `prior_strength = 4.0`.

Decision:

- Sparse matches are pulled toward the global mean.
- A user who rated only one high-salience proposition should not produce the same confidence as a user who rated many propositions.
- Weights affect both observed alignment and statistical momentum.

### Wilson Confidence

Wilson lower bound is computed with:

```text
wilson_lower =
  (p + z^2/(2n) - z * sqrt((p(1-p)/n) + z^2/(4n^2)))
  / (1 + z^2/n)
```

Where:

- `p = raw_score`.
- `n = effective_sample_size`.
- `z = 1.96`.

Confidence buckets:

| Bucket | Current Rule |
| --- | --- |
| `HIGH` | `effective_sample_size >= 20` and margin to Wilson lower bound is at most `0.15`. |
| `MEDIUM` | `effective_sample_size >= 5` and margin to Wilson lower bound is at most `0.30`. |
| `LOW` | Everything else. |

Decision:

- Wilson confidence is returned for UI display only.
- Ranking uses Bayesian-smoothed similarity, not Wilson lower bound.

### Ranking Order

Similarity results are sorted by:

1. `smoothed_score` descending.
2. `overlap_count` descending.
3. Legislator name ascending.

Decision:

- Ranking is personalized to one user.
- There is no global “best deputy” ranking.

## API Overview

All API responses are JSON.

Public endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health check. |
| `GET` | `/api/v1/propositions` | Paginated proposition listing. |
| `GET` | `/api/v1/propositions/{id}` | Proposition detail. |
| `GET` | `/api/v1/voting-sessions/{id}` | Voting session detail with votes. |
| `GET` | `/api/v1/legislators` | Paginated legislator listing. |
| `GET` | `/api/v1/legislators/{id}` | Legislator profile with voting history. |
| `GET` | `/api/v1/legislators/{id}/full-profile` | Lightweight annual deputy summary with quantitative metrics and expenses. |
| `GET` | `/api/v1/themes` | Active curated theme listing. |
| `GET` | `/api/v1/themes/{slug}` | Theme detail. |
| `GET` | `/api/v1/analytics/propositions/{id}/uf` | Anonymous proposition preference analytics by UF. |

Authenticated endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/me` | Current user profile. |
| `PUT` | `/api/v1/me` | Set declared UF. |
| `PUT` | `/api/v1/me/votes/{proposition_id}` | Upsert user vote and optional weight. |
| `DELETE` | `/api/v1/me/votes/{proposition_id}` | Soft-delete the current user vote. |
| `GET` | `/api/v1/me/votes` | List current user votes. |
| `GET` | `/api/v1/me/theme-weights` | List current user theme weights. |
| `PUT` | `/api/v1/me/theme-weights/{theme_slug}` | Upsert current user theme weight. |
| `GET` | `/api/v1/me/similarity` | Ranked personalized legislator similarity. |
| `GET` | `/api/v1/legislators/me` | Mock verified legislator profile. |
| `PUT` | `/api/v1/legislators/me/votes/{voting_session_id}/justification` | Upsert sourced vote justification. |
| `DELETE` | `/api/v1/legislators/me/votes/{voting_session_id}/justification` | Delete sourced vote justification. |

Common pagination response:

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "size": 20
}
```

Validation:

- Query/body validation failures return FastAPI `422`.
- Missing records return `404`.
- Auth failures return `401`.

## Endpoint Reference

### `GET /health`

Authentication:

- Public.

Purpose:

- Confirms the API process can execute a simple database query.

Internal behavior:

- Uses the async DB session dependency.
- Executes `select(1)`.
- Returns database status.

Response:

```json
{
  "status": "ok",
  "database": "ok"
}
```

Failure behavior:

- Database failures bubble up as server errors.

Decision:

- This endpoint is intentionally minimal. It does not perform deep Câmara API checks or ETL checks.

### `GET /api/v1/propositions`

Authentication:

- Public.

Purpose:

- Lists official Câmara propositions in the local catalog, including propositions with no nominal voting sessions yet.

Query parameters:

| Parameter | Type | Default | Validation | Meaning |
| --- | --- | --- | --- | --- |
| `page` | integer | `1` | `>= 1` | Page number. |
| `size` | integer | `20` | `1..100` | Page size. |
| `type` | string | null | none beyond route type | Proposition acronym filter, uppercased internally. |
| `year` | integer | null | `1900..2100` | Proposition year filter. |
| `search` | string | null | minimum length `1` | Case-insensitive text search plus structured references such as `PEC 3/2021`, `pec3/2021`, or embedded references like `PEC 3/2021 inteiro teor`. |
| `theme` | string | null | minimum length `1` | Curated theme slug filter. |
| `sort` | string | `recent_vote` | `recent_vote` or `interactions` | Sort mode. |

Sort behavior:

- `recent_vote`: `last_vote_at desc nullslast`, then `camara_id desc`.
- `interactions`: `interaction_count desc`, then `last_vote_at desc`.

Response item shape:

```json
{
  "id": 100,
  "type_acronym": "PL",
  "type_code": 139,
  "number": 10,
  "year": 2019,
  "ementa": "Official Câmara ementa",
  "chamber_url": "https://www.camara.leg.br/...",
  "last_vote_at": "2019-02-01T12:00:00Z",
  "interaction_count": 3,
  "themes": [],
  "has_nominal_voting_sessions": true,
  "nominal_voting_sessions_count": 1,
  "latest_nominal_session": null,
  "current_user_vote": null
}
```

Status codes:

- `200`: returns a page.
- `422`: invalid query parameters.

Decision:

- This endpoint intentionally has no ideological or editorial sort.
- `interactions` is allowed because it reflects platform activity, not a platform judgment.

### `GET /api/v1/propositions/{proposition_id}`

Authentication:

- Public.

Purpose:

- Returns one proposition by official Câmara proposition ID. `voting_sessions` can be empty for catalog-only propositions.

Path parameters:

| Parameter | Type | Meaning |
| --- | --- | --- |
| `proposition_id` | integer | Câmara proposition ID, not internal DB ID. |

Response:

```json
{
  "id": 100,
  "type_acronym": "PL",
  "type_code": 139,
  "number": 10,
  "year": 2019,
  "ementa": "Official Câmara ementa",
  "chamber_url": "https://www.camara.leg.br/...",
  "last_vote_at": "2019-02-01T12:00:00Z",
  "interaction_count": 3,
  "themes": [],
  "voting_sessions": [
    {
      "id": "123-abc",
      "start_at": "2019-02-01T12:00:00Z",
      "end_at": null,
      "description": "Votacao nominal",
      "result": "Aprovado",
      "participation_rate": 0.82
    }
  ]
}
```

Status codes:

- `200`: proposition found.
- `404`: proposition not found.

Decision:

- Voting sessions are included because a user vote is proposition-level while legislative votes are session-level.
- The response keeps the official Câmara ementa unchanged.

### `GET /api/v1/voting-sessions/{voting_session_id}`

Authentication:

- Public.

Purpose:

- Returns one voting session with its proposition and all individual deputy votes.

Path parameters:

| Parameter | Type | Meaning |
| --- | --- | --- |
| `voting_session_id` | string | Câmara voting session ID. |

Response:

```json
{
  "id": "123-abc",
  "start_at": "2019-02-01T12:00:00Z",
  "end_at": null,
  "description": "Votacao nominal",
  "result": "Aprovado",
  "participation_rate": 0.82,
  "proposition": {
    "id": 100,
    "type_acronym": "PL",
    "type_code": 139,
    "number": 10,
    "year": 2019,
    "ementa": "Official Câmara ementa",
    "chamber_url": "https://www.camara.leg.br/...",
    "last_vote_at": "2019-02-01T12:00:00Z",
    "interaction_count": 3,
    "themes": []
  },
  "votes": [
    {
      "legislator_id": 1,
      "legislator_name": "Deputada A",
      "party": "AAA",
      "uf": "SP",
      "legislature_id": 56,
      "value": "SIM",
      "justification": null
    }
  ]
}
```

Status codes:

- `200`: voting session found.
- `404`: voting session not found.

Decision:

- The complete vote list is exposed so users can audit the raw basis of similarity scores.
- Absence rows are included as first-class vote records when the ETL materialized them.

### `GET /api/v1/legislators`

Authentication:

- Public.

Purpose:

- Lists legislators with optional filters.

Query parameters:

| Parameter | Type | Default | Validation | Meaning |
| --- | --- | --- | --- | --- |
| `page` | integer | `1` | `>= 1` | Page number. |
| `size` | integer | `20` | `1..100` | Page size. |
| `uf` | string | null | length `2` | Current UF filter, uppercased internally. |
| `party` | string | null | length `1..40` | Partial, accent-insensitive current party filter. |
| `legislature_id` | integer | null | `>= 1` | Filters by observed legislator term. |
| `is_active` | boolean | null | boolean | Filters against the current real-world Câmara legislature inferred from today's UTC date. Use `legislature_id` for historical or range-synced rosters. |
| `name` | string | null | length `1..120` | Partial, accent-insensitive deputy name filter. |

Response item shape:

```json
{
  "id": 1,
  "name": "Deputada A",
  "party": "AAA",
  "uf": "SP",
  "legislature_id": 56,
  "photo_url": "https://..."
}
```

Status codes:

- `200`: returns a page.
- `422`: invalid query parameters.

Decision:

- There is no global quality ranking.
- Sorting is alphabetical by name.
- `is_active=true` means active in the current Câmara legislature, not merely active in the last ETL date range.

### `GET /api/v1/legislators/{legislator_id}`

Authentication:

- Public.

Purpose:

- Returns one legislator profile with term snapshots and paginated voting history.

Path parameters:

| Parameter | Type | Meaning |
| --- | --- | --- |
| `legislator_id` | integer | Câmara deputy ID, not internal DB ID. |

Query parameters:

| Parameter | Type | Default | Validation | Meaning |
| --- | --- | --- | --- | --- |
| `votes_page` | integer | `1` | `>= 1` | Voting history page number. |
| `votes_size` | integer | `20` | `1..100` | Voting history page size. |
| `year` | integer | null | `1900..2100` | Optional voting-history year filter. |

Response:

```json
{
  "id": 1,
  "name": "Deputada A",
  "party": "AAA",
  "uf": "SP",
  "legislature_id": 56,
  "photo_url": "https://...",
  "email": "dep@example.gov.br",
  "terms": [
    {
      "legislature_id": 56,
      "party": "AAA",
      "uf": "SP",
      "start_date": null,
      "end_date": null
    }
  ],
  "votes": [
    {
      "voting_session_id": "123-abc",
      "proposition_id": 100,
      "proposition_label": "PL 10/2019",
      "vote_date": "2019-02-01T12:00:00Z",
      "value": "SIM",
      "party": "AAA",
      "uf": "SP",
      "justification": null
    }
  ],
  "votes_total": 1,
  "votes_page": 1,
  "votes_size": 20,
  "vote_totals": {
    "sim": 1,
    "nao": 0,
    "abstencao": 0,
    "ausencia": 0,
    "total": 1
  },
  "vote_totals_by_year": [
    {
      "year": 2019,
      "propositions_count": 1,
      "voting_sessions_count": 1,
      "vote_totals": {
        "sim": 1,
        "nao": 0,
        "abstencao": 0,
        "ausencia": 0,
        "total": 1
      }
    }
  ]
}
```

Status codes:

- `200`: legislator found.
- `404`: legislator not found.
- `422`: invalid query parameters.

Decision:

- Voting history is paginated separately to prevent very large legislator profiles.
- `vote_totals` is computed over the full filtered history, not the current page.
- `vote_totals_by_year` is always grouped across stored vote rows with known vote dates.
- Vote-time party and UF are returned because current legislator metadata can differ from historical vote context.

### `GET /api/v1/legislators/{legislator_id}/full-profile`

Authentication:

- Public.

Purpose:

- Returns a lightweight annual deputy summary for one selected year.
- Combines locally stored Astraea data with a small subset of live Câmara deputy subresources.

Path parameters:

| Parameter | Type | Meaning |
| --- | --- | --- |
| `legislator_id` | integer | Câmara deputy ID, not internal DB ID. |

Query parameters:

| Parameter | Type | Default | Validation | Meaning |
| --- | --- | --- | --- | --- |
| `year` | integer | latest available | `1900..2100` | Restricts the year-scoped summary metrics and expense totals. |

Response shape:

- `header`: official identity, mandate, contact, and office details.
- `available_years`: selectable years derived from local term and voting records.
- `selected_year`: effective year used for the response.
- `activity`: authored propositions and nominal vote count only.
- `parliamentary_expenses`: year summary of `cota parlamentar` expense records from the official deputy expenses endpoint.

Status codes:

- `200`: legislator found and the aggregated page payload was built.
- `404`: legislator not found or requested year not available for that deputy.
- `422`: invalid query parameters.

Decision:

- This endpoint is page-oriented and intentionally separate from `GET /api/v1/legislators/{id}` so existing consumers keep the smaller stable voting-history contract.
- The payload is intentionally narrow to keep deputy pages responsive while preserving quantitative data that users can compare across years.

### `GET /api/v1/me`

Authentication:

- Required.

Purpose:

- Returns the current authenticated user profile.

Response:

```json
{
  "id": 1,
  "uf": "SP",
  "first_login_at": "2026-04-25T12:00:00Z"
}
```

Status codes:

- `200`: user exists or was created from bearer subject.
- `401`: missing or invalid bearer token.
- `501`: auth provider disabled and no real provider configured.

Decision:

- This is the smallest useful user profile for personalized state-first matching.

### `PUT /api/v1/me`

Authentication:

- Required.

Purpose:

- Sets or updates the user’s declared Brazilian state of residence.

Request body:

```json
{
  "uf": "SP"
}
```

Validation:

- `uf` must be exactly two characters by schema.
- The normalized uppercase value must be a valid Brazilian UF.

Supported UFs:

```text
AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO
```

Response:

```json
{
  "id": 1,
  "uf": "SP",
  "first_login_at": "2026-04-25T12:00:00Z"
}
```

Status codes:

- `200`: profile updated.
- `401`: missing or invalid bearer token.
- `422`: invalid request or invalid UF.

Decision:

- UF is required for state-first similarity because citizens typically first compare with representatives from their state.

### `PUT /api/v1/me/votes/{proposition_id}`

Authentication:

- Required.

Purpose:

- Creates or updates the current user’s preference for a proposition.
- Optionally stores the user’s importance weight for that proposition.

Path parameters:

| Parameter | Type | Meaning |
| --- | --- | --- |
| `proposition_id` | integer | Câmara proposition ID, not internal DB ID. |

Request body:

```json
{
  "value": "FOR",
  "weight": 2.0
}
```

Request fields:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `value` | `FOR` or `AGAINST` | yes | User’s binary preference. |
| `weight` | `0.5`, `1.0`, or `2.0` | no | User’s issue importance. |

Weight behavior:

- New vote with omitted weight defaults to `1.0`.
- Existing vote with omitted weight preserves the existing weight.
- Existing vote with supplied weight updates the weight.
- Re-voting an inactive opinion reactivates the same stored row.

Response:

```json
{
  "proposition": {
    "id": 100,
    "type_acronym": "PL",
    "type_code": 139,
    "number": 10,
    "year": 2019,
    "ementa": "Official Câmara ementa",
    "chamber_url": "https://www.camara.leg.br/...",
    "last_vote_at": "2019-02-01T12:00:00Z",
    "interaction_count": 3
  },
  "value": "FOR",
  "weight": 2.0,
  "updated_at": "2026-04-25T12:00:00Z"
}
```

Status codes:

- `200`: vote created or updated.
- `400`: proposition exists but has no nominal voting sessions.
- `401`: missing or invalid bearer token.
- `404`: proposition not found.
- `422`: invalid body, invalid vote value, or unsupported weight.

Decision:

- The endpoint validates that the proposition has nominal voting sessions because similarity depends on recorded legislative votes.
- User votes are upserts because the platform stores only the latest preference.
- `interaction_count` tracks active opinions only.
- `interaction_count` increments when a vote becomes active and decrements when a vote is soft-deleted.

### `DELETE /api/v1/me/votes/{proposition_id}`

Authentication:

- Required.

Purpose:

- Soft-deletes the current user’s vote for a proposition by marking the stored row inactive.

Behavior:

- The row is never physically deleted.
- If the proposition exists but the user has no active vote, the operation is a no-op success.
- Inactive votes are excluded from `current_user_vote`, `/api/v1/me/votes`, analytics, and similarity.

Status codes:

- `204`: vote deactivated or already absent.
- `401`: missing or invalid bearer token.
- `404`: proposition not found.

### `GET /api/v1/me/votes`

Authentication:

- Required.

Purpose:

- Lists the current user’s active proposition preferences.

Query parameters:

| Parameter | Type | Default | Validation | Meaning |
| --- | --- | --- | --- | --- |
| `page` | integer | `1` | `>= 1` | Page number. |
| `size` | integer | `20` | `1..100` | Page size. |

Response item shape:

```json
{
  "proposition": {
    "id": 100,
    "type_acronym": "PL",
    "type_code": 139,
    "number": 10,
    "year": 2019,
    "ementa": "Official Câmara ementa",
    "chamber_url": "https://www.camara.leg.br/...",
    "last_vote_at": "2019-02-01T12:00:00Z",
    "interaction_count": 3
  },
  "value": "FOR",
  "weight": 2.0,
  "updated_at": "2026-04-25T12:00:00Z"
}
```

Sort behavior:

- `updated_at desc`, then `id desc`.

Status codes:

- `200`: returns a page.
- `401`: missing or invalid bearer token.
- `422`: invalid query parameters.

Decision:

- This endpoint lets clients reconstruct the user’s current preference state without recalculating similarity.

### `GET /api/v1/me/similarity`

Authentication:

- Required.

Purpose:

- Computes personalized weighted similarity between the current user and legislators.

Query parameters:

| Parameter | Type | Default | Validation | Meaning |
| --- | --- | --- | --- | --- |
| `nationwide` | boolean | `false` | FastAPI boolean parsing | If false, compare only legislators with current UF. If true, compare all legislators. |
| `page` | integer | `1` | `>= 1` | Page number. |
| `size` | integer | `50` | `1..100` | Page size. |

State behavior:

- If `nationwide=false`, user `uf` must be set.
- If `nationwide=true`, user `uf` is not required for filtering.

Response item shape:

```json
{
  "legislator": {
    "id": 1,
    "name": "Deputada A",
    "party": "AAA",
    "uf": "SP",
    "legislature_id": 56,
    "photo_url": "https://..."
  },
  "raw_score": 0.75,
  "smoothed_score": 0.57,
  "overlap_count": 2,
  "effective_sample_size": 2.5,
  "wilson_lower": 0.28,
  "confidence": "LOW",
  "scope": "STATE",
  "weighting_mode": "THEME"
}
```

Response fields:

| Field | Meaning |
| --- | --- |
| `raw_score` | Weighted observed similarity before Bayesian smoothing. |
| `smoothed_score` | Ranking score after Bayesian smoothing. |
| `overlap_count` | Number of propositions used for this legislator. |
| `effective_sample_size` | Sum of user weights used for smoothing and Wilson confidence. |
| `wilson_lower` | Wilson lower confidence bound metadata. |
| `confidence` | `LOW`, `MEDIUM`, or `HIGH`. |
| `scope` | `STATE` or `NATIONWIDE`. |
| `weighting_mode` | Currently always `THEME`. |

Status codes:

- `200`: returns a page, including empty pages when user has no votes.
- `400`: state-scoped matching requested but user UF is not set.
- `401`: missing or invalid bearer token.
- `422`: invalid query parameters.

Internal behavior:

1. Load current user votes.
2. If user has no votes, return an empty page.
3. Query legislators, votes, and voting sessions for propositions voted on by the user.
4. Apply UF filter unless `nationwide=true`.
5. Compute session-level accordance.
6. Average sessions into proposition-level accordance.
7. Resolve effective weights from proposition themes and user theme weights.
8. Compute raw score, Bayesian smoothed score, Wilson lower bound, and confidence.
9. Sort and paginate results.

Decision:

- Legislators with no comparable proposition overlap are excluded.
- Existing materialized `AUSENCIA` records are used directly.
- Missing vote rows from incomplete data are not silently converted into absence during query time.

### `GET /api/v1/themes`

Authentication:

- Public.

Purpose:

- Lists active curated themes that can be assigned to propositions and weighted by users.

Status codes:

- `200`: returns active themes ordered by name.

Decision:

- Themes are descriptive metadata and must not be treated as editorial judgment.

### `GET /api/v1/themes/{theme_slug}`

Authentication:

- Public.

Purpose:

- Returns one theme by slug.

Status codes:

- `200`: theme found.
- `404`: theme not found.

### `GET /api/v1/me/theme-weights`

Authentication:

- Required.

Purpose:

- Lists theme weights explicitly configured by the current user.

Decision:

- Missing theme weights are not stored; the similarity engine defaults them to `1.0`.

### `PUT /api/v1/me/theme-weights/{theme_slug}`

Authentication:

- Required.

Request body:

```json
{
  "weight": 2.0
}
```

Validation:

- `weight` must be `0.5`, `1.0`, or `2.0`.

Status codes:

- `200`: theme weight created or updated.
- `401`: missing or invalid bearer token.
- `404`: theme not found or inactive.
- `422`: unsupported weight.

### `GET /api/v1/legislators/me`

Authentication:

- Required official mock bearer: `Authorization: Bearer official:<camara_id>`.

Purpose:

- Returns the verified legislator profile for the mock official subject and auto-creates an approved claim in development mode.

Status codes:

- `200`: claim/profile available.
- `401`: missing or invalid official bearer token.
- `404`: legislator not found.
- `501`: mock auth disabled and no official provider configured.

### `PUT /api/v1/legislators/me/votes/{voting_session_id}/justification`

Authentication:

- Required official mock bearer.

Purpose:

- Creates or updates a sourced justification for the verified legislator's own vote in one voting session.

Request body:

```json
{
  "source_url": "https://example.com/source",
  "text": "Official explanation"
}
```

Validation:

- `source_url` must be a public HTTP/HTTPS URL.
- `text` is required and limited to `2000` characters.

Status codes:

- `200`: justification created or updated.
- `401`: missing or invalid official bearer token.
- `404`: vote not found for the verified legislator.
- `422`: invalid body.

Decision:

- Justifications are legislator-provided content, not platform commentary.
- A legislator can justify only their own recorded vote.

### `DELETE /api/v1/legislators/me/votes/{voting_session_id}/justification`

Authentication:

- Required official mock bearer.

Purpose:

- Deletes the verified legislator's sourced justification for one voting session.

Status codes:

- `204`: justification deleted.
- `401`: missing or invalid official bearer token.
- `404`: justification not found.

### `GET /api/v1/analytics/propositions/{proposition_id}/uf`

Authentication:

- Public.

Purpose:

- Returns anonymized aggregate user preferences for one proposition by UF.

Privacy behavior:

- Only UF groups with at least `30` users are returned.
- Groups below the threshold are omitted.
- User identifiers are never returned.

Response item shape:

```json
{
  "uf": "SP",
  "total_users": 30,
  "for_count": 20,
  "against_count": 10,
  "for_percentage": 0.6666666667,
  "against_percentage": 0.3333333333,
  "minimum_group_size": 30
}
```

Status codes:

- `200`: returns zero or more UF aggregates.
- `404`: proposition not found.

Decision:

- Analytics expose proposition preference aggregates only.
- They do not rank deputies or expose user-level political behavior.

## Error And Validation Philosophy

General rules:

- Invalid input should fail with `422` when schema validation catches it.
- Missing resources should fail with `404`.
- Auth problems should fail with `401`.
- Valid requests with no matching results should return `200` and an empty page.

Decision:

- Empty result pages are not errors.
- The API avoids hidden inference where it could compromise auditability.

## Security Notes

Implemented:

- Parameterized ORM queries through SQLAlchemy.
- Environment-based configuration.
- Minimal user personal data storage.
- Public read endpoints and authenticated write/personalized endpoints.
- CORS origin configuration.
- Anonymous public analytics protected by `k >= 30`.
- Source URL requirement for legislator-provided justifications.

Not implemented:

- Production OAuth verification.
- Production official legislator authentication.
- Rate limiting.
- Token expiration enforcement.
- CSRF protection.
- Production-grade audit logging.

Decision:

- Current authentication is explicitly development-only.
- Future OAuth work should replace token validation without changing the user/vote/similarity domain behavior.

## Local Development

Setup:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
docker compose up -d postgres
alembic upgrade head
uvicorn astraea.main:app --reload
```

Run ETL sample:

```bash
astraea-etl --start-date 2019-01-01 --end-date 2019-12-31 --max-propositions 10
```

Run the Dockerized development API:

```bash
docker compose up --build api postgres
```

Load real Câmara data into the local database with bounded recent-first ETL runs:

```bash
docker compose exec api astraea-etl --start-date 2025-01-01 --end-date 2025-12-31 --max-propositions 600
docker compose exec api astraea-etl --start-date 2024-01-01 --end-date 2024-12-31 --max-propositions 600
```

These runs use official Câmara data only. The ETL processes each year in descending proposition ID
order so smaller development runs prioritize recent propositions that are more likely to have useful
nominal voting history.

Run lint:

```bash
.venv/bin/ruff check .
```

Run tests:

```bash
.venv/bin/pytest -q
```

Known local environment caveat:

- In this Codex sandbox, `aiosqlite` tests time out inside the sandbox.
- The same pytest command passes when run outside the sandbox.

## Test Coverage

Current tests cover:

| File | Coverage |
| --- | --- |
| `tests/test_api.py` | Public endpoints and public response behavior. |
| `tests/test_me_api.py` | Authenticated profile, user votes, weighted similarity, state/nationwide behavior. |
| `tests/test_phase_4_6.py` | Themes, theme weights, verified legislator justifications, and k-anonymous analytics. |
| `tests/test_similarity.py` | Accordance, Bayesian smoothing, Wilson confidence, weighted sample size, scale invariance. |
| `tests/test_etl.py` | ETL idempotency, participation rate, absence materialization. |
| `tests/test_camara_client.py` | Câmara pagination via `links` and `dados`. |
| `tests/test_normalizers.py` | Vote value normalization, dates, legislature inference. |
| `tests/test_migrations.py` | Alembic upgrade to head. |

Decision:

- Tests use SQLite for speed and portability.
- The migration test guards against schema drift between ORM models and Alembic migrations.

## Important Product Boundaries

Never implement these without an explicit product decision:

- Editorial text about whether legislation is good or bad.
- AI summaries or interpretation of propositions.
- `Jabuti` detection.
- Community comments.
- Unsourced legislator justifications.
- Global ranking of legislators by aggregate user votes.
- Treating absence and abstention as the same state.
- Storing user email, name, photo, or Google profile metadata by default.
- Pulling legislative data from unofficial third-party scrapers.

## Future Work

Likely next backend work:

- Replace mock bearer auth with Google OAuth token validation.
- Replace mock official legislator auth with a real official verification provider.
- Add production rate limiting.
- Add observability around ETL runs and API errors.
- Add more explicit API examples to OpenAPI metadata.
- Add endpoint-level integration tests against PostgreSQL if needed.
- Add background scheduling for ETL.
- Add global mean recalculation once real user interaction data exists.
- Add category-level analytics after theme coverage is reliable.
