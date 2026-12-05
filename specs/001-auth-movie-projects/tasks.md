# Tasks: Authentication and Private Movie Projects

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [HTTP contracts](contracts/http.md),
[UI contracts](contracts/ui.md), [quickstart.md](quickstart.md).

**Prerequisites**: Approved design artifacts above and constitution v2.0.0. Actual checkout branch
is `main`; feature directory is `specs/001-auth-movie-projects`. This file creates work items only.

**Tests**: Included because the specification explicitly requires acceptance validation, fault and
concurrency cases, and constitutional compliance; the plan specifies the concrete test suites.
Write each story's tests before its implementation, observe meaningful failures, then make them pass.

**Organization**: Five story phases in spec priority order, preceded by setup/foundation and followed
by cross-cutting verification. No generation, legacy media migration, or unrelated agent refactor.

## Format: `[ID] [P?] [Story] Description`

Every checkbox is executable work with a sequential ID and concrete file targets. `[P]` tasks may
run together only once their phase prerequisites are complete; unmarked tasks execute sequentially.
A checkpoint is a verification boundary, not authorization to deploy or skip remaining stories.

## Path Conventions

Paths are repository-relative. Backend: `src/omni_filmmaker/`; frontend: `ui/`; database schema
owner: `src/omni_filmmaker/infrastructure/persistence/models/`; tests: `tests/` and `ui/tests/`. Preserve unrelated working-tree changes.
Component folders use PascalCase with `index.tsx`; form hooks, schemas, defaults, and mappers live
outside presentation. Do not introduce a second ORM or NextAuth database adapter.

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Install and configure the existing roots without moving the application.
- [X] T001 Add the planned FastAPI/SQLAlchemy/Psycopg/GCS/Pillow/identity/mail dependencies and pytest/Ruff/ty/HTTPX dev tools in `pyproject.toml`; preserve ADK/CLI dependencies and refresh `uv.lock` with a successful resolver check.
- [X] T002 Pin NextAuth 4.24.15 and compatible RHF/Zod/TanStack Query/MUI plus Vitest/RTL/Playwright in `ui/package.json` and `ui/yarn.lock`; retain Next.js 16.3.4, React 19.2.8, and Yarn 1.22.22; define non-watching test, typecheck, and test:e2e scripts.
- [X] T003 [P] Implement root `.env` loading and validated `DATABASE_URL`, `GCS_BUCKET_NAME`, origin, service-secret, SMTP, and encryption settings in `src/omni_filmmaker/infrastructure/settings.py` and `.env.example`; reject empty bucket names and never create a bucket.
- [X] T004 [P] Implement server-only NextAuth/BFF configuration validation in `ui/lib/auth/config.ts` and `ui/.env.example` using the exact variables from quickstart; no NEXT_PUBLIC_ secrets and no real credentials in templates.
- [X] T005 Configure pytest/live markers and disposable PostgreSQL plus fake-clock/storage/mail fixtures in `tests/conftest.py`, `tests/fixtures/adapters.py`, and `pyproject.toml`; make boundary tests independent of paid providers.
- [X] T006 Configure Vitest/RTL and Playwright in `ui/vitest.config.ts`, `ui/playwright.config.ts`, and `ui/tests/setup.ts`; isolate external provider fixtures and forbid test authentication in production builds.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Establish shared ports, session authority, and transport boundaries. Complete this phase before any story implementation.
- [X] T007 Define typed repository/unit-of-work, clock, token, password, mail, and storage ports in `src/omni_filmmaker/application/ports/accounts.py`, `src/omni_filmmaker/application/ports/projects.py`, and `src/omni_filmmaker/application/ports/resources.py`; domain/application imports must not depend on frameworks or SDKs.
- [X] T008 Set up async SQLAlchemy engine/session lifecycle and model-based schema initialization in `src/omni_filmmaker/infrastructure/persistence/database.py`; use real PostgreSQL, explicit transactions, UTC timestamps, and server-generated UUIDv4.
- [X] T009 Create plain account entities in `src/omni_filmmaker/domain/accounts/entities.py`, SQLAlchemy mappings in `src/omni_filmmaker/infrastructure/persistence/models/accounts.py`; preserve User constraints verbatim: "UUID id PK; email_normalized unique nonnull; display_name nullable; email_verified_at nullable; password_hash nullable; created_at; updated_at"; SignInIdentity: "UUID id; user_id FK; provider enum credentials/google/github; subject string; unique(provider, subject); unique(user_id) for this release's one sign-in method"; Session: "UUID id; user_id FK; token_hash unique; issued_at; expires_at <= issued_at + 7 days; revoked_at nullable".
- [X] T010 Implement Argon2id password hashing and random 256-bit token generation/hash adapters in `src/omni_filmmaker/infrastructure/identity/passwords.py` and `src/omni_filmmaker/infrastructure/identity/tokens.py`; start at 19 MiB/2 iterations/parallelism 1, dummy-verify unknown accounts, never persist raw bearer/challenge tokens.
- [X] T011 Implement account/session repositories and session issue/validate/revoke use cases in `src/omni_filmmaker/infrastructure/persistence/repositories/accounts.py` and `src/omni_filmmaker/application/use_cases/sessions.py`; validate expiry/revocation on every access and maintain the absolute seven-day deadline despite cookie refresh.
- [X] T012 Create FastAPI app/bootstrap, Annotated dependencies, errors, and sanitized request logging in `src/omni_filmmaker/main.py`, `src/omni_filmmaker/bootstrap.py`, `src/omni_filmmaker/api/dependencies.py`, and `src/omni_filmmaker/api/exception_handlers.py`; require service authentication on backend routes, protect private reads/writes with session validation (revocation has its separate service-only dependency), implement GET /v1/me in `src/omni_filmmaker/api/routers/sessions.py` using the existing session use case, declare `[tool.fastapi]` in `pyproject.toml`, and preserve the existing CLI.
- [X] T013 Implement private backend HTTP forwarding, exact Origin checks, session-bound and anonymous pre-auth CSRF protections in `ui/lib/http/server.ts` and `ui/lib/auth/csrf.ts`; strip browser-supplied identity/Authorization/service headers, enforce configured private origin, and expose CSRF initialization via `ui/app/api/csrf/route.ts` without leaking service secrets.
- [X] T014 Create Material UI theme, query client, client transport, and application providers in `ui/theme/index.ts`, `ui/lib/query/client.ts`, `ui/lib/http/client.ts`, `ui/components/AppProviders/index.tsx`, and `ui/app/layout.tsx`; client transport supports upload progress, CSRF, typed errors, and no direct component HTTP.
- [X] T015 Add and run inward-import, schema uniqueness, session revocation, and secret/CSRF boundary checks in `tests/unit/test_architecture.py`, `tests/integration/test_sessions.py`, and `ui/tests/unit/csrf.test.ts`; test GET /v1/me for active, missing, expired, and revoked sessions plus invalid service authentication before US1 begins; verify CLI help still works and record results in `specs/001-auth-movie-projects/validation.md`.

