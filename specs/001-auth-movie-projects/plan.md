# Implementation Plan: Authentication and Private Movie Projects

**Branch**: `main` (actual Git checkout; Spec Kit feature identifier: `001-auth-movie-projects`)
**Date**: 2026-09-08 | **Spec**: [spec.md](spec.md)

**Input**: `specs/001-auth-movie-projects/spec.md`

## Summary

Build email/password, Google, and GitHub sign-in plus private movie project creation. Users supply
title, description, duration, language, video type, and one reference image. Backend-generated
UUIDs name project folders in the `.env` configured GCS bucket. Only confirmed image uploads produce
completed drafts. Creation does not start agents, screenplay approval, or video generation.

NextAuth 4.24.15 runs in the existing Next.js App Router. Its encrypted JWT cookie carries an opaque
backend session privately; FastAPI validates revocation and ownership on every operation. PostgreSQL
is the single identity/project authority. A same-origin BFF keeps backend tokens and cloud access
out of browser code. A database-backed creation state machine and conditional GCS writes make
retries deterministic. See [research.md](research.md) for decisions, sources, and alternatives.

## Technical Context

**Language/Version**: Python >=3.11; TypeScript 5; existing Next.js 16.3.4/React 19.2.8; Node 22 LTS
as implementation/test baseline. Preserve existing Yarn 1.22.22 and uv workflows.

**Primary Dependencies**: NextAuth 4.24.15; React Hook Form, Zod, TanStack Query, Material UI;
FastAPI, Pydantic 2, SQLAlchemy, Psycopg 3, HTTPX, google-cloud-storage, Pillow,
argon2-cffi, cryptography, pydantic-settings, python-multipart. Use Asyncer when mixing blocking
adapters with async execution. Lock compatible patch versions during implementation.

**Storage**: local PostgreSQL 17+; private pre-existing GCS bucket configured as `GCS_BUCKET_NAME` in root
`.env`. UUIDv4 prefix `<project-id>/`; original reference at `reference.<decoded-extension>`.
Account/project metadata never lives only in Next.js memory.

**Testing**: pytest + HTTPX + PostgreSQL integration fixtures; fake cloud/mail adapters for routine
checks; Vitest/React Testing Library for form/query behavior; Playwright for full browser flows;
Ruff, ty, TypeScript, ESLint, Next build. Live OAuth/GCS/mail acceptance separate from fakes.

**Target Platform**: Long-running Linux Node and Python services, private FastAPI network, TLS at
public ingress. Development on macOS. No Edge auth/upload runtime or serverless body-limit premise.

**Project Type**: Existing Python library/CLI plus Next.js web app and new FastAPI service.

**Performance Goals**: Spec SC-001–010; 50 concurrent users, p95 two seconds to show project list
following accepted sign-in and saved workspace following confirmed upload; 20 MiB maximum image,
40,000,000 pixels, 512 MiB isolated-validator memory, and a 10-second validation deadline.
Poll cleanup every five minutes with five-minute reclaimable cleanup leases; recover crashes before
and after deletion through generation-specific idempotent delete and fenced terminal commits.
Remove abandoned unattached objects within 24h and alert on failure. Implement /v1/me in Foundation
before NextAuth callbacks; revocation uses service authentication without an active-session prerequisite.

**Constraints**: No automatic identity linking; seven-day absolute sessions; required email
verification; password recovery revokes all sessions. No secrets in public session responses.
Require one valid uploaded reference before draft completion. Preserve exact video settings and
original image bytes. No project title-based paths or client-selected bucket. No live media generation.

**Scale/Scope**: Personal single-owner projects; five account flows, project list/create/detail,
private previews, mail/cleanup worker. Pagination bounds and upload concurrency protect resources.
No teams, billing, project editing/deletion, reference replacement, or legacy media import.

## Constitution Check

Pre-research gate: PASS. Feature matches the constitution; no incompatible requirement needs an
exception. Post-design gate: PASS at design level; implementation compliance remains to be tested.

| Principle/gate | Design evidence |
|---|---|
| I. User-controlled intent | Explicit video fields retained; no generation or implicit approval |
| II. Reference continuity | Original validated bytes preserved and linked to project |
| III. Agent contracts | New interfaces do not fork or modify existing production logic |
| IV. Reliable production | Upload stages/failures observable; no false completion; bounded retries |
| V. Evidence-based validation | Fixtures, DB tests, browser tests, and separate live checks |
| VI. Inward dependencies | Domain/application independent; persistence/cloud/auth adapters outside |
| VII. Frontend ownership | Form hooks/Zod, query hooks/services, PascalCase components, MUI |
| VIII. FastAPI boundary | Annotated dependencies, public schemas, thin routers; blocking adapters offloaded |
| IX. Async persistence | Native async SQLAlchemy sessions/transactions; recreated schema from metadata |
| Existing interfaces | CLI/ADK entry points retained and smoke-tested; no media migration |
| Governance | No template/constitution/source edits in planning; tasks remain next phase |

Infrastructure classes implement ports for repositories, password hashing, token generation, mail,
clock, and object storage. FastAPI dependencies construct/use cases via bootstrap. No SQLAlchemy,
FastAPI, GCS SDK, NextAuth, or ADK imports inside backend domain/application modules. SQLAlchemy table
models are not public Pydantic response contracts. Next.js auth remains an outer identity adapter.

