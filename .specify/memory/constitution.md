<!--
Sync Impact Report
Version change: 2.0.0 → 2.1.0 (expanded FastAPI routing and verification obligations)
Modified principles:
- VIII. Typed FastAPI Boundaries and Nonblocking Execution →
  VIII. Async Class-Based FastAPI Boundaries
Preserved principle: IX. Async SQLAlchemy Persistence and Disposable Schema.
Expanded sections: Technical and Operational Constraints (CBV dependencies);
  Development Workflow and Quality Gates (router contracts and cancellation cleanup).
Added sections: none.
Removed sections: none.
Deferred TODO placeholders: none.
Deferred non-governance intents: none.
Template synchronization: dependent templates and commands consume this constitution at runtime;
  no template or command changes made.
-->
# Omni Filmmaker Constitution

## Core Principles

### I. User-Controlled Creative Intent

The production workflow MUST establish the reference image, story concept, target duration,
language, and story delivery mode before producing a final screenplay. Missing or conflicting
required inputs MUST be resolved with the user; duration MUST NOT silently default. Language MAY
follow the concept prompt when unspecified. Delivery mode MUST be `narrative`, `dialogue`, or
`mixed` and MUST remain consistent across screenplay, storyboard, and generated audio.

The screenplay MUST receive explicit user approval before downstream production. Revision requests
MUST preserve previously established creative constraints unless the user changes them. Automated
quality scores MUST NOT substitute for user approval. This keeps costly generation tied to the
user's accepted story.

### II. Reference-Grounded Visual and Narrative Continuity

The supplied reference image MUST remain the authoritative source for fictional character identity,
environment, palette, materials, lighting, and visual style unless the user requests a change.
Every generation path, including extensions and fallbacks, MUST carry the original reference and
its relevant descriptions forward. A previous frame or video MUST supplement that reference.

Storyboards MUST represent a complete beginning, middle, and ending as ordered, non-overlapping
chunks. Chunk counts and durations MUST be calculated deterministically from the requested total
and the supported chunk limit. Each continuation MUST advance from the preceding final state;
cumulative provider outputs MUST contribute only their new segment to the final movie. These rules
prevent identity drift, repeated action, and duplicated footage.

### III. Explicit Agent Contracts and Deterministic Tools

Agent responsibilities MUST remain explicit: screenwriting establishes the approved story,
storyboarding creates the structured production plan, and cinematography generates and assembles
media. Workflow code MUST define execution order and approval transitions. Prompts MUST NOT be the
sole enforcement of numeric constraints, required media availability, or valid tool inputs.

Cross-agent state, structured outputs, and artifact names MUST have documented producers and
consumers. Tools MUST validate required inputs before making generation requests and return
identifiable success or failure results. Provider calls, file operations, duration calculations,
and media processing MUST live in callable tools rather than being duplicated across interfaces.
Contract changes MUST update all affected producers and consumers together.

### IV. Reliable and Inspectable Media Production

Production MUST expose progress and failure context for each chunk and stage, including provider
requests, media readiness, downloads, and assembly. Remote polling and retry behavior MUST have
explicit bounds. Fallbacks MUST preserve the approved creative constraints and disclose which path
was used; failures MUST NOT be reported as completed movies.

Successful outputs MUST identify generated chunks and the final movie by usable artifact references
or paths. Assembly MUST preserve chunk order and exclude duplicated extension footage. A final
movie MUST be checked for readability, expected streams, and duration consistent with the approved
plan; any discrepancy MUST be surfaced. Credentials MUST NOT appear in progress logs or outputs.

### V. Evidence-Based Validation

Changes to approval transitions, duration planning, structured contracts, reference propagation,
extension handling, or assembly MUST include focused regression checks for affected behavior and
meaningful failure cases. Provider response handling MUST be testable with controlled fixtures or
fakes so routine checks do not require paid generation.

