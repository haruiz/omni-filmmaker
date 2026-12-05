# Implementation validation

## Implemented behavior

Saved projects now expose Create video, durable queued/processing/review states, explicit retry eligibility, and Open timeline. Saved duration, language, mode, description and generation-pinned original reference are supplied to a private ADK runtime. Approval and revision decisions use React Hook Form and Zod, persisted revision identities and idempotent commands.

Generation uses private attempt workspaces, prepared/submitted/observed/completed checkpoints, fenced writes, exact decimal plan validation, supervised FFmpeg validation/assembly, and create-only project-scoped storage. Fallback strategy, reason and chunk attribution are persisted before submission and remain visible after later failure. A timeout never triggers another generation request or a refusal-bypassing fallback.

Unresolved failures remain failed, retain their first terminal timestamp, disable fresh generation/retry and continue two-second UI polling. Read-only reconciliation records persisted runtime exclusion and provider/checkpoint evidence; unknown IDs, unavailable providers and cancellation requests are not terminal proof. Bounded batches rotate to later operations rather than starving attempts with more than eight operations. Persisted unanswered review/feedback interrupts can be recovered without replaying the original prompt; recovered feedback receives a fresh lease and dispatch.

Playback uses one native video element, explicit individual/full modes, ordered decimal timeline offsets, seeking, buffering/retry feedback and source cleanup on navigation/sign-out. Authenticated same-origin GET/HEAD media routes stream generation-pinned 1 MiB ranges after releasing database sessions. No public bucket URLs are returned.

## Evidence and commands

The tests below use isolated random PostgreSQL schemas and controlled adapters; no existing application database was dropped or altered, no real provider video was generated, and no paid generation was requested.

- ADK compatibility: pinned `google-adk==2.3.0`; persistent sessions/approval/rejection/feedback survived separate Python process exchanges using the real ADK HTTP runtime and PostgreSQL session storage.
- Provider compatibility: pinned `google-genai==2.10.0`. A transport regression test verifies exactly one HTTP POST on an ambiguous 500 response. The pinned SDK normalizes zero retry attempts unexpectedly, so the generated interactions retry policy is explicitly disabled. Tests cover original-reference continuity and a fresh authority check on initial, extension and permitted fallback paths.
- `uv run --offline --env-file .env pytest tests/unit tests/contract tests/integration -m 'not live' -q --tb=short`: the complete run after extraction/recovery changes passed **92 tests**, with two live tests deselected. The subsequently expanded invalid-saved-input contract passed, and all **six generation-orchestration tests** passed, including one additional simultaneous-project interruption test (93 distinct backend tests verified across these runs).
- `npm test` from `ui/`: **55 passed across 14 files** after stale media-event, final-frame and retry checks. Includes same-session CSRF reuse/session-change invalidation and fake-timer list/detail polling, terminal resolution, remount, manual refresh and six-second stale feedback.
- `npm run typecheck`, `npm run lint`: passed. `npm run build -- --webpack`: passed, including all production/review/timeline/media routes.
- `uv run --offline --env-file .env python tests/run_e2e.py production.spec.ts timeline.spec.ts projects.spec.ts`: **five expanded authenticated scenarios passed in 15.3 seconds** after the final keyboard/logout and two-tab additions. Real registration, verification, sign-in, draft creation and original reference reopening; production start/review reload/revision/approval with a controlled worker; one- and ten-chunk fixtures with actual FFmpeg-produced audio/video and private 206 playback. The expanded production scenario also covers stale approval rejection from a second tab, sign-out/sign-in restoration, and controlled failed-pending/resolved read responses with retained fallback notices. These injected read responses verify browser behavior; PostgreSQL reconciliation and persisted notices are tested separately.
- Focused Ruff and ty checks pass for API, application, domain, infrastructure, private runtime and workers. Architecture regression tests reject outer-layer imports in production application/domain code and preserve standalone CLI entry points.

