# Implementation Plan: Create Project Videos and Timeline Playback

**Branch**: actual Git branch `main` (unchanged); Spec Kit feature identifier `002-create-project-videos` | **Date**: 2026-09-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-create-project-videos/spec.md`

## Summary

Connect project card/detail actions to the existing production_workflow through a durable PostgreSQL-backed production worker and private ADK API server. Persist saved creative inputs, screenplay approval versions, execution checkpoints, ordered chunks and verified project-scoped cloud outputs. Display status independently of browser lifetime. Provide a timeline review page with individual chunk playback and continuous playback of the assembled movie through private byte-range media routes.

This is Phase 1 design, not implementation. Research and contracts resolve design decisions; live provider behavior and restart/media acceptance remain implementation verification gates.

## Technical Context

**Language/Version**: Python >=3.11; TypeScript 5; React 19.2.8; Next.js 16.3.4 App Router.

**Primary Dependencies**: google-adk installed 2.3.0 (pin tested integration version), google-genai, FastAPI >=0.139.0, fastapi-utils, Pydantic 2, SQLAlchemy 2.0.x asyncio, psycopg 3, HTTPX, Asyncer, GCS SDK, FFmpeg/FFprobe; existing MUI 9.4.0, NextAuth 4.24.15, TanStack Query 5.102.8, RHF 7.87.0 and Zod 4.5.4. Exact locked Python dependencies remain authoritative; do not upgrade unrelated libraries.

**Storage**: Existing private Google Cloud Storage bucket and assigned project prefixes; application PostgreSQL ORM metadata plus a fresh separate ADK session database. Temporary local directories are attempt-scoped scratch only. No migrations or automatic data deletion.

**Testing**: Existing pytest, Ruff, ty; Vitest/Testing Library, TypeScript/ESLint, Playwright. New controlled runtime tests, real PostgreSQL concurrency/restart tests and FFmpeg fixture checks. Paid provider tests opt-in and separately reported.

**Target Platform**: Local macOS development and Linux server/worker deployment; modern desktop browsers plus usable 390-pixel layouts.

**Project Type**: Existing Python web service/CLI/agent package plus Next.js authenticated web application.

**Performance Goals**: Pending UI <=1 s, start acceptance/error <=5 s p95, progress refresh <=5 s p95, playback start <=3 s p95 under spec network fixture. Two-second query polling for active attempts and pending reconciliation, including failed attempts; bounded 1 MiB media reads.

**Constraints**: One active attempt per project; exact creative-input preservation; version-bound screenplay approval; all generated media under original project prefix; private owner authorization; no browser-owned production lifetime; no blind replay of uncertain paid calls; final duration within one video frame.

**Scale/Scope**: Start/review/progress/retry plus timeline review. One active attempt per worker, sequential chunks per attempt, configurable worker pool. Validate at least two simultaneous projects, duplicate starts in two tabs, and ten-chunk playback. Full clip editing, successful regeneration, cancellation and exports remain excluded.

## Constitution Check

Pre-research gate: PASS for proposed design; current implementation gaps are required work below, not accepted exceptions.

| Principle | Design obligation and evidence | Post-design gate |
| --- | --- | --- |
| I Creative intent | Immutable snapshot; explicit version-bound screenplay approval; no duration defaults. Runtime + HTTP contracts | PASS |
| II Reference continuity | Pinned original reference through all stages; deterministic non-overlapping plan; extension-tail trimming | PASS |
| III Agent contracts | Documented invocation/interrupt/progress/manifest producers and consumers; shared application ports | PASS |
| IV Reliable production | Checkpointed jobs with trusted execution binding; bounded recovery and evidence-gated unresolved failure; durable fallback disclosure; validated chunk/full-movie media | PASS |
| V Evidence | Fixture and real-media checks separated from live ADK/GCS/provider validation in quickstart | PASS |
| VI Inward dependencies | Extract touched production tools into use cases and infrastructure adapters; ADK/CLI retain wrappers | PASS |
| VII Frontend | RHF/Zod revision form; query/service separation; local playback hook; PascalCase components; accessible MUI UI | PASS |
| VIII Async CBV boundaries | All new app API methods async @cbv; typed responses/Annotated inputs; job worker owns long work; offload GCS/SDK and supervise subprocesses | PASS |
| IX Async persistence | Short owned async SQLAlchemy sessions; metadata create_all; fresh ADK DB initialized by third-party metadata, no application migrations | PASS |

No constitution amendments or exceptions are requested. Review approval, output isolation, synchronous operations in current async tools, and directory-glob assembly are implementation prerequisites; current behavior does not justify bypassing them. Existing application/project tests must remain valid. Do not recreate databases during planning or silently as part of initialization.

## Project Structure

### Documentation (this feature)

```text
specs/002-create-project-videos/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── http.md
│   ├── production-runtime.md
│   └── ui.md
└── checklists/requirements.md
```

`tasks.md` was regenerated after this planning pass with 74 dependency-ordered tasks covering FR-020–FR-024.

### Source Code (repository root)

Planned additions/extensions, not claims these files already exist:

```text
src/omni_filmmaker/
├── domain/production/                 # states, snapshots, approval, timing/inventory rules
├── application/
│   ├── ports/                        # production repo/runtime/job/media/artifact ports
│   └── use_cases/                    # start/review/retry/reconcile/finalize/stream metadata
├── infrastructure/
│   ├── persistence/models/production.py
│   ├── persistence/repositories/production.py
│   ├── providers/                    # ADK HTTPX runtime and generation adapters
│   ├── jobs/                         # Postgres claim/lease/checkpoint adapters
│   ├── media/                        # supervised FFmpeg, probe, normalized manifest assembly
│   └── artifacts/                    # project output upload and range readers
├── api/routers/production.py          # async CBV, ownership first
├── api/schemas/production.py
├── runtime/production.py             # private ADK ASGI wrapper and trusted dispatch context
├── workers/production.py
├── agents/                           # keep production_workflow, screenwriter_workflow,
│                                     # storyboard, cinematography and existing CLI wrappers
├── bootstrap.py                      # composition for API and worker
└── infrastructure/settings.py        # typed bounded runtime/recovery settings
ui/
├── app/(workspace)/projects/[id]/timeline/page.tsx
├── app/api/projects/[id]/             # production, review, retry, timeline and media proxies
├── features/production/
│   ├── components/                   # ProductionStatus/, ProductionActions/,
│   │                                 # ScreenplayReviewDialog/, ScreenplayReviewForm/,
│   │                                 # TimelinePage/, VideoPreview/, ChunkTimeline/
│   ├── forms/screenplay-review/       # hook, schema, defaults, inferred types, mapper
│   ├── queries/                      # owner-scoped production hooks
│   ├── services/                     # HTTP/server-safe boundary
│   ├── models/                       # DTOs and pure timeline mapping
│   └── hooks/                        # single media-element playback state
├── features/projects/                # existing list/detail summary integration
├── features/auth/components/WorkspaceShell/
└── lib/http/                         # bounded private media proxy
 tests/                               # existing unit/contract/integration + media fixtures
 ui/tests/                            # integration and e2e production/playback tests