**Checkpoint**: No story bypasses these session/transport boundaries. The later privacy story adds complete logout/cache behavior and adversarial end-to-end proof, not the first authorization checks.

## Phase 3: User Story 1 - Register and Sign In with Email and Password (Priority: P1)

**Goal**: A visitor registers, verifies email, and signs into a persistent personal workspace.

**Independent Test**: Fresh registration -> verification -> credentials sign-in -> refresh retains the user; no existing movie required.
- [X] T016 [P] [US1] Write registration/verification/credentials and throttle contract tests in `tests/contract/test_credentials.py` covering generic known/unknown responses, concurrent email uniqueness, required verification, token single-use/expiry, and five failures/15 minutes.
- [X] T017 [P] [US1] Write account form and NextAuth cookie/public-session tests in `ui/tests/integration/credentials.test.ts` covering field errors, cookie refresh/expiry, secret omission, CSRF failures, and no client-driven identity changes.
- [X] T018 [US1] Add AccountChallenge, ThrottleWindow, and MailOutbox entities/mappings in `src/omni_filmmaker/domain/accounts/challenges.py`, `src/omni_filmmaker/infrastructure/persistence/models/challenges.py`; preserve "UUID id; user_id FK; purpose verify_email/reset_password; token_hash unique; expires_at; consumed_at nullable; created_at", "key_hash; purpose; window_start; count; blocked_until; unique(key_hash, purpose, window_start)", and "UUID id; challenge_id FK; encrypted_payload; state pending/sending/sent/failed; attempts; next_attempt_at; lease_until; created_at; expires_at".
- [X] T019 [US1] Implement atomic throttles and challenge repositories in `src/omni_filmmaker/infrastructure/persistence/repositories/challenges.py`; preserve "Verification TTL is 24h; reset TTL is 30m." and "Issuing a replacement challenge invalidates previous unused challenges of the same purpose."; enforce five failures/account-source pair/15 minutes and combined three verification/reset messages/destination/hour for known and unknown addresses.
- [X] T020 [US1] Implement encrypted transactional outbox, bounded SMTP retry/lease processing, payload erasure, and the maintenance worker entry point in `src/omni_filmmaker/infrastructure/mail/outbox.py`, `src/omni_filmmaker/infrastructure/mail/smtp.py`, and `src/omni_filmmaker/workers/maintenance.py`; support `--once`, no synchronous mail in registration, no real-user mail during routine tests.
- [X] T021 [US1] Implement registration, resend, verification consumption, and credential login in `src/omni_filmmaker/application/use_cases/register.py`, `src/omni_filmmaker/application/use_cases/verify_email.py`, and `src/omni_filmmaker/application/use_cases/credential_login.py`; preserve "Email is trimmed and case-folded consistently at input and storage; aliases are not collapsed." and "Passwords are 15–128 Unicode characters, never trimmed."; do not overwrite an existing pending account.
- [X] T022 [US1] Implement typed account schemas and register/resend/verify plus private credentials exchange routes in `src/omni_filmmaker/api/schemas/accounts.py`, `src/omni_filmmaker/api/routers/accounts.py`, and `src/omni_filmmaker/api/routers/internal_auth.py`; honor 202/204/400/401/422/429 contracts and trusted ingress source identifiers, and wire routers in bootstrap.
- [X] T023 [US1] Implement NextAuth v4 credentials authorize/JWT/session callbacks and chunk-aware server-only cookie extraction in `ui/lib/auth/options.ts`, `ui/lib/auth/session.ts`, and `ui/app/api/auth/[...nextauth]/route.ts`; store backend token only in encrypted cookie, validate public session through backend, and never extend backend expiry or accept session-update identity fields.
- [X] T024 [US1] Add register/resend/verify BFF handlers in `ui/app/api/account/register/route.ts`, `ui/app/api/account/verification/resend/route.ts`, and `ui/app/api/account/verify/route.ts`; implement `ui/features/auth/services/accounts.ts` and `ui/features/auth/queries/accounts.ts` with anonymous CSRF and generic error mapping.
- [X] T025 [US1] Build login/register/verify form modules rooted at `ui/features/auth/forms/login/index.ts`, `ui/features/auth/forms/register/index.ts`, and `ui/features/auth/forms/verify-email/index.ts`, each with schema.ts/types.ts/defaultValues.ts/mappers.ts; create matching `LoginForm/index.tsx`, `RegisterForm/index.tsx`, and `VerifyEmailForm/index.tsx` under `ui/features/auth/components/` plus `ui/app/(auth)/login/page.tsx`, `ui/app/(auth)/register/page.tsx`, and `ui/app/(auth)/verify-email/page.tsx`; token GET never consumes and challenge pages are no-referrer.
- [X] T026 [US1] Add an authenticated workspace shell in `ui/app/(workspace)/layout.tsx`, an initial signed-in landing page in `ui/app/(workspace)/projects/page.tsx`, and `ui/features/auth/components/WorkspaceShell/index.tsx`; run credentials/verification end-to-end tests in `ui/tests/e2e/credentials.spec.ts` with captured test mail and validate NextAuth compatibility against installed Next/React.

