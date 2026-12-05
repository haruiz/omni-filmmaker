# HTTP and Authentication Contracts

Design contract, not existing endpoints. JSON field names use snake_case. UTC timestamps are ISO
8601. UUID values are strings. Reject extra identity/storage fields rather than silently trusting
them. Public errors: `{error: {code, message, fields?, request_id}}`; never include stack traces,
password hashes, provider tokens, backend session tokens, or challenge values in diagnostics.

## Trust boundaries and sessions

Browser -> same-origin Next.js `/api/*` -> private FastAPI `/v1/*`. Backend is not directly exposed
to the internet; all BFF/backend traffic uses TLS outside localhost plus `X-Service-Token` from
`INTERNAL_API_SECRET`, checked with constant-time comparison. Strip incoming browser identity,
service, and Authorization headers. BFF constructs the backend Authorization bearer from
server-only `getToken(req)` decoding of the NextAuth encrypted cookie. Server Components use an
adapter around the same supported cookie helper, including chunked cookies; do not hand-roll JWT
cryptography. Backend hashes bearer and validates active Session on every protected operation.

NextAuth 4.24.15 uses explicit JWT strategy, Node runtime, `NEXTAUTH_SECRET`, and `NEXTAUTH_URL`.
Use the v4 GET/POST route handler exports, not v5 `auth()` APIs. JWT retains `backend_token` and
`backend_expires_at` only server-side. Public session callback returns `{user:{id,email,name},expires}`
only after backend validation. Never accept client-triggered JWT updates to identity or expiry.
Cookie is HttpOnly, Secure in production, SameSite=Lax; backend absolute seven-day expiry wins
regardless of cookie rotation. No client localStorage/sessionStorage token persistence.

### NextAuth-owned routes

`/api/auth/[...nextauth]` handles library sign-in, CSRF, providers, session, and OAuth callbacks.
Google callback: `/api/auth/callback/google`; GitHub: `/api/auth/callback/github`.
Credentials sign-in calls the service from `authorize`; OAuth exchanges identity only in initial
server-side JWT callback after provider validation. Google must supply verified email for new
accounts. GitHub uses authenticated `/user/emails` with `user:email`, selecting verified primary
then deterministic verified fallback; retain no provider access token after resolution. New
provider accounts without verified email fail; existing subjects resolve without email relinking.
Keep dangerous email auto-linking disabled and enforce collision policy in the backend itself.

Custom BFF mutations validate exact configured Origin and a session-bound double-submit CSRF
token (anonymous pre-auth token for account forms); reject absent/invalid protection with 403.
NextAuth endpoints use their built-in protections. CSRF checks happen before streaming bodies.
All private responses/pages use `Cache-Control: private, no-store`; no static caching of sessions,
project responses, or previews. Except for the idempotent revocation operation below, return 401 for missing/expired/revoked credentials; 404 for unknown
or non-owned resource IDs. Redirect only to validated same-origin relative URLs after ownership.

## Account operations

| BFF method/path | Backend method/path | Request | Result |
|---|---|---|---|
| POST /api/account/register | POST /v1/account/register | email, password | 202 generic acknowledgment; 422 malformed fields |
| POST /api/account/verification/resend | POST /v1/account/verification/resend | email | 202 generic acknowledgment |
| POST /api/account/verify | POST /v1/account/verify | token | 204 consumed; 400 invalid/expired/used |
| POST /api/account/password/forgot | POST /v1/account/password/forgot | email | 202 generic acknowledgment |
| POST /api/account/password/reset | POST /v1/account/password/reset | token, password | 204 consumed/revoked; 400 invalid token; 422 policy |
| GET /api/me | GET /v1/me | session | 200 user projection or 401 |
| POST /api/session/revoke | POST /v1/session/revoke | session | 204 revoked or already invalid; 503 cannot confirm |

429 includes Retry-After and a generic message regardless of account existence. Known vs unknown
registration/recovery never differs in public success shape. Tokens arrive in email links to a
confirmation page; GET never consumes them. Use no-referrer on challenge pages, no third-party
scripts there, and redact token-bearing URLs at ingress. The mail worker completes delivery.

Revocation is a service-authenticated operation, separate from the active-session dependency.
It hashes a supplied bearer and revokes the matching session if present; expired, revoked, unknown,
or absent session tokens return 204 without exposing existence. Invalid service authentication
still returns 401, and database failures return 503. The BFF requires Origin/CSRF protection
(including anonymous protection if the cookie expired), decodes any available cookie server-side,
and never accepts a browser-supplied bearer. GET /v1/me still requires an active session.

