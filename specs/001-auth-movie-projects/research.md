# Research: Authentication and Private Movie Projects

Date: 2026-09-08. Decisions below are design decisions, not implemented behavior.

## Existing baseline

The checkout has Next.js 16.3.4, React 19.2.8, TypeScript 5, Yarn 1.22.22, Python >=3.11,
Pydantic 2, Google ADK, and a Typer CLI. There is no application-owned FastAPI entry point,
project database, authentication package, or feature UI yet. Preserve `ui/app/`,
`src/omni_filmmaker/cli.py`, and existing agent entry points. The working tree contains unrelated
changes. Spec Kit reports feature identifier `001-auth-movie-projects`; actual Git branch is `main`.

## Authentication and ownership

**Decision:** NextAuth handles browser cookies, credentials integration, and Google/GitHub OAuth.
Use explicit JWT session strategy, with a backend-issued opaque session token inside the encrypted
cookie only. FastAPI owns accounts, identity resolution, password verification, and revocable
sessions in PostgreSQL. No NextAuth database adapter or second ORM/schema owner is introduced.
The browser sees only whitelisted user data and expiry, never the backend token.

**Rationale:** Credentials integration needs an application-managed credential store. Every backend
operation checks a hashed session token against expiry/revocation; password reset can revoke all
sessions immediately. Cookie refresh must not extend the backend's seven-day absolute deadline.
This is a custom integration, not automatic database-session support supplied by NextAuth.

**Alternatives considered:** A purely stateless token cannot meet immediate revocation. Sharing
NextAuth cookie cryptography with Python couples the API to library internals. Two database writers
would duplicate account and schema logic. An adapter plus database session strategy is not the
chosen credentials integration.

