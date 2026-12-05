# Production HTTP Contract

Planned contract. Existing project creation and authentication paths remain unchanged.

## Trust and errors

Browser calls same-origin `/api/...` Next.js routes; they proxy explicitly constructed `/v1/...` FastAPI paths. Every backend route requires existing service authentication and current owner bearer validation. Resolve project/attempt/asset ownership before reading media or dispatching work. Missing/foreign resources return indistinguishable 404. No client-supplied owner, cloud key, agent name, runtime URL, or creative snapshot is accepted.

Unsafe browser methods require existing CSRF validation. Pydantic request/response contracts reject extra input fields; browser forms independently use Zod. Error envelope remains `{error:{code,message,fields?}}`. Responses are `Cache-Control: private, no-store` and do not expose provider payloads, internal session credentials or local paths.

Common statuses: 401 unauthenticated/revoked; 404 unavailable resource; 409 invalid state/stale revision/idempotency conflict; 422 invalid input; 503 service unavailable; 429 with Retry-After for enforced admission limits.

## Endpoints

Browser prefix `/api`; backend prefix `/v1`; suffixes below are identical.

| Method and suffix | Request | Response |
| --- | --- | --- |
| POST `/projects/{project_id}/productions` | `Idempotency-Key` UUID; empty object | 202 accepted attempt; 200 replay/existing active attempt; 409 if already Ready or an unresolved predecessor blocks creation |
| GET `/projects/{project_id}/production` | none | 200 current ProductionSummary; `status:not_started, attempt_id:null` when absent |
| GET `/projects/{project_id}/productions/{attempt_id}` | none | 200 ProductionDetail |
| GET `/projects/{project_id}/productions/{attempt_id}/review` | none | 200 current immutable ScreenplayReview, or 409 no pending review |
| POST `/projects/{project_id}/productions/{attempt_id}/review` | Idempotency-Key; `{review_id,version,decision:"approve"}` or `{review_id,version,decision:"revise",feedback}` | 202 accepted command; 200 identical replay; 409 stale/conflicting review |
| POST `/projects/{project_id}/productions/{attempt_id}/retry` | Idempotency-Key; empty object | 202 new successor; 200 repeated request/existing successor; 409 unsafe or invalid retry |
| GET `/projects/{project_id}/productions/{attempt_id}/timeline` | none | 200 TimelineManifest only for Ready; 409 otherwise |
| GET/HEAD `/projects/{project_id}/productions/{attempt_id}/assets/{asset_id}` | optional single Range and If-Range | owner-authorized media, 200/206/416; metadata-only HEAD |

Review feedback is trimmed and 1–2,000 characters for revise, forbidden for approve. UUIDs and positive version integers are validated. Review decision acceptance and job insertion are one transaction; an accepted response means durably queued, not that runtime resumption completed.

Idempotency scope is `(owner, operation, project, key)` with canonical request digest. A reused key with changed payload returns 409. Persist its response/attempt link for the project's lifetime. Concurrent distinct start keys still converge on the unique active attempt. Retry locks the predecessor and project; a failed predecessor has at most one successor. Never automatically retry generation-start HTTP calls with a new key after an ambiguous network result.

## Response shapes

`ProductionSummary`: attempt_id nullable; status `not_started|queued|processing|needs_approval|ready|failed`; stage nullable; version integer; completed_chunks integer; total_chunks nullable; created_at and updated_at required non-null UTC for an existing attempt; retry_allowed boolean; outcome_unresolved boolean; reconciliation_status `none|pending|resolved`; reconciliation_checked_at nullable UTC; safe error `{code,message,stage,chunk_id?}` nullable; review_id nullable; timeline_path nullable. Timeline paths only exist when Ready. Processing progress counts only verified uploaded chunks; total becomes known after storyboard validation.