**Checkpoint**: Credentials account access is demonstrable without project creation. No deployment claim until privacy/recovery and remaining release requirements pass.

## Phase 4: User Story 2 - Sign In with Google or GitHub (Priority: P1)

**Goal**: Both provider identities create/access the correct account without a local password.

**Independent Test**: With account/session foundation from US1, exercise fresh/repeat callbacks for each provider, missing verified email, and email collisions independently of movie creation.
- [X] T027 [P] [US2] Write identity resolution contract tests in `tests/contract/test_provider_login.py` for provider-subject stability, new-identity email collisions, missing verified email, concurrency, and rejection of unauthenticated internal exchange.
- [X] T028 [P] [US2] Write provider callback/BFF tests in `ui/tests/integration/oauth.test.ts` for cancellation, provider failure, invalid state, forged identity updates, public-token omission, and verified GitHub email selection.
- [X] T029 [US2] Implement provider login transaction in `src/omni_filmmaker/application/use_cases/provider_login.py` and extend `src/omni_filmmaker/api/routers/internal_auth.py`; resolve existing provider subject first, require verified email for new identities, explicitly reject collisions, and create user/identity/session atomically.
- [X] T030 [US2] Implement Google/GitHub server adapters in `ui/lib/auth/providers.ts` and wire `ui/lib/auth/options.ts`; verify Google email_verified, use authenticated GitHub user:email lookup, exchange identity only on initial verified callback, discard provider access tokens, and keep automatic linking disabled.
- [X] T031 [US2] Create `ui/features/auth/components/ProviderSignInButtons/index.tsx`, compose it in `ui/features/auth/components/LoginForm/index.tsx`, and add callback/error handling in `ui/features/auth/services/provider-signin.ts`; redirect only to validated same-origin destinations.
- [X] T032 [US2] Add provider browser scenarios in `ui/tests/e2e/providers.spec.ts`, run fixture tests, and document live callback test outcomes separately in `specs/001-auth-movie-projects/validation.md`; no fixture result may be reported as live OAuth success.

