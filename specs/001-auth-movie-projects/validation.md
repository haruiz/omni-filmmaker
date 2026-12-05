# Implementation validation — 2026-09-09

## Result and remaining gates

63 of 66 tasks are checked complete. T062 remains open for ten-person human usability evidence;
T064 remains open for 15 existing Ruff findings in unrelated agent code; T065 remains open for
live Google/GitHub consent, SMTP receipt and private GCS acceptance. No deployment or video
generation occurred. Existing agent/CLI edits and media files were preserved.

## Implemented scope

NextAuth.js **4.24.15** provides credentials, Google and GitHub sign-in on Next **16.3.4** / React
**19.2.8**. JWT cookies retain only a private backend session token; the public session projection
contains user identity and expiry. PostgreSQL 17+ is authoritative for Argon2id credentials,
verification/reset proofs, throttles, revocation, project ownership and upload state. FastAPI owns
schema initialization and business use cases; Next.js BFF routes authenticate and enforce CSRF.

The private workspace creates and reopens movie drafts with exact decimal duration, language,
three explicit video types, title, description and one original JPEG/PNG/static WebP. Configuration
supplies the bucket; the server reserves an immutable UUID prefix. Generation is not exposed by
this feature. Domain/application ports are independent of FastAPI, SQLAlchemy, GCS and presentation.

## Local PostgreSQL setup — verified 2026-09-09

The app now uses the existing Postgres.app PostgreSQL 17.10 server at `127.0.0.1:5432`.
Created a dedicated non-superuser `omni` login, `omni_auth` app database, and separate
`omni_auth_test` database. Local credentials are stored only in the ignored root `.env`.
Initialized all nine application tables through the async SQLAlchemy metadata initializer.
The PostgreSQL version check now accepts 17+, and startup instructions use local PostgreSQL.

Backend verification on the local test database: **34 passed, 2 live tests skipped**, 9.26 seconds.
Focused lint, type checks, and whitespace checks passed. The local server remains running;
no existing databases were dropped or reset. Earlier Docker-based results below are historical.

## Async SQLAlchemy and class-based routers — verified 2026-09-09

Replaced SQLModel with typed SQLAlchemy declarative mappings and native async Psycopg 3
persistence. Application ports/use cases, repositories, API dependencies, upload authorization,
maintenance/outbox processing, test fixtures, and schema initialization now await database I/O.
Every API endpoint is async and belongs to a `fastapi-utils` `@cbv(router)` class. Shared class
fields use `Depends`; endpoint-specific authorization remains separate, including revocation.

Current verification:

- PostgreSQL 18 backend suite: **34 passed, 2 external-service tests skipped**, 8.26 seconds.
- Browser suite against the existing production UI build: **7 passed**, 4.3 seconds.
- Ruff and ty passed for changed backend packages and all tests; diff whitespace check passed.
- OpenAPI comparison preserved all 15 paths, HTTP methods, operation IDs, parameters, request
  bodies, and response contracts across the CBV conversion.
- New coverage verifies cancellation rolls back flushed writes, connections return to the pool,
  successful writes commit, and repeated schema initialization preserves existing data.
- The 50-concurrent-owner workload had zero failures and 0.8665-second p95 visibility latency.

Tests used a disposable `omni-async-sqlalchemy-test` container on localhost:55439 with isolated
schemas. Browser tests used Node 24.4.0, real local NextAuth/API/database flows, captured outbox
links, and fake object storage. No new frontend build or real OAuth, SMTP, or GCS validation is
claimed for this refactor. The temporary test database was stopped after verification.

Schema changes still require database recreation. The initializer creates missing tables from
metadata via an async connection and does not upgrade or delete existing tables. No migrations
were introduced.