## Project Structure

### Documentation (this feature)

```text
specs/001-auth-movie-projects/
  spec.md
  plan.md
  research.md
  data-model.md
  contracts/http.md
  contracts/ui.md
  quickstart.md
  checklists/requirements.md
  tasks.md                         # Next phase; not created by this plan
```

### Source Code (repository root)

Target paths below are not yet scaffolded by this planning command.

```text
src/omni_filmmaker/
  domain/{accounts,projects}/
  application/{use_cases,ports,dto}/
  infrastructure/
    persistence/{models,repositories}/
    artifacts/gcs.py
    identity/{passwords,tokens}.py
    mail/{smtp,outbox}.py
  api/{routers,schemas}/
  api/dependencies.py
  api/exception_handlers.py
  bootstrap.py
  main.py
  workers/{maintenance,image_validation}.py
  cli.py                           # Existing supported entry point
  agents/                          # Existing code retained
src/omni_filmmaker/infrastructure/persistence/database.py  # Model-based schema creation
ui/
  app/(auth)/{login,register,verify-email,forgot-password,reset-password}/page.tsx
  app/(workspace)/projects/{page.tsx,new/page.tsx,[id]/page.tsx}
  app/api/auth/[...nextauth]/route.ts
  app/api/{account,session,me,project-attempts,projects}/
  features/auth/{components,forms,queries,services,models}/
  features/projects/{components,forms,queries,services,models}/
  components/AppProviders/index.tsx
  lib/{auth,http,query}/
  theme/
  tests/{unit,integration,e2e}/
tests/{unit,integration,contract,fixtures}/
.env.example                       # Future safe template, root backend config
ui/.env.example                    # Future safe template, NextAuth/BFF config
```

**Structure Decision**: Keep both existing roots; organize concrete feature components into folders
such as `ProjectCreateForm/index.tsx`, `ProjectCreatePage/index.tsx`, and `LoginForm/index.tsx`.
No organizational-only layers or blanket agent refactor. Shared HTTP and server-only auth services
are not imported into client modules. Route files compose or delegate only.

## Phase 0: Research Result

Completed [research.md](research.md). Stable NextAuth v4 supports the existing peers; custom backend
sessions solve revocation without a competing database adapter. Image ingestion is proxied and
validated before GCS; owner-bound idempotency records reconcile partial failures. No unresolved
product clarification remains. Implementation begins with dependency compatibility and session
integration tests, rather than assuming documented peer ranges prove runtime behavior.

## Phase 1: Design Result

Completed [data-model.md](data-model.md), [HTTP contracts](contracts/http.md),
[UI contracts](contracts/ui.md), and [quickstart.md](quickstart.md). Auth, project, reference upload,
mail, and cleanup boundaries are explicit. Database transactions settle identity uniqueness and
final attachment; GCS generation preconditions settle object writes/deletes. No distributed
transaction is assumed. Constitution gates rechecked with no exceptions.

## Implementation Sequence for Task Generation

1. Add compatible dependencies, settings, schema initialization, import boundaries, and test fixtures.
2. Implement account registration/verification/recovery, outbox/throttles, and backend sessions.
3. Integrate NextAuth credentials/providers, server-only BFF, CSRF, logout, and privacy tests.
4. Implement project reservation, validated upload, finalization, reconciliation, private preview.
5. Build feature form/query/service modules and accessible account/project screens.
6. Add maintenance worker, fault/concurrency coverage, browser and live acceptance guide checks.

Traceability: FR-001–009 -> account/session contracts; FR-010–018 -> project/ownership contracts;
FR-019–022 -> project validation/model/UI; FR-023–026 -> upload, original image, preview, cleanup.
SC-001–010 -> quickstart acceptance matrix. Live external checks require configured accounts and
bucket; missing credentials do not permit claims of successful live verification.

## Complexity Tracking

No constitution violations. Deliberate complexity is limited to a revocable backend session record
(required for logout/reset), BFF (private cookie/backend boundary), and creation/outbox state
machines (required cross-service failure handling). No separate message broker or NextAuth ORM.

## Async persistence and class-based router amendment (2026-09-09)

Constitution 2.0.0 requires SQLAlchemy declarative mappings and native asyncio database I/O.
Use Psycopg 3's async dialect with `create_async_engine`, `AsyncSession`, and
`async_sessionmaker`. API, application persistence ports, repositories, maintenance workers, and
schema initialization await database operations. Each operation owns a session and transaction;
blocking storage, password hashing, and image validation run separately from database execution.
The database remains disposable: recreate it after model changes and initialize from ORM metadata.
No schema migrations or compatibility repair logic are maintained.

All API path operations use `async def` in `fastapi-utils` `@cbv(router)` classes. Shared dependencies
are typed class attributes with `Depends`; endpoint-specific dependencies retain annotated aliases.
Preserve existing routes, authorization, request/response schemas, and operation IDs. Session
revocation must remain valid for expired or unknown tokens, so verified-user dependencies stay
specific to endpoints that require them.

Verify async transactions and cancellation cleanup against disposable PostgreSQL, concurrent
account/project operations, worker recovery, CBV dependency injection, and OpenAPI compatibility.

Application use cases use standard-library `asyncio.to_thread` only for blocking password,
image-validation, and storage ports, keeping those inner modules free of framework dependencies.
Database operations always use native async SQLAlchemy rather than thread offloading.