Validation reports MUST distinguish static checks, local behavioral tests, media inspection, and
live provider runs. A compile check or mocked response MUST NOT be presented as proof of successful
live generation. Provider compatibility claims MUST cite the tested configuration and observed
result, or explicitly state that live behavior remains unverified. This makes completion claims
reviewable without concealing external-service uncertainty.

### VI. Clean Architecture and Inward Dependencies

Business rules MUST remain independent of HTTP, React, Google ADK, provider SDKs, databases, and
filesystem implementations. Backend domain modules MUST contain entities, value objects, and
invariants; application modules MUST contain use cases and the ports they require. Application
code MAY import domain code; domain code MUST NOT import application or outer layers.

Infrastructure MUST implement application ports for providers, persistence, artifacts, and media
processing. API routes, CLI commands, and ADK agents MUST act as adapters that invoke shared use
cases rather than duplicate production logic. Composition roots MAY import all layers to construct
and inject concrete dependencies. Inner layers MUST NOT import those roots or concrete adapters.
Existing callable tools MAY remain public wrappers while their operations move behind use cases.
This preserves supported entry points while making production behavior testable without providers.

### VII. Feature-Based Frontend and Explicit State Ownership

The frontend MUST retain the existing Next.js App Router under `ui/app/`. Route files MUST compose
feature components and layouts. Reusable components MUST live in PascalCase folders matching their
exported names, with an `index.tsx` entry point; Next.js special route filenames are exempt.
Component-specific styles, tests, and helpers MUST remain with their component.

React Hook Form MUST own form state. Zod MUST own frontend validation and parsing, with form types
inferred from schemas. Form modules MUST separate hook setup and submission orchestration from
schemas, defaults, inferred types, and payload mappers. Presentation components MUST NOT call
`useForm()`, define validation, map payloads, or make HTTP calls. Dialogs and drawers MUST compose
separately named form components.

TanStack Query MUST own interactive server state, reusable query/mutation hooks, centralized query
keys, and mutation-driven cache updates or invalidation. Services MUST encapsulate API communication
through a shared HTTP client. Zustand MAY own global UI state only; it MUST NOT duplicate form
values, errors, API responses, or query loading state. Local UI state MAY use React state.
The submission flow MUST be component → form hook → mutation hook → service → HTTP client.

Server Components MUST handle server rendering and initial data composition through server-safe
services. Modules using hooks or browser-only APIs MUST declare `"use client";` and MUST NOT import
server-only code or credentials. Pure feature rules and mappers MUST remain independent of React,
Next.js, and HTTP clients. Material UI MUST be the default component library unless the user selects
another. UI work MUST provide keyboard operation, labeled controls, readable contrast, restrained
typography, and consistent spacing suitable for extended technical workflows.

### VIII. Async Class-Based FastAPI Boundaries

FastAPI endpoints MUST remain transport adapters: validate requests, resolve dependencies, invoke
application use cases, and map outcomes to documented HTTP responses. All router endpoints MUST
be `async def` methods grouped into cohesive classes decorated with `@cbv(router)` from
`fastapi_utils.cbv`. Each method MUST represent one HTTP operation. Each `APIRouter` MUST declare
its own prefix, tags, and shared dependencies.

Dependencies shared across class endpoints MUST be typed class attributes initialized with
`Depends`, such as `service: Service = Depends(get_service)`. Dependencies needed by only one
endpoint MUST remain on that method. Method parameters and endpoint-specific dependencies MUST
use `Annotated` declarations where metadata is required, with reusable dependency aliases.
Request bodies, path/query/header parameters, and response objects MUST remain explicit method
parameters rather than class state. Classes MUST NOT share mutable request state or sessions.

Moving dependencies onto a class MUST preserve authorization semantics. Active-user validation
MUST NOT become a class-wide requirement for an operation that permits expired or absent sessions,
such as idempotent revocation. Router-level authentication checks MUST remain in place. Refactors
MUST preserve paths, HTTP methods, status codes, request/response schemas, and operation IDs unless
an API contract change is explicitly specified. Class-based views centralize shared dependencies
while keeping each operation's contract and access rules explicit.