```

**Structure Decision**: Extend the existing package and App Router. Avoid separate competing pipeline or a generic editing framework. Component folders each use index.tsx. Domain/application modules import ports, never ADK/provider/ORM/HTTP types; adapters and bootstrap perform wiring.

## Phase 0 — Research Outcomes

See [research.md](research.md). Resolved runtime continuation, session durability, concurrency, storage mapping, range playback, query polling and verification strategy. Installed runtime supports typed RequestInput resumption; its session metadata setup requires no migration exception. No unresolved design clarification remains. This refinement adds fallback provenance, explicit unresolved failure/reconciliation evidence, trusted per-dispatch context, failed-state polling, and consistent attempt timestamp constraints.

## Phase 1 — Design Sequence and Integration Gates

1. **Compatibility fixture first:** pin ADK 2.3.0, create persistent sessions, exercise initial reference input and yes/no+feedback interrupts, restart and resume with no paid provider calls. Confirm supported async driver, session events, private dispatch validation, ContextVar lifetime through SSE, and cancellation cleanup. Do not expose a start button backed by in-memory-only runtime.
2. **Domain and persistence:** create production records/constraints, command idempotency and job queue; preserve project upload state=draft. Validate concurrent start/retry and version-bound review acceptance against PostgreSQL.
3. **Runtime and media extraction:** move touched blocking tool logic behind shared use cases/ports, preserve CLI wrappers, isolate directories, journal provider side effects, publish structured progress, upload every chunk and validate full movie. A provider/tool failure cannot be hidden by a final assistant response.
4. **Application interfaces:** async CBV endpoints and Next.js proxies from HTTP contract; enforce service+owner auth, CSRF, idempotency, statuses, byte ranges and disconnect cleanup.
5. **Workspace and timeline:** actions/status/review then Ready timeline. Use one player and assembled source for Play all; exact manifests drive chunk offsets. Review form maintains the prior onTouched validation UX.
6. **Verification:** controlled failures, worker restart, local media inspection, authenticated browser flows, then explicitly configured real GCS/provider run with recorded results. A checked plan is not runtime proof.

### Refinement traceability and post-design check

| Requirement | Design and implementation proof |
| --- | --- |
| FR-020 | ProductionFallback rows and tool result/manifest provenance; detail DTO and persisted notice; reload and later-failure fixtures |
| FR-021 | Durable pending/resolved reconciliation and evidence ledger; project exclusion guard for both start/retry; bounded checks and no unsafe replay |
| FR-022 | Private runtime execution channel with persisted dispatch binding; tools validate current lease and checkpoint updates use atomic fences; race/forgery tests |
| FR-023 | Shared query predicate includes reconciliation pending even failed; two-second polling, six-second stale feedback and manual refresh; timer/browser fixtures |
| FR-024 | Required created/updated in storage and DTOs; nullable start/finish until lifecycle events; reconciliation preserves terminal timestamp |

Post-design constitution review: PASS. Original reference, explicit approval, fallback disclosure, typed boundaries, short async transactions, and evidence-based verification remain enforced. All new records are initialized from ORM metadata in disposable databases; no migration or exception is introduced. The refreshed tasks cover this revised design; validate cross-artifact consistency before implementation.

The plan's contracts are normative for tasks: [data model](data-model.md), [HTTP](contracts/http.md), [runtime](contracts/production-runtime.md), [UI](contracts/ui.md), [validation guide](quickstart.md).

## Complexity Tracking

No approved constitutional violations. Separate runtime session storage, job rows and media proxy are justified by durable approval, duplicate-work prevention and private seekable playback. A broker, editor SDK, new global state library and browser SSE are deliberately unnecessary for this scope.