`ProductionDetail`: summary plus project_id, predecessor_id nullable, started_at/finished_at nullable UTC (created_at/updated_at remain required non-null), current review version, known per-chunk statuses, and `fallbacks:[]` of `{id,chunk_id,chunk_sequence,original_generation_path,fallback_generation_path,reason_code,reason,created_at}`. Fallback reasons are sanitized plain text; path values identify generation strategies, never internal file paths. Do not return raw execution journals to browsers.

For `status:not_started`, use a separate discriminated summary variant: attempt_id null, counts zero/unknown, retry_allowed=false, outcome_unresolved=false, reconciliation_status=none, and attempt timestamps absent. Never represent an existing attempt with null created_at or updated_at. Required fields are required in SQLAlchemy, Pydantic response schemas, TypeScript DTOs and Zod parsers. started_at stays null until execution starts; finished_at is non-null exactly for Ready/Failed. Reconciliation changes version/updated_at and eligibility while preserving finished_at.

Unresolved example: `status:"failed", outcome_unresolved:true, reconciliation_status:"pending", retry_allowed:false`. Resolved example: `status:"failed", outcome_unresolved:false, reconciliation_status:"resolved", retry_allowed:true`. Both creation and retry return 409 `production_outcome_unresolved` while the exclusion guard remains. Status GET and manual refresh are read-only: they never trigger provider calls, retry, or clear the guard. Raw reconciliation evidence, job leases, and execution credentials stay internal.

`ScreenplayReview`: id, attempt_id, version, screenplay text, creative summary (exact duration string/language/video type), created_at, decision nullable. Escape screenplay text in UI; do not render arbitrary agent HTML.

`TimelineManifest`: project_id, attempt_id, version, movie `{asset_id,media_path,duration_seconds}`, chunks ordered by sequence each `{id,sequence,label,planned_duration_seconds,actual_duration_seconds,start_seconds,end_seconds,media_path}`. All seconds are exact decimal strings; conversion to floating point occurs only at the browser playback boundary. The final endpoint equals verified movie duration within one output frame.

Existing ProjectView and ProjectPage items gain a `production: ProductionSummary` field while retaining their current project upload `status:"draft"`. Production state is separate: changing the existing ProjectRecord.state would make current repository filters hide projects. Fetch latest summaries with a bounded join/query, not N+1 queries.

## Media delivery

- Validate owner/project/attempt/asset relation and completed artifact record before opening storage. Use generation-pinned immutable objects and allowlisted server-selected content types.
- Advertise `Accept-Ranges: bytes`, exact `Content-Length`, `Content-Type: video/mp4`, opaque version ETag, `X-Content-Type-Options: nosniff`, private/no-store.
- Support `bytes=start-end`, `bytes=start-`, and suffix ranges. A valid satisfiable range returns 206 with `Content-Range: bytes start-end/size`; no range or mismatched If-Range returns the full 200 representation.
- An unsatisfiable single range returns 416 with `Content-Range: bytes */size`. Malformed ranges return 400. Multiple ranges are ignored and return full 200, explicitly avoiding multipart implementation in v1. HEAD returns the full representation headers without a body and ignores Range.
- Support strong ETag If-Range; date/unsupported validators are treated as mismatch. ETags contain no credentials or bucket paths.
- Read fixed 1 MiB pieces with bounded concurrency; never read the entire video into RAM. Offload synchronous GCS reads; close readers and cancel upstream work on disconnect. No DB session remains open during media streaming.
- Next.js proxy forwards only Range/If-Range request headers and the above response headers, preserves 206/416 and HEAD, and relays the body without buffering. It must not reuse proxyPreview, which drops range headers, or the default 30-second request lifetime unmodified. Use a 15-second header timeout and 30-second idle-read deadline, aborted on browser disconnect, rather than a fixed total movie duration timeout.
- Authorization is checked on every request. Logout also clears the mounted player; already delivered bytes cannot be revoked retroactively.

## Verification contract

Test concurrent starts/retries, stale review, invalid feedback, project list visibility, cross-owner routes, revoked sessions, range boundaries/suffix/If-Range/HEAD, no-store headers, midstream cancellation and bounded memory using fixture media. These routes never expose the ADK API server to browsers.