Public responses MUST use typed return schemas or an explicit `response_model` when internal and
public shapes differ. API schemas MUST be separate from persistence models and provider payloads;
internal fields and credentials MUST NOT leak into public responses. Required Pydantic fields MUST
omit ellipsis defaults. Collections MUST use ordinary annotated types rather than `RootModel`.
Serialization MUST use validated response contracts rather than ORJSONResponse or UJSONResponse.
The backend MUST validate requests independently of frontend validation.

Async endpoints and dependencies MUST NOT execute blocking I/O or CPU-heavy work on the event
loop. Database operations MUST use native async persistence as defined in Principle IX. Blocking
non-database work, including password hashing, storage SDK calls, and image validation, MUST use
an explicit offloading adapter. Dependencies that perform async I/O MUST be async; pure dependency
factories MAY remain synchronous. Expensive video generation and FFmpeg processing MUST run
outside the request lifecycle through a job execution
port. Job contracts MUST define identifiers, progress, terminal success/failure, and artifact
references. Streams MUST define typed events, disconnect cleanup, and bounded resource use.
Resource dependencies MUST release resources through managed lifecycles, including `yield` cleanup
where appropriate. Application failures MUST map to consistent public errors at the API boundary.

### IX. Async SQLAlchemy Persistence and Disposable Schema

Database persistence MUST use SQLAlchemy directly with typed declarative ORM mappings. SQLModel
MUST NOT be used. Pydantic API schemas MUST remain separate from ORM mappings, and domain and
application code MUST depend on persistence ports rather than SQLAlchemy classes.

Database I/O MUST use SQLAlchemy's asyncio API with an async-capable PostgreSQL driver:
`create_async_engine`, `AsyncEngine`, `async_sessionmaker`, and `AsyncSession`. Repository operations
and their callers MUST await database work throughout API, worker, and initialization paths.
Wrapping synchronous database I/O in Asyncer or a threadpool MUST NOT substitute for async
persistence. Synchronous CLI entry points MAY start an event loop at the process boundary.

Each request or worker operation MUST own its session and explicit transaction scope. Concurrent
tasks MUST NOT share an `AsyncSession`. Lifecycles MUST close sessions and dispose engines with
awaited cleanup; failures MUST roll back transactions. Queries MUST load required relationships
explicitly so serialization and attribute access do not trigger implicit database I/O.

For the current development phase, schema changes MUST assume that the database will be recreated.
Schema initialization MUST create tables from SQLAlchemy metadata through an async engine
connection using `run_sync` for metadata DDL. The project MUST NOT maintain Alembic revisions,
versioned database migrations, or compatibility schema-repair logic during this phase. Initializers
MUST NOT silently alter existing tables or drop existing data. Setup instructions MUST state that
model changes require database recreation before initialization. Retaining data across schema
changes requires an explicit revision of this policy.

These rules keep database operations nonblocking and make the ORM mappings the single schema
source while the database remains disposable.

## Technical and Operational Constraints

- The baseline is the Python package under `src/omni_filmmaker`, managed with `uv`, using Google
  ADK for agent workflows, Gemini for generation, and FFmpeg for media processing. Changes to these
  boundaries MUST document their rationale and migration impact in the implementation plan.
- The `omni-filmmaker` CLI MUST remain a supported entry point. Additional interfaces MUST reuse
  production logic and artifact contracts rather than creating divergent pipelines.
- Model identifiers and provider-specific limits MUST remain implementation configuration, with
  corresponding validation. Changing a model limit MUST update planning and generation together;
  transient model names and numeric limits are not constitutional constants.
- Reference media MUST resolve within the active session's artifact context. Missing media MUST
  produce an actionable error before generation rather than silently selecting unrelated files.