The full-suite warnings are dependency deprecations from OpenTelemetry/ADK. UI tests emit a Vite configuration-loader advisory. These checks are not measurements of live model reliability or cloud throughput.

## Implementation location adjustments

The planned behavior is consolidated rather than represented by empty modules:

- `ProductionLifecycle`, `ProductionResults`, `ProductionRecovery` and `ProductionPlayback` split repository responsibilities under `infrastructure/persistence/repositories/production*.py`.
- Review, retry, finalization and timeline assertions are shared across HTTP contracts and PostgreSQL integration files; review HTTP cases live in `test_production_start.py`, fallback cases in `test_production_fallback.py`, and complete inventory checks in `test_production_results.py`.
- `runtime/generate.py` validates ADK context and composes adapters. `application/use_cases/generate_production_chunk.py` and `assemble_production.py` own generation/checkpoint and assembly orchestration through typed ports. Standalone CLI helpers remain available and cannot authorize application attempts.
- Pure result/media values live in the production domain and application ports. Media fixtures are generated locally by the integration/browser fixture helpers.

## Local activation status

The initial local schema lacked the production tables and `movie_projects.latest_production_attempt_id`, which caused workspace queries to fail with PostgreSQL SQLSTATE 42703. Following the user's explicit request to recreate the database, the configured application's existing tables were dropped and the current SQLAlchemy metadata initialized on 2026-09-09.

Verification found 20 tables, the required production column/tables, zero accounts and zero projects. Both project-list and production-summary queries now succeed. The running API returns 401 without authentication, and the UI redirects `/projects` to login (307). Users must register again after this reset. Cloud bucket files and local environment files were not changed.

Production runtime configuration is still incomplete. See [quickstart.md](quickstart.md) for the dedicated runtime token, separate ADK session database and worker startup. Schema initialization does not upgrade old tables; the reset above was explicitly authorized.

## Acceptance gates and remaining work

T001–T072 are complete in [tasks.md](tasks.md), with the implementation-location adjustments above. Controlled coverage includes simultaneous same-title projects with cancellation after provider acceptance, unchanged output ownership in the successful project, partial upload and duration failures, explicit conclusive refusal, ambiguous submissions, evidence-backed isolated retry, durable fallback detail reload, and browser polling/restoration.

The two-tab browser trial acknowledged both start commands in **102 ms** and returned one attempt identity. The controlled resolution test required retry eligibility within five seconds and passed. These are controlled samples, **not 95th-percentile measurements**. The five-user/network acceptance gate below remains open.

T073 requires five-user usability acceptance and measured network/performance scenarios; those have not been performed. T074 requires an explicitly authorized provider/GCS test project and paid run; no such run was performed. Real model output, production GCS generations, cloud permissions/quotas and full live playback remain unverified.

Local screenshots from authenticated fixture playback:

- `/private/tmp/omni-production-timeline-1-mobile.png`
- `/private/tmp/omni-production-timeline-10-mobile.png`
- `/private/tmp/omni-production-ready.png`

Screenshots demonstrate the fixture UI, not a live generated production.

## Final verification notes

- The expanded keyboard tests operated the first chunk with Enter, sought to the final frame with End, and verified source cleanup on route navigation and sign-out. Signed-out media requests returned 401.
- One browser run overlapped a Webpack build against the same `.next` output and failed to load generated routes. After running build and browser validation sequentially, all five scenarios passed. Do not run `next build` concurrently with this `next start` browser harness.
- The two-tab acceptance test exposed CSRF cookie rotation invalidating concurrent form submissions. The endpoint now reuses a valid token for the same session and replaces it after a session change; unit and authenticated browser tests pass.
- Final focused Ruff/ty and UI lint checks passed; `git diff --check` passed. Pre/post implementation extension hooks were skipped because `.specify/extensions.yml` is absent. The existing requirements checklist remains unchanged (16 checked, zero unchecked).