## Phase 5: User Story 3 - Create and Reopen a Movie Project (Priority: P1)

**Goal**: Save required movie settings and a confirmed original reference image under one automatically assigned GCS UUID folder.

**Independent Test**: Using a seeded authenticated owner or US1 login, create/reopen two same-title projects, verify unique folders, exact settings, private stored images, and one result after retries. OAuth is not required.
- [X] T033 [P] [US3] Write reservation/upload/list/detail contract tests in `tests/contract/test_projects.py` for all required fields, decimal preservation, storage path overrides, pagination, typed errors, retry payload conflicts, missing .env bucket, and expired attempts.
- [X] T034 [P] [US3] Write upload fault/concurrency tests in `tests/integration/test_upload_consistency.py` covering valid formats, 20 MiB and 40,000,000-pixel boundaries, 512 MiB/10-second validation-budget exhaustion, worker unavailability, animation/corruption, uncertain GCS success, DB failure after write, session expiry, concurrent finalize/cleanup, attached-object protection, cleanup crashes before delete and after delete/before commit, five-minute lease reclaim, stale-token commits, missing generations, and replacement-generation protection.
- [X] T035 [P] [US3] Write project form/query tests in `ui/tests/integration/project-create.test.tsx` covering RHF/File ownership, video-type meanings, no defaults, validation, transfer versus storage status, same-key retry, and image reselection/checksum.
- [X] T036 [P] [US3] Author `ui/tests/e2e/projects.spec.ts` before project implementation, covering required-field and image validation, create/reopen, all three video types, same-title distinct projects, interrupted upload and same-key retry; use seeded owners and controlled storage fixtures, then execute at T049.
- [X] T037 [US3] Create entities in `src/omni_filmmaker/domain/projects/entities.py`, mappings in `src/omni_filmmaker/infrastructure/persistence/models/projects.py`; preserve MovieProject "UUID id PK; owner_id FK; title; description; duration_seconds numeric; language text; video_type enum narrative/dialogue/mixed; bucket_name; prefix; state; created_at; updated_at", CreationAttempt "UUID id PK; project_id unique FK; owner_id FK; idempotency_key UUID; payload_digest; expected_image_sha256; state; lease_token nullable; lease_until nullable; expires_at; last_error_code nullable; unique(owner_id,idempotency_key)", and ReferenceImage "UUID id; project_id unique FK; original_filename; content_type; size_bytes; sha256; bucket_name; object_key; object_generation; state reserved/stored/attached/deleting/deleted; uploaded_at nullable".
- [X] T038 [US3] Implement domain validation and request/response DTOs in `src/omni_filmmaker/domain/projects/validation.py` and `src/omni_filmmaker/api/schemas/projects.py`; preserve "Title: 1–120 trimmed characters. Description: 1–2,000 trimmed characters.", "Duration is finite and positive, stored as unconstrained PostgreSQL numeric and carried as a decimal string on the wire;", "Language is a nonblank trimmed string preserving the chosen label;", and "Video type is exactly narrative/dialogue/mixed with the meanings in the specification."; explicitly reject NaN/infinities and unknown owner/bucket fields.
- [X] T039 [US3] Implement owner-scoped repositories, reservation, canonical payload digest, leases, and tombstone replay in `src/omni_filmmaker/infrastructure/persistence/repositories/projects.py` and `src/omni_filmmaker/application/use_cases/reserve_project.py`; preserve "Project prefix is exactly `<project-id>/`; output URI is `gs://<bucket_name>/<project-id>/`." and "Unique(bucket_name,prefix) and unique(bucket_name,object_key) prevent overlapping ownership."; freeze bucket at reservation, return 409 changed-payload/410 expired-key, and never list pending records as drafts.
- [X] T040 [US3] Implement bounded spooled-file validation and isolated Pillow process in `src/omni_filmmaker/infrastructure/artifacts/image_validation.py` and `src/omni_filmmaker/workers/image_validation.py`; preserve "Enforce image size 1–20,971,520 bytes and static images."; decode JPEG/PNG/WebP, verify checksum/content, reject animation, enforce 40,000,000 pixels, 10-second wall time and 512 MiB worker memory, distinguish field-specific 422 limits from retryable 503 worker unavailability, preserve original bytes, and test large-dimension compressed fixtures.
- [X] T041 [US3] Implement GCS create-only upload/get/delete-generation adapter in `src/omni_filmmaker/infrastructure/artifacts/gcs.py`; use `<project-id>/reference.<ext>` from decoded format, ADC and configured bucket, if_generation_match=0, ownership/digest metadata, bounded retries, generation-specific reads/deletes, and no public/signed image URLs.
- [X] T042 [US3] Implement upload/finalize/reconcile in `src/omni_filmmaker/application/use_cases/upload_reference.py`; use pending_upload -> uploading -> completed and retryable_failure paths, a 10-minute execution bound, active lease checks, digest/size/generation reconciliation, and session/owner revalidation before atomic reference attachment plus draft completion.
- [X] T043 [US3] Implement expired-attempt cleanup in `src/omni_filmmaker/application/use_cases/cleanup_uploads.py` and integrate `src/omni_filmmaker/workers/maintenance.py`; expire after one hour, poll every five minutes, CAS cleaning with a five-minute reclaimable lease before generation-specific delete, persist generation before deletion, treat missing generation as success, fence terminal DB commits by current lease token, recover delete-before-commit crashes without deleting replacements, retain replay tombstones, retry failures, and alert before the 24-hour deadline without deleting completed references.
- [X] T044 [US3] Implement owner-bound reservation/status/upload/list/detail/preview routes in `src/omni_filmmaker/api/routers/projects.py` and `src/omni_filmmaker/application/use_cases/read_projects.py`; use Annotated dependencies, one operation/function, router metadata, 20 MiB actual file/22 MiB envelope limits, 202 lease polling, draft-only newest-first cursor pagination (default 20, range 1–100), and private/no-store image streaming.
- [X] T045 [US3] Implement Node-runtime bounded BFF routes in `ui/app/api/project-attempts/route.ts`, `ui/app/api/project-attempts/[id]/route.ts`, `ui/app/api/project-attempts/[id]/reference/route.ts`, `ui/app/api/projects/route.ts`, `ui/app/api/projects/[id]/route.ts`, and `ui/app/api/projects/[id]/reference/route.ts`; enforce CSRF/session before body processing, no-store responses, ingress limits, and never proxy arbitrary object paths.
- [X] T046 [US3] Implement exact DTOs, central query keys, services, reserve/upload/status hooks, invalidation and file digest calculation in `ui/features/projects/models/project.ts`, `ui/features/projects/services/projects.ts`, and `ui/features/projects/queries/projects.ts`; preserve decimal strings and idempotency key across same-owner retries.
- [X] T047 [US3] Implement `ui/features/projects/forms/create-project/index.ts` with schema.ts/types.ts/defaultValues.ts/mappers.ts and `ui/features/projects/components/ProjectCreateForm/index.tsx`; require all five metadata fields plus image, exact narrative/dialogue/mixed descriptions, unselected type, progress/retry states, preview URL cleanup, and no useForm/HTTP/DTO mapping in presentation.
- [X] T048 [US3] Create list/empty-state/detail/creation containers in `ui/features/projects/components/ProjectList/index.tsx`, `ui/features/projects/components/ProjectDetail/index.tsx`, and `ui/features/projects/components/ProjectCreatePage/index.tsx`; compose `ui/app/(workspace)/projects/page.tsx`, `ui/app/(workspace)/projects/new/page.tsx`, and `ui/app/(workspace)/projects/[id]/page.tsx` with saved settings, read-only output path and private original preview; no generate/share/edit/delete actions.
- [X] T049 [US3] Run `ui/tests/e2e/projects.spec.ts` and `tests/integration/test_upload_consistency.py` through restart, retries, all three types, each format, cleanup --once, and same-title projects; record byte-digest/storage verification in `specs/001-auth-movie-projects/validation.md` with no live claims from fake storage.