- Credentials MUST be supplied through environment or supported credential configuration and MUST
  NOT be committed. Generated media MUST be kept separate from source; intentionally published
  examples MUST be selected explicitly.
- The project's fictional-character safeguards MUST remain consistent through screenplay revisions,
  storyboards, and generation prompts. Provider refusals MUST surface as failures; fallback paths
  MUST NOT attempt to bypass them.

### Clean Architecture Folder Structure

The following is the required target layout for scaffolding and incremental migration. It preserves
`src/omni_filmmaker/`, `cli.py`, `agents/`, and `ui/app/`. Directories MUST be introduced with
concrete responsibilities; this constitution does not assert that the target is already built.
Feature names below are examples to instantiate when the corresponding feature is specified.

```text
.specify/memory/constitution.md
specs/                              # Feature specifications, plans, tasks, and decisions
src/omni_filmmaker/
  domain/
    entities/
    value_objects/
    exceptions.py
  application/
    use_cases/
    ports/                          # Repository, generation, artifact, media, and job contracts
    dto/
  infrastructure/
    providers/                      # Gemini and other external SDK adapters
    persistence/                    # Concrete repositories and database models
    artifacts/                      # File and artifact storage adapters
    media/                          # FFmpeg adapters
    jobs/                           # Job execution adapters
  api/
    routers/
    schemas/                        # Pydantic request, response, and event contracts
    dependencies.py
    exception_handlers.py
  bootstrap.py                      # Dependency composition shared by entry points
  main.py                           # FastAPI application factory/entry point
  cli.py                            # Existing CLI entry point retained
  agents/                           # Existing ADK entry points retained as adapters
ui/
  app/                              # Existing App Router pages and layouts
  features/
    production/
      components/
        ProductionCreateDialog/index.tsx
        ProductionCreateForm/index.tsx
      forms/
        create-production/
          index.ts                  # useProductionCreateForm hook
          schema.ts
          types.ts                  # Zod-inferred types only
          defaultValues.ts
          mappers.ts
      queries/                      # Reusable hooks and query keys
      services/                     # Typed API services
      models/                       # Feature contracts and pure models
      domain/                       # Pure feature rules when needed
      stores/                       # Optional feature-wide UI state
  components/                       # Shared PascalCase component folders
    AppProviders/index.tsx
  lib/
    http/                           # Shared client; explicit server/browser boundaries
    query/                          # Query client configuration
  theme/                            # Material UI theme and integration
  tests/                            # Cross-feature integration and end-to-end checks
  public/
tests/
  unit/                             # Domain and application tests with fake ports
  integration/                      # API, adapter, and job contract tests
  fixtures/                         # Controlled provider payloads and media fixtures
examples/
output_videos/                      # Generated artifacts, separate from application source
```

Feature services MUST NOT import UI components, form hooks, query hooks, or stores. Shared frontend
modules MUST NOT depend on feature internals. Features MUST expose deliberate public interfaces;
cross-feature imports MUST NOT bypass them. Backend API schemas and concrete database models MUST
NOT become dependencies of domain or application code.

Python dependencies MUST remain managed with `uv`; frontend dependencies MUST retain the existing
Yarn workflow unless a migration is specified. Backend tooling MUST use Ruff and ty when introduced.
Database adapters MUST use async SQLAlchemy as defined in Principle IX. Outbound HTTP and mixed
concurrency adapters MUST prefer HTTPX and Asyncer, respectively; alternatives require a documented
compatibility or functional reason. Asyncer MUST NOT replace native async database execution.
SQLAlchemy and its async-capable driver MUST be declared as direct dependencies, with async runtime
requirements included. A database MUST NOT be added solely to populate this layout. FastAPI and
`fastapi-utils`, including dependencies needed for its Pydantic-compatible CBV support, MUST be
declared directly when the API is implemented. The FastAPI entry point MUST be declared in
`pyproject.toml` with CLI-based development/production startup.

