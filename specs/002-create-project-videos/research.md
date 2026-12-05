# Phase 0 Research: Project Video Production

Research date: 2026-09-09. Read-only source inspection and official documentation; no provider generation, cloud write, or integration test was performed. Decisions below resolve design unknowns; implementation validation remains required.

## 1. Durable execution and runtime interaction

**Decision:** Use an application PostgreSQL job queue and worker that calls a private ADK API server; pin/test installed google-adk 2.3.0. Persist runtime sessions/events and application attempt state separately. Browser status uses application queries.

**Rationale:** Installed ADK `cli/api_server.py` supports `/run_sse` with invocationId and Workflow interrupt function responses, but request lifetime owns execution. Event persistence enables replay, not a durable application job queue. The current CLI defaults to in-memory sessions. A durable worker avoids dependence on the user's open tab.

**Alternatives considered:** Direct browser SSE couples user navigation to execution and exposes runtime internals; FastAPI BackgroundTasks alone does not survive process loss; replacing the required agent with a new pipeline duplicates production behavior. A broker is unnecessary initially because transactional job rows supply durable enqueue/claim.

**Evidence:** `src/omni_filmmaker/cli.py`, `agents/production_workflow/agent.py`, installed ADK `cli/api_server.py` and `cli/utils/service_factory.py`; [ADK API Server guide](https://adk.dev/runtime/api-server/). Exact invocation/resume contract is in contracts/production-runtime.md.

## 2. Approval and revision

**Decision:** Preserve explicit version-bound screenplay approval and bridge the current two-interrupt revision flow server-side.

**Rationale:** Constitution I and `screenwriter_workflow/agent.py` require approval. Installed Workflow RequestInput emits `adk_request_input`; its response requires the matching interrupt and invocation. Revision sends no first, then feedback to the next interrupt. A single UI revision form can persist this command and deliver both turns safely.

**Alternatives considered:** Automatically answering yes would violate user-controlled screenplay approval; using plain yes as a new prompt would lose the correct continuation identity; exposing the generic ADK chat UI would make project ownership and action status inconsistent.

## 3. Concurrency, retries, and uncertain side effects

**Decision:** One active attempt per project enforced with transaction locks and a partial unique index; durable command idempotency; SKIP LOCKED jobs with leases/fences and a provider checkpoint journal.

**Rationale:** Application retries can race between tabs or workers. A lease alone cannot prevent a stale worker's accepted provider request. An uncertain submission must block retry until reconciled rather than duplicate paid work. Existing mail outbox provides a short-transaction lease precedent, not a reusable production engine.

**Alternatives considered:** UI-only disabled buttons do not prevent duplicate requests; distributed locks without transactional attempt records lose context; automatic whole-tool replay risks repeated provider calls.

**Evidence:** `infrastructure/mail/outbox.py`, `infrastructure/persistence/database.py`, `agents/cinematography/tools.py`.

## 4. Project lifecycle and storage isolation

**Decision:** Keep project reference-upload state unchanged, add a distinct production lifecycle, isolate each attempt's local workspace, and use create-only generation-pinned GCS objects below the existing project prefix.

**Rationale:** Current project repository filters state=draft; replacing it with processing would hide the project. Current cinematography ignores output_dir and writes shared `output_videos`; concat scans chunk filenames. This is unsafe for concurrent/retried projects. A persisted ordered inventory and per-attempt paths prevent cross-project overwrite and accidental mixing.

**Alternatives considered:** A new bucket/folder outside the project violates the requested grouping; default ADK artifact paths are not guaranteed to match the project prefix; title-derived folders collide; relying on temporary local output is not durable completion.

**Evidence:** `infrastructure/persistence/models/projects.py`, `repositories/projects.py`, `infrastructure/artifacts/gcs.py`, `agents/cinematography/tools.py`, `agents/production_tools.py`.

## 5. Private playback and timeline

**Decision:** One HTML video element switches between an individual segment and the verified assembled movie. Serve immutable media through owner-authorized same-origin range-capable routes. Use actual manifest durations for timeline offsets.

**Rationale:** The assembled source avoids audible gaps and repeated network source changes for Play all; chunk sources support independent review. Byte ranges enable seeking without loading a full video. Existing image proxy buffers/drops needed metadata and cannot be reused unchanged.

**Alternatives considered:** A full editor SDK introduces unrequested editing scope; stitching in the browser requires more codec/buffering work; public or signed cloud URLs weaken per-request ownership/revocation behavior.

**Evidence:** `ui/lib/http/uploads.ts`, `ui/lib/http/server.ts`; [MDN HTTP range requests](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Range_requests), [media buffering and seeking](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Audio_and_video_delivery/buffering_seeking_time_ranges).

## 6. Status updates and form ownership

**Decision:** Poll visible summaries with active attempts or pending reconciliation (including failed attempts) every two seconds via TanStack Query, mark stale status after six seconds, and refresh on reconnect. Keep review validation in Zod/RHF and playback in a dedicated local hook.

**Rationale:** This meets the specification's five-second update target without introducing a browser event stream. Existing project queries and SessionBoundary already own caching/identity. Separate playback state avoids persisting transient position as production data.

**Alternatives considered:** Browser SSE adds reconnect/token/event replay complexity without a tighter latency requirement; component fetch loops duplicate query logic; global form/playback stores add unnecessary state ownership.

**Evidence:** `ui/features/projects/queries/projects.ts`, `ui/lib/auth/use-session-boundary.ts`; [TanStack Query polling](https://tanstack.com/query/latest/docs/framework/react/guides/polling).

## 7. Validation and delivery boundary

**Decision:** Run a runtime compatibility fixture first, followed by domain/job tests, PostgreSQL concurrency tests, real local media validation, authenticated browser fixture playback, then opt-in live provider validation.

**Rationale:** No source inspection can prove actual provider output quality, durable replay after process loss, or browser codec behavior. The spec's one-frame duration criterion requires rational timing and real media checks, not a successful subprocess exit alone.

**Alternatives considered:** Paid generation in routine tests is nondeterministic and unnecessary; mock-only completion claims are insufficient. Plan creates no executable feature code and no tests are claimed as run.

## 8. Persistent ADK sessions without application migrations

**Decision:** Use a fresh isolated ADK session database with a SQLAlchemy async PostgreSQL URI and pinned ADK 2.3.0. Its third-party session metadata remains separate from application ORM metadata.

**Rationale:** Inspected `sessions/database_session_service.py` initializes with metadata.create_all and idempotent index creation. Its schema check warns about old versions but does not invoke migrations. Use fresh runtime tables; do not run `adk migrate session` or introduce application Alembic revisions. This satisfies the disposable-schema constitution without a custom session service.

**Alternatives considered:** Shared application/runtime schema complicates ownership and reset lifecycle; custom session persistence is unnecessary for the supported version; in-memory sessions lose paused approval on restart.

**Evidence:** Installed `sessions/database_session_service.py`, `sessions/migration/_schema_check_utils.py`, and `adk api_server --help`. Explicit `--session_service_uri`, `--host`, `--port`, `--no-reload` are supported. Use existing psycopg async-capable PostgreSQL driver; validate initialization and event replay in the first runtime fixture. Application final artifacts use the project-aware GCS port rather than the default ADK bucket layout.

## 9. Trusted runtime context and atomic execution fencing

**Decision:** Wrap ADK's FastAPI app in a private pure-ASGI boundary. Authenticate with a dedicated worker token; an opaque dispatch header resolves immutable persisted attempt/job/lease/body identity. Carry this context through the complete streaming lifetime and validate it in tools and guarded persistence operations, as specified in the runtime contract.

**Rationale:** ADK run request fields and session state are not an application authorization protocol. Installed 2.3.0 exposes get_fast_api_app and performs Runner execution inside the SSE generator, requiring streaming-lifetime context rather than request-only cleanup. A persisted dispatch permits duplicate rejection and initial invocation binding; tools must compare actual invocation identity. Atomic lease checks prevent stale writes but cannot cancel remote accepted work.

**Alternatives considered:** Prompt IDs and model arguments are untrusted; session state may be mutated and reused on resume; a dispatch header alone is not authentication; BaseHTTPMiddleware context lifetime is unsuitable here; a new lease cannot make the previous invocation safe to replay.

**Evidence:** Installed ADK `cli/fast_api.py` get_fast_api_app; `cli/api_server.py` RunAgentRequest and run_agent_sse (Runner inside StreamingResponse); `agents/readonly_context.py` invocation_id; `agents/context.py` session. Official [API server reference](https://adk.dev/runtime/api-server/) describes the standard endpoints; the trusted dispatch wrapper is this project's design, not a claimed stock ADK capability. Source inspection only; runtime compatibility remains an implementation gate.

## 10. Unresolved outcomes, provenance, polling and time constraints

**Decision:** Keep failed attempts terminal while separate reconciliation remains pending. Persist evidence for all possible submissions and runtime dispatch exclusion before enabling explicit retry. Use bounded ongoing read checks (30-second cadence, 20-second pass deadline), two-second visible status polling through resolution, and six-second fetch-staleness feedback. Store fallback strategy/reason/chunk records before fallback dispatch, return them in production results, and disclose them from persisted detail data. Require created_at/updated_at; assign started_at only on execution and finished_at only on terminal transition.

**Rationale:** A timeout cannot prove paid generation stopped. Pending reconciliation can outlive execution failure and must remain visible without enabling duplicates. A final manifest alone loses provenance when later assembly fails. Required creation/update times and immutable terminal times remove conflicting nullability and preserve audit history.

**Alternatives considered:** Forced retry at a deadline risks duplicates; stopping polling on all failed states hides resolution; browser-only fallback notices disappear on reload; assigning start at lease acquisition invents execution; rewriting finished_at during reconciliation misrepresents duration. Unknown evidence may remain unresolved indefinitely; operator diagnostics do not override safety.

**Evidence:** Spec FR-020–FR-024 and constitution II–V; existing runtime/checkpoint design. Scheduling bounds are design defaults, not measured performance or live-provider guarantees.