## Phase 6: User Story 4 - Keep Movie Workspaces Private (Priority: P1)

**Goal**: Complete logout/session revocation, cross-account cache isolation, and adversarial privacy verification.

**Independent Test**: Two seeded owners and a signed-out browser cannot cross-read/write projects or images; logout, expiry, back navigation, and account switching disclose no old content.
- [X] T050 [P] [US4] Write authorization/revocation tests in `tests/contract/test_privacy.py` for /me, revoke with active/expired/revoked/unknown/absent tokens, invalid service authentication, database outage, BFF Origin/CSRF enforcement with expired cookies, project/attempt/image access, forged headers, expired sessions, identical missing/nonowned 404s, and retryable backend logout failure.
- [X] T051 [P] [US4] Write two-account browser cache/history/cross-tab scenarios in `ui/tests/e2e/privacy.spec.ts` covering previews, cookie replay after logout, session update forgery, and safe return destinations.
- [X] T052 [US4] Implement POST /v1/session/revoke in `src/omni_filmmaker/api/routers/sessions.py`, plus `ui/app/api/me/route.ts` and `ui/app/api/session/revoke/route.ts`; reuse Foundation GET /v1/me for the BFF; require service authentication but bypass active-session validation for revoke, return 204 for expired/revoked/unknown/absent bearer, retain Origin/CSRF at the BFF, revoke authoritative session before cookie clearing, and report unconfirmed revocation as failure.
- [X] T053 [US4] Implement logout orchestration in `ui/features/auth/services/logout.ts`, `ui/features/auth/components/SignOutButton/index.tsx`, and `ui/lib/auth/options.ts`; backend revoke first, NextAuth signOut second, awaited event defense-in-depth, same-origin redirects, and visible retry on backend failure.
- [X] T054 [US4] Implement session/history/cross-tab revalidation and private-state concealment in `ui/components/SessionBoundary/index.tsx` and integrate `ui/components/AppProviders/index.tsx` and `ui/features/auth/components/WorkspaceShell/index.tsx`; clear query/form/file/object-URL state on logout/account switching and revalidate before restoring private views.
- [X] T055 [US4] Run the complete two-user privacy matrix in `tests/contract/test_privacy.py` and `ui/tests/e2e/privacy.spec.ts`; inspect HTML/session JSON/logs for secrets and verify no shared image cache, recording findings in `specs/001-auth-movie-projects/validation.md`.