Logout flow: POST revoke, await success, then invoke NextAuth signOut to clear cookie and clear
client query/form/preview state. On backend failure show retry and do not claim completed server
logout. Also wire awaited NextAuth signOut event to revoke as defense in depth for direct library
signout. Already invalid credentials count as revoked. Browser history restore and cross-tab logout
trigger session revalidation and immediately conceal previous private content.

### Private identity exchange (never proxied as a public generic route)

- `POST /internal/auth/credentials`: `{email,password,source_id}` -> 200
  `{user:{id,email,name},session_token,expires_at}` after verified credential checks, or generic
  401/429. Called only by NextAuth server with service authentication.
- `POST /internal/auth/provider`: `{provider,subject,email,email_verified,name}` -> same success
  response; 409 sign_in_method_conflict; 403 verified_email_required. Only verified NextAuth
  callbacks may invoke this. Source values are not copied from browser form/session updates.
- These handlers resolve/create user and issue one opaque session transactionally. Authentication
  failure never creates a session. Limit provider values to google/github. Service secret alone
  is not proof of an end user's identity outside this trusted callback exchange.

## Project operations

| BFF method/path | Backend method/path | Result |
|---|---|---|
| POST /api/project-attempts | POST /v1/project-attempts | 201 reserved; 200 replay; 409 key/payload conflict |
| GET /api/project-attempts/{id} | GET /v1/project-attempts/{id} | 200 owner-only attempt state; 404 otherwise |
| PUT /api/project-attempts/{id}/reference | PUT /v1/project-attempts/{id}/reference | 201 draft finalized; 200 completed replay; 202 active processing |
| GET /api/projects | GET /v1/projects | 200 paged draft projects, newest first |
| GET /api/projects/{id} | GET /v1/projects/{id} | 200 draft Project; 404 nonowned/missing/incomplete |
| GET /api/projects/{id}/reference | GET /v1/projects/{id}/reference | 200 private image bytes; 503 image_unavailable |

Reservation requires `Idempotency-Key: <client UUID>` scoped by owner. Body:
`{title,description,duration_seconds,language,video_type,image:{filename,size_bytes,sha256}}`.
`duration_seconds` is a decimal string; retain it exactly in numeric value without rounding.
Return `{attempt_id,project_id,state,expires_at,upload_path}`. Output path is derived, not accepted
as input. State is pending_upload/uploading/retryable_failure/completed/cleaning/expired.
A completed attempt also includes `project`. Expired replay returns 410 and never allocates a new
ID; a new deliberate action needs a new key. Same key/changed fields or image digest returns 409.

Upload is multipart with exactly one `file`. Enforce 20 MiB actual file bytes, one file, bounded
multipart overhead, 22 MiB ingress envelope, 10-minute upload deadline, and server processing limits.
Do not rely on declared size or Content-Type. File checksum must match reservation (409 on mismatch).
Validate before cloud write; 413 oversized, 415 unsupported type, 422 empty/corrupt/animated,
503 storage/validation-worker unavailable. Enforce width × height <= 40,000,000 pixels;
excess returns 422 image_dimensions_exceeded on field image. Limit each isolated validation worker
to 512 MiB (536,870,912 bytes) and 10 seconds wall time from worker start through decode;
resource-budget exhaustion returns 422 image_validation_limit on field image with guidance to
choose a smaller image. Worker startup/capacity failures return retryable 503 validation_unavailable.
No rejected image is written to GCS. Same pending request can retry after transport failure.
An active lease returns 202 + Retry-After; client polls status. A completed attempt replay never
uploads again. The original file may need reselection after page reload; verify checksum to resume.

Project response:
`{id,title,description,duration_seconds,language,video_type,status:"draft",output_uri,created_at,
reference_image:{id,filename,content_type,size_bytes,preview_path}}`.
Only the owner sees this data. No raw GCS credentials or arbitrary object retrieval routes.
List accepts `limit` 1–100 (default 20) and opaque cursor over `(created_at,id)`; response
`{items:[Project],next_cursor:null|string}`. Errors distinguish retryable infrastructure failures
from validation but keep nonexistent/nonowned resources identical. Read previews using stored
bucket/key/generation, not request paths; Content-Type from validated format and nosniff header.

## Observability

Emit request_id, route, actor UUID, project/attempt UUID, state transition, duration, and sanitized
error code. Never log passwords, cookies, session/challenge/provider tokens, images, or full email
addresses. Track upload failure rate, orphan age, outbox age, and latency; alert before the 24-hour
cleanup deadline. Expired sessions are checked again at finalization even after a successful write.