Framework integrations MUST be checked against the installed version and its official documentation
before implementation. Native FastAPI SSE and frontend-serving APIs described by the FastAPI skill
MUST be used when supported by the selected version and applicable to the deployment. Static asset
serving MUST NOT be treated as a Next.js server-rendering runtime. Any required compatibility
alternative MUST be documented in the feature plan.

## Development Workflow and Quality Gates

1. Feature specifications MUST describe user-visible behavior, creative constraints, acceptance
   criteria, and affected production stages before implementation planning.
2. Plans MUST include a constitution compliance check covering approval, continuity, contracts,
   failure handling, verification, layer dependencies, frontend state ownership, and API contracts. Any exception MUST identify the affected rule, rationale,
   scope, and removal or migration plan and receive maintainer approval before implementation.
3. Implementation MUST preserve unrelated working-tree changes and keep edits within the accepted
   task scope. Added complexity or dependencies MUST address a documented requirement.
4. Before completion, run the applicable focused checks and inspect the diff for accidental changes
   and whitespace errors. Media-processing changes MUST use representative local media fixtures;
   live generation checks MUST report their configuration and outcome when performed.
5. Reviews MUST verify constitutional compliance and align documentation with actual entry points,
   workflow transitions, and artifact behavior. Unverified runtime behavior and remaining failures
   MUST be stated explicitly in the completion report.

6. Architecture changes MUST verify allowed import directions and shared use-case behavior through
   focused boundary checks. API changes MUST test validation, public response filtering, error
   mapping, and any changed dependency/resource lifecycle with controlled adapters. Router changes
   MUST verify async CBV registration, dependency overrides, endpoint-specific authorization, and
   OpenAPI compatibility; internal class dependency fields MUST NOT appear as public parameters.
7. Frontend behavior changes MUST run the applicable TypeScript, lint, and build checks, plus focused
   interaction checks for forms and mutations when affected. Review MUST verify cache invalidation,
   server/client separation, component naming, and keyboard/error-state behavior. Missing tooling
   MUST be reported and added as explicit implementation work rather than claimed as passing.
8. Migration plans MUST identify affected existing modules, preserve CLI and ADK entry points, and
   distinguish target architecture from completed migration. Dependency and folder scaffolding
   belongs to implementation tasks, not constitution updates.

9. Persistence changes MUST verify async execution, transaction commit and rollback, cancellation
   cleanup, connection release, and current metadata initialization against isolated PostgreSQL
   schemas. Repeated initialization MUST preserve committed data. Tests MUST use the async
   persistence interfaces and cover affected constraints and concurrent operations. Reviews MUST
   reject SQLModel imports, synchronous database I/O, and shared sessions across concurrent tasks.
   Static or mocked checks MUST NOT be reported as live PostgreSQL verification.

## Governance

This constitution governs project specifications, plans, implementation, and review. Supporting
project guidance MUST remain consistent with it. Existing implementation gaps do not establish
exceptions: work touching an affected behavior MUST resolve the gap or document a maintainer-approved
exception through the quality gates above.

Amendments MUST be proposed as an explicit constitution change describing the reason, affected
principles, compatibility impact, and any required migration. A project maintainer MUST approve
amendments before merge. Each amendment MUST update the Sync Impact Report, version, and amendment
date while preserving the original ratification date.

Versioning follows semantic versioning: MAJOR for incompatible principle removal or redefinition,
MINOR for new principles or materially expanded obligations, and PATCH for clarifications without
semantic changes. Constitution versions are independent of package release versions.

Every feature plan and change review MUST assess compliance. Changes to this document MUST validate
heading structure, resolved placeholders, version consistency, ISO dates, and actionable rules.
Dependent templates and commands read this document at runtime; constitution updates MUST NOT edit
those sources as part of this workflow.

**Version**: 2.1.0 | **Ratified**: 2026-09-08 | **Last Amended**: 2026-09-09