## Phase 7: User Story 5 - Recover Password Access (Priority: P2)

**Goal**: A password user regains access while keeping project ownership and invalidating all previous sessions.

**Independent Test**: Seed a verified password account with sessions/projects, consume a reset link, and verify new password works, old password/sessions fail, and projects are unchanged.
- [X] T056 [P] [US5] Write challenge/reset transaction tests in `tests/contract/test_password_recovery.py` for unknown/provider-only accounts, 30-minute TTL, replay, password policy, combined mail budget, concurrent consumption, and atomic session revocation.
- [X] T057 [P] [US5] Write reset form and browser scenarios in `ui/tests/e2e/password-recovery.spec.ts` covering GET nonconsumption, invalid/expired token, visible errors, and reauthentication after reset.
- [X] T058 [US5] Implement forgot/reset use cases in `src/omni_filmmaker/application/use_cases/reset_password.py`; preserve "Reset consumes the challenge, replaces the password hash, and revokes all sessions atomically." and "Unknown emails and provider-only reset requests have the same public acknowledgment but no reset."; reuse encrypted outbox, invalidate previous challenges, and keep existing project ownership.
- [X] T059 [US5] Add password forgot/reset routes in `src/omni_filmmaker/api/routers/accounts.py` and BFF handlers at `ui/app/api/account/password/forgot/route.ts` and `ui/app/api/account/password/reset/route.ts`; preserve 202 generic request response and 204/400/422 reset contract with CSRF and no-referrer token pages.
- [X] T060 [US5] Implement service/query additions in `ui/features/auth/services/accounts.ts` and `ui/features/auth/queries/accounts.ts`; create forms under `ui/features/auth/forms/forgot-password/index.ts` and `ui/features/auth/forms/reset-password/index.ts` with separate schema/types/defaultValues/mappers, PascalCase `ForgotPasswordForm/index.tsx` and `ResetPasswordForm/index.tsx`, and routes `ui/app/(auth)/forgot-password/page.tsx` and `ui/app/(auth)/reset-password/page.tsx`.
- [X] T061 [US5] Run recovery browser/transaction tests in `ui/tests/e2e/password-recovery.spec.ts` and `tests/contract/test_password_recovery.py`, including preexisting project preservation and other-session denial; record results in `specs/001-auth-movie-projects/validation.md`.

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Verify all stories and release boundaries; do not mark implementation complete based on a build alone.
- [ ] T062 Implement repeatable 50-user load and maximum-image validation in `tests/integration/test_acceptance_load.py`; measure p95 list/draft visibility <=2 seconds after auth/upload confirmation, include failures, and record SC-001 human usability evidence separately in `specs/001-auth-movie-projects/validation.md`.
- [X] T063 Finalize sanitized auth/upload/outbox/cleanup events, age metrics, and alerts in `src/omni_filmmaker/infrastructure/observability.py` and `src/omni_filmmaker/workers/maintenance.py`; redact tokens/cookies/emails and surface inability to meet cleanup deadlines without false success.
- [ ] T064 Run Ruff, ty, pytest, TypeScript, ESLint, Vitest, Playwright, and Next build per `specs/001-auth-movie-projects/quickstart.md`; verify `src/omni_filmmaker/cli.py` help and existing agent imports, architecture/component boundaries, and focused git diff checks; resolve failures or record explicit external blockers in `specs/001-auth-movie-projects/validation.md`.
- [ ] T065 Validate configured Google/GitHub callbacks, test SMTP, and private GCS write/reopen/anonymous-denial/cleanup in `tests/integration/test_live_services.py` and `specs/001-auth-movie-projects/validation.md`; use approved test identities/isolated objects, never unrelated-user messaging or video generation; leave live gates uncompleted if credentials are unavailable.
- [X] T066 Update actual setup/run/test instructions, environment templates, and evidence in `README.md`, `.env.example`, `ui/.env.example`, and `specs/001-auth-movie-projects/quickstart.md`; document private API exposure, TLS, worker supervision, ingress limits, database recreation and schema initialization, and verified-versus-unverified behavior.