Sources: [Credentials](https://next-auth.js.org/providers/credentials),
[Callbacks](https://next-auth.js.org/configuration/callbacks),
[JWT helper](https://next-auth.js.org/tutorials/securing-pages-and-api-routes).

## Browser/backend trust boundary

**Decision:** Next.js is a same-origin backend-for-frontend (BFF). Route handlers and Server
Components call server-only services. Those services decode the cookie with the supported
NextAuth helper and forward the opaque token over a private authenticated backend connection.
FastAPI never accepts a browser-supplied user ID as proof. OAuth identity exchange is restricted
to the trusted NextAuth server after provider validation. Resolve `(provider, subject)` first;
only new identities require a verified email and a collision-free account email.

**Rationale:** One browser origin simplifies CSRF and keeps API credentials private. Existing
provider identities remain stable if display name or email changes. A verified matching email
never automatically links an account. Google sign-in does not authorize GCS access.

**Alternatives considered:** Browser bearer storage and signed public image URLs weaken the stated
logout and privacy behavior. Use authenticated streaming previews instead. Keep ordinary mutations
behind Origin checks and a session-bound CSRF token; NextAuth retains its own OAuth/CSRF protections.

Local evidence: `ui/node_modules/next/dist/docs/01-app/02-guides/authentication.md`,
`01-app/01-getting-started/15-route-handlers.md`, and `01-app/02-guides/environment-variables.md`.

## Persistence, passwords, and mail

**Decision:** local PostgreSQL 17+, async SQLAlchemy/Psycopg 3 adapters, schema creation directly from SQLAlchemy metadata. For now, recreate the database after model
changes instead of maintaining migrations. Use Argon2id via argon2-cffi (19 MiB memory, 2 iterations, parallelism 1 as initial baseline,
benchmark before release). Use SHA-256 hashes for random 256-bit session/challenge tokens, never
plaintext persistence. Verification and recovery use backend SMTP delivery through a transactional
outbox; transient outbox secrets are encrypted and erased after delivery/expiry. Poll workers with
bounded retries rather than executing mail synchronously during registration.

**Rationale:** Unique constraints settle concurrent identity/project creation. Persistent throttling
and outbox records work across process restarts. Uniform public responses and dummy password
verification for unknown accounts reduce account enumeration.

**Alternatives considered:** In-memory throttles fail across workers. Redis and a separate queue
are unnecessary for this bounded first feature. SQLAlchemy is a direct dependency and owns the declarative ORM mappings; its asyncio API
uses Psycopg 3 for native asynchronous PostgreSQL access.

Sources: [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html),
[OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).

## Image ingestion and private storage

**Decision:** Reserve an owner-bound creation attempt and UUIDv4 project ID. Upload through the
BFF to FastAPI using a bounded multipart stream. Validate JPEG/PNG/static WebP content and the
20 MiB limit before writing original bytes to `gs://GCS_BUCKET_NAME/<project-id>/reference.<ext>`.
Use Pillow in a bounded isolated validation process; reject undecodable/animated images and treat
resource-limit failures as image-validation failures. The accepted limits are 40,000,000 pixels,
512 MiB per isolated worker, and 10 seconds wall time from worker start through decode.
The supervisor enforces termination; distinguish 422 resource-limit errors from retryable 503
worker unavailability. Test exact boundaries and large-dimension compressed fixtures, and never
disable decompression checks. These are project policy choices, not library defaults.
Image validation does not determine whether the contents actually depict characters and scenery.

**Rationale:** A server-side upload makes validation and authorization enforceable without issuing
browser cloud credentials. FastAPI UploadFile supports spooled uploads; enforce byte counts while
reading, even when Content-Length is absent. Protect the BFF and backend ingress, not just the UI.

**Alternatives considered:** Direct signed uploads require quarantine/finalization and more complex
content verification. Bucket folders are object prefixes; no physical folder or new bucket is
created. Do not send private images through a shared Next.js image-optimization cache.

Sources: [FastAPI file uploads](https://fastapi.tiangolo.com/tutorial/request-files/),
[Pillow Image](https://pillow.readthedocs.io/en/stable/reference/Image.html).

## Upload consistency and cleanup

**Decision:** Persist owner/idempotency key/request fingerprint before upload, use one deterministic
object name, and upload with `if_generation_match=0`. On uncertain success, compare stored digest,
size, project ID, and object generation before reuse. After verification, attach the object and
mark the project draft in one database transaction. Recheck session and ownership at finalization.
Cleanup takes an exclusive state transition with a five-minute reclaimable lease before deleting
a generation-specific object. Persist the generation before deletion; missing generations count as
success. Lease-token CAS fences stale database updates. Restart after delete/before commit repeats
the same delete safely and commits terminal states; never delete a replacement generation.

**Rationale:** PostgreSQL and GCS do not share a transaction. A state machine plus conditional object
operations prevents duplicates and overwrite races. Database attachment, not object existence,
defines successful creation. Use object generation preconditions for safe cleanup.

**Alternatives considered:** Blind upload retries can overwrite objects. Bucket age-based lifecycle
rules cannot distinguish abandoned uploads from valid references. Run the cleanup worker every
five minutes, expire incomplete attempts after one hour, and alert if cleanup age approaches 24h.

Sources: [GCS preconditions](https://docs.cloud.google.com/storage/docs/request-preconditions),
[Public access prevention](https://docs.cloud.google.com/storage/docs/public-access-prevention).

## Frontend, deployment, and boundaries

**Decision:** Material UI, React Hook Form/Zod form modules, TanStack Query service-backed hooks,
no Zustand until shared UI state requires it. Use local form File values, revoke local preview
URLs, clear form/query state on logout/account switch, and revalidate on browser history restore.
Use Node runtime for auth/BFF uploads and a long-running FastAPI service. Workers share application
use cases but are separate processes. Server-only configuration is read from root `.env` by Python;
Next.js uses `ui/.env`. Only backend holds `DATABASE_URL` and `GCS_BUCKET_NAME`.

**Rationale:** Aligns with constitution v2.0.0; no serverless upload payload constraint is assumed.
No need for SSE, static frontend serving from FastAPI, or video jobs in this feature. Poll attempt
status only during in-progress uploads, exposing byte transfer and server-processing as distinct
phases. The project can be a draft without any generated video, but not without its reference.

**Alternatives considered:** Moving the app into a new monorepo or migrating the production agents
would expand scope without helping authentication. Keep the existing CLI and agent code unchanged.

## Resolution status

All architecture choices are resolved. Exact new dependency patch releases must be locked and
compatibility-tested during implementation; live OAuth, mail, and GCS access are deployment
prerequisites, not unresolved product questions. No live provider action was performed by planning.

## NextAuth version decision

**Decision:** Pin `next-auth` to 4.24.15. Use its App Router handler initialization and `getToken`
server-only helper, with `getServerSession` only for whitelisted public session data. Do not mix
v5 `auth()` examples into this v4 implementation.

**Rationale:** The tagged package declares compatibility with Next.js 16 and React 19 and the
release is marked stable. A compatibility integration test is still required before deployment;
peer ranges do not prove the custom backend session integration works.

**Alternatives considered:** v5 prerelease is unnecessary for these requirements. Overriding
JWT encode/decode to pretend credentials support database strategy is rejected.

Sources: [Tagged package manifest](https://raw.githubusercontent.com/nextauthjs/next-auth/next-auth@4.24.15/packages/next-auth/package.json),
[Release](https://github.com/nextauthjs/next-auth/releases/tag/next-auth%404.24.15),
[App Router initialization](https://next-auth.js.org/configuration/initialization),
[JWT helper](https://next-auth.js.org/configuration/options#jwt-helper),
[Google verified email](https://next-auth.js.org/providers/google).

Logout revokes the backend first and clears the cookie second. A signOut event is only defense
in depth, not the sole guarantee that failed revocation is visible to the user.
Source: [Events](https://next-auth.js.org/configuration/events).