References: [SQLAlchemy asyncio](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
and [Psycopg dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg).

## Earlier implementation evidence (before async refactor)

| Check | Result |
|---|---|
| PostgreSQL-backed contract/integration/unit suite | **32 passed, 2 live tests skipped**, 8.01 s |
| Frontend Vitest | **13 passed** across 6 files |
| Chromium production-build scenarios | **7 passed**, 3.9 s |
| TypeScript, ESLint | Passed |
| `ty check src` | Passed |
| Ruff on new API/application/domain/infrastructure/workers/bootstrap/main and tests | Passed |
| `yarn build --webpack` | Passed |
| CLI `--help` and five existing agent-module imports | Passed; no generation invoked |
| `git diff --check` | Passed |
| Visual inspection | Project detail screenshot inspected; title/settings/output path and original preview render correctly |

Node **22.22.2** and Yarn **1.22.22** were used. Node 24.4 was incompatible with the installed
jsdom runtime. Default Turbopack hit an internal CSS-worker port-binding restriction in this
execution environment; only the supported Webpack build is recorded as passing. Test warnings
include Starlette's httpx deprecation and an upstream OpenTelemetry metadata deprecation.

Full `ruff check src tests` reports **15 findings** only in existing agent files: import ordering,
unused imports, three broad exception handlers and one exception-type recommendation. The feature
checks pass; these concurrent/unrelated files were not rewritten to make a repository-wide claim.

## What the tests exercise

- Registration concurrency, verification gating/expiry/single consumption, durable login and
  shared mail throttles, encrypted outbox delivery capture and payload erasure.
- Stable provider subject lookup, verified-email requirements, concurrent callbacks, cross-provider
  email collisions, library provider advertisement and forged OAuth-state rejection.
- Reset TTL of 30 minutes, concurrent proof consumption, weak-password rejection, old-password
  denial, generic unknown/provider-only responses, shared budget and revocation of prior sessions.
  Browser tests verify GET nonconsumption and preservation of an existing project after reset.
- Owner-only lists/details/attempts/previews; missing and nonowned 404 equivalence; expired/revoked
  bearer denial; service-token validation; backend outage returns 503 instead of logout success.
- Two-account browser isolation, other-tab/history concealment, query clearing, cookie replay
  rejection, client session-update forgery rejection, and visible retryable logout failure.
- NextAuth v4 catches sign-out event exceptions and normally clears cookies anyway. A request-local
  response guard now retains the cookie on failed authoritative revocation, including direct
  NextAuth calls; regression tests cover both failure and successful cookie clearing.
- All three movie types, exact decimal persistence, same-title distinct IDs, interrupted upload
  retry, static JPEG/PNG/WebP original preservation, exact 20 MiB and 40M-pixel acceptance, excessive
  dimensions/bytes/animation/corruption rejection, injected 10-second/512 MiB supervisor failures.
- Concurrent reservation/upload, lost cloud-write acknowledgment reconciliation, revocation after
  cloud write, failed final DB attachment, lease-based retry with one object, recreated application
  reads, cleanup delete-before-commit recovery and generation-safe storage fakes.
- Actual maintenance `--once` entrypoint, consumed-mail erasure and numeric maintenance metrics.

## Load evidence

Latest repeatable local result: **50 owners concurrently**, **0 failures**,
p95 list-plus-detail visibility **0.9252 seconds**, maximum **1.0536 seconds**
after upload confirmation. The workload uses real PostgreSQL and in-memory generation-aware storage;
it is not cloud latency evidence. Maximum-size image checks run separately, not as a 50-user cloud
transfer benchmark. Human usability, cloud transfer rate and deployment resource/queue measurements
remain outstanding under T062.

The first concurrent run exposed nested pool acquisition while the request still held its identity
read transaction. The current-user dependency now closes that short transaction before project
operations acquire a connection. The repeated 50-user test passes without increasing pool size.

## Reproduction and isolation

Use the [quickstart](quickstart.md). Backend tests require explicit TEST_DATABASE_URL and create/drop
a unique PostgreSQL schema for every test. Browser runner `tests/run_e2e.py` creates a unique schema,
starts FastAPI at 8107 and the built Next.js app at 3107, uses random test secrets, then closes both
processes and drops the schema. It uses real NextAuth credentials and a separate fake-storage
composition root. Test mail links are decrypted from the test outbox, never sent externally.

The temporary implementation database used container `omni-auth-implementation-tests`, localhost
55439, database/user `omni_test`, and local-only password `local-test-only`. This is disposable test
infrastructure, not application configuration. The container was stopped after verification.
No secret contents were included in logs or reports.

## Live boundary and operations

Root `.env` exists but contains none of this feature's checked database/bucket/provider/SMTP keys;
`ui/.env.local` is absent. Only key presence was inspected. No real provider consent or cloud/mail
operations were attempted. Two live tests are deliberately skipped without explicit opt-in plus
an isolated GCS bucket or approved SMTP test recipient. SMTP receipt and real Google/GitHub
first/repeat sign-in remain manual acceptance steps. T065 is not complete.

Configure HTTPS/private API exposure, ingress limits, ADC, provider callbacks and a supervised
maintenance worker as documented. Structured request logs omit input/query/header values. Maintenance
emits numeric orphan/outbox age metrics and a cleanup warning at 23 hours; alert delivery must be
connected by the deployment operator. Missing credentials, failed storage or worker outage cannot
be interpreted as successful cleanup.

## Earlier dependency evidence (before async refactor)

- `uv.lock` SHA-256: `baffbcc5ccf2256377e5121b6726311414d143d3008c04567b45ca9e56865f0f`.
- `ui/yarn.lock` SHA-256: `2d12d3984de5c3a5da68b936b9f723c068a04d39f3d7aaa590a8ead8df1f1ecc`.

Official NextAuth v4 references used: [Credentials](https://next-auth.js.org/providers/credentials),
[callbacks](https://next-auth.js.org/configuration/callbacks), and the installed v4 route/event
implementation. No `.specify/extensions.yml` exists, so post-implementation hooks were skipped.