## Dependencies & Execution Order

### Phase Dependencies

Setup -> Foundation -> US1 -> US2 -> US3 -> US4 -> US5 -> final verification is the safe default.
All tests marked [P] within a story may run together after that story's prerequisites; implementations
remain sequential within their phase. A test task completes when meaningful failures are established;
the story checkpoint requires them to pass. No future-phase task is silently assumed complete.

### User Story Dependencies

```text
Setup -> Foundation -> US1 (account lifecycle and NextAuth)
                         |-> US2 (provider sign-in)
                         |-> US3 (projects and uploaded references) -> US4 (full privacy proof)
                         |-> US5 (password recovery)
US2 + US3 + US4 + US5 -> final verification
```

US2 and US3 can be tested independently after US1 using existing sessions; US3 does not need OAuth.
US4 uses US3's resources for its full adversarial proof. US5 needs US1's challenge/outbox foundation;
its project-preservation acceptance runs once US3 is available. For an end-user release, US4 remains
a mandatory gate for all earlier stories. Foundation/session and US3 owner checks are never deferred.

Implementations that touch `ui/lib/auth/options.ts`, account routes/services, bootstrap, schema initialization,
maintenance worker, or validation.md must be serialized even if their conceptual stories differ.
The default numeric order avoids those conflicts. Parallel examples below do not authorize automatic
agent spawning; they describe independent work opportunities.

### Parallel Opportunities

- Setup: T003 and T004, after dependency setup; separate backend/frontend settings.

## Parallel Example: User Story 1

After story prerequisites, run T016, T017 together; each writes a different test file. Complete this test group before the story model/service work.

## Parallel Example: User Story 2

After story prerequisites, run T027, T028 together; each writes a different test file. Complete this test group before the story model/service work.

## Parallel Example: User Story 3

After story prerequisites, run T033, T034, T035, T036 together; each writes a different test file. Complete this test group before the story model/service work.

## Parallel Example: User Story 4

After story prerequisites, run T050, T051 together; each writes a different test file. Complete this test group before the story model/service work.

## Parallel Example: User Story 5

After story prerequisites, run T056, T057 together; each writes a different test file. Complete this test group before the story model/service work.

## Implementation Strategy

### MVP First

Complete Setup, Foundation, and US1 for an internal registration/verification/sign-in demonstration.
For the first useful movie-workspace release, include US3 plus US4 privacy verification; the full
requested feature also requires US2 and US5. Do not describe a credentials-only demo as the complete
requested app. Do not deploy automatically at a checkpoint.

### Incremental Delivery

After each story, run its independent acceptance tests and update evidence. Preserve one stable
schema owner, existing CLI/agent entry points, and user-supplied artwork. No code implementation,
dependency installation, bucket provisioning, or database initialization is performed by tasks generation itself.

## Requirement Coverage

| Requirements | Primary phases |
|---|---|
| FR-001–004, FR-006–007 | Foundation, US1; providers extended in US2 |
| FR-005 | US2 |
| FR-008, FR-013–014, FR-016 | Foundation session boundaries, US3 owner checks, US4 |
| FR-009 | US5 |
| FR-010–012, FR-015, FR-019–026 | US3 |
| FR-017 | All UI story checkpoints, final verification |
| FR-018 | Setup preservation and final CLI/agent checks |
| SC-001–010 | Story acceptance tests and final load/live/evidence tasks |

## Notes

All tasks start unchecked. [P] means separate files and satisfied prerequisites, not permission to
ignore dependencies. Model tasks quote field constraints from data-model.md; no default may silently
replace explicit creative settings. Browser/DB checks and provider fakes cannot substitute for live
OAuth/GCS evidence. External credentials are operational prerequisites, not reasons to fabricate
completion. No extension hooks were configured when this task list was generated.

## Implementation status — 2026-09-09

- T001–T061, T063 and T066 completed; see validation.md for scope and results.
- T062: automated 50-concurrent-owner and image-boundary checks pass. Human usability evidence
  from ten representative users is unavailable; this task remains open.
- T064: feature Ruff, full-src ty, backend/frontend/browser checks, Webpack production build,
  CLI and agent imports pass. Full-repository Ruff still reports 15 findings in pre-existing
  agent code outside this feature. This repository-wide gate remains open.
- T065: opt-in isolated live-test harness is provided, but OAuth/SMTP/GCS credentials and approved
  identities are not configured. No live success is claimed; this task remains open.
