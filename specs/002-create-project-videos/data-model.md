# Production Data Model

Planned application-owned SQLAlchemy 2.x typed mappings in PostgreSQL. Domain values remain ORM-independent. Extend metadata initialization imports; do not create Alembic revisions or alter live tables automatically. Development schema changes require an explicitly selected disposable database recreation outside this planning command.

## Existing project and reference

Keep ProjectRecord.state as the existing reference-upload lifecycle (`draft` once confirmed). Add nullable latest_production_attempt_id, constrained to an attempt of that project; production lifecycle is separate. Reference snapshot pins its existing object generation, digest, media type and identity. Never use a user-provided path or title to choose storage.

## ProductionAttempt

- UUID id, project_id FK, owner_id FK, predecessor_id nullable unique FK.
- snapshot title/description/language/video_type; duration_text (exact saved decimal string), reference_image_id, reference object key/generation/digest; snapshot_digest.
- status queued/processing/needs_approval/ready/failed; stage preparing/screenplay/storyboard/generating/saving/assembling/validating/reconciling nullable.
- version monotonically increasing integer; created_at and updated_at required non-null UTC timestamps; started_at and finished_at nullable UTC timestamps. Creation assigns both required times; runtime execution acknowledgement assigns started_at once (lease acquisition does not). First Ready/Failed transition assigns finished_at once, including unresolved failure. Review waiting and queued resume retain the original started_at; neither sets finished_at. Failure before execution leaves started_at null. Check constraints: updated_at >= created_at; started_at null or >= created_at; finished_at null or >= created_at and >= started_at when present; terminal status iff finished_at is non-null. Reconciliation increments version/updated_at without rewriting started_at/finished_at.
- completed_chunks default 0, total_chunks nullable; reject negative counts and completed > total.
- safe failure_code/message/stage/chunk_id nullable; retry_allowed default false until safe termination is established. outcome_unresolved boolean default false; reconciliation_status none/pending/resolved; reconciliation_checked_at, reconciliation_next_check_at, reconciliation_resolved_at nullable UTC. Unresolved implies reconciliation pending and retry_allowed=false; pending is permitted during processing/reconciling and failed. Retry requires failed, resolved, outcome_unresolved=false, and complete safety evidence.
- runtime_session_id (derived from attempt UUID), invocation_id nullable, last_event_id nullable; internal only.
- Partial unique index on project_id where status is queued, processing or needs_approval. Row lock on project serializes starts/latest pointer assignment; unique index is the final concurrency guard.

Snapshot immutable after creation. Input/reference changes require a different attempt; failed retry copies predecessor snapshot. Successful regeneration is not exposed. UUID ownership relationships are checked by application use cases in addition to FK constraints.

## ScreenplayRevision

UUID id, attempt_id FK, version positive, screenplay text, screenplay_digest, snapshot_digest, created_at; decision pending/approved/revise; decision_owner_id and decision_at nullable; feedback nullable, trimmed 1–2,000 characters when revise. Unique (attempt_id,version), at most one pending revision per attempt. Retain immutable screenplay text; decision transition uses compare-and-set on pending and current attempt version. Resumption creates no automatic approval. Retry may copy an already approved revision only with identical screenplay and input digests.

## ProductionJob

UUID id, attempt_id FK, kind start/resume/reconcile; command_key unique; payload containing only internal validated identifiers; status queued/leased/waiting/done/failed; available_at; lease_owner, lease_token UUID, fence integer, lease_expires_at, heartbeat_at nullable; execution_count; safe last error. A partial unique constraint prevents two runnable/leased jobs executing the same attempt. Creation/review acceptance and job insertion commit together. The jobs table is the durable queue; no additional message broker or nontransactional enqueue is required.

Claim with SKIP LOCKED in a short transaction. Heartbeats and guarded commits use fresh async sessions. A paused review releases its execution lease; it is not timed out for user inactivity.

## RuntimeDispatch

UUID id, attempt_id/job_id FKs of the same attempt, immutable lease_owner/lease_token/fence, app_name, owner_id, runtime_session_id, expected_invocation_id nullable only before first invocation binding, request_digest, state prepared/started/closed/uncertain, created_at/updated_at required UTC. Runtime middleware claims prepared -> started once under current job lease checks; replay never re-executes. Actual initial invocation is compare-and-set once before any side effect and must agree with the attempt; resume uses that same recorded invocation. Lease generation stays immutable even on takeover. Checkpoints retain dispatch_id and job_id with fence so another job's coincidentally equal fence cannot authorize writes. A reconciliation job uses separate authority and append-only evidence.

## ProductionCommand

UUID id; owner_id/project_id/attempt_id; operation; idempotency_key; request_digest; response status and identifier; created_at. Unique (owner_id,project_id,operation,idempotency_key). Store acceptance before dispatch. Resume delivery records pending interrupt ID and screenplay version so replay after a crash can be reconciled instead of repeated blindly.

## ProductionCheckpoint

UUID id, attempt_id, operation key (stage/chunk/operation), state prepared/submitted/observed/completed/uncertain; provider_operation_id nullable, runtime event/interrupt ID nullable, fencing generation, request_digest, artifact metadata nullable, timestamps. Unique (attempt_id,operation_key). Journal intent before external side effects; record returned provider identity immediately. A crash between remote acceptance and identity persistence is uncertain, never automatically retried.

## ReconciliationEvidence

Append-only UUID id, attempt_id FK, check_id UUID, source_kind runtime/provider/checkpoint/artifact, source_identifier (internal), observed_outcome, observed_at required UTC, operation_key nullable, safe detail and evidence digest. No credentials or raw provider payloads in browser responses. A check groups observations covering every prepared/submitted/uncertain operation, including submission gaps, and the old execution's inability to dispatch further work. Evidence of absent events or absent objects is not proof of non-submission. Only the reconcile use case can resolve the exclusion guard, under project/attempt locks and its current reconciliation-job lease; it does not mutate production checkpoints under the old execution identity.

## ProductionFallback

UUID id, attempt_id FK, chunk_id FK of the same attempt, checkpoint_id FK, ordinal positive, original_generation_path, fallback_generation_path, reason_code, safe reason, created_at required UTC. Paths are controlled generation-strategy identifiers (for example extension -> reference-image generation), not filesystem locations. Unique (checkpoint_id,ordinal) deduplicates replay and permits multiple fallbacks per chunk. Require non-empty path/reason fields and same-attempt relationships. Persist the event before fallback submission, return its identity in tool results, retain it through later failure, and include it in the final manifest. Project details read these rows even when no final manifest exists. Never silently switch paths if provenance cannot be persisted.

## ProductionChunk

UUID id, attempt_id FK, sequence positive, planned_duration_text, actual_duration_text nullable, status planned/generating/saving/ready/failed; asset_id nullable, error nullable. Unique (attempt_id,sequence). Validated storyboard creates ordered rows before generation. Only verified uploaded segment artifacts become ready. Cumulative extension movies must be trimmed to their new segment before recording.

## ProductionAsset

UUID id, attempt_id FK, chunk_id nullable FK, kind chunk/movie/manifest, bucket, object_key, object_generation, sha256, size_bytes, content_type, actual_duration_text nullable, frame_rate_numerator/denominator nullable, video/audio stream metadata, verified_at. Unique object_key+generation and one finalized movie per attempt. Movie Ready requires expected streams, successful decoding and duration within one output frame; do not compare binary floats for acceptance.

Keys: `<existing-project-prefix>productions/<attempt-uuid>/chunks/<chunk-uuid>.mp4`, `movie.mp4`, `manifest.json`. Original reference stays untouched. Upload with create-only preconditions; attach metadata only after verification. If upload succeeds but DB commit fails, reconcile using exact known key/digest/generation; never scan a shared local directory to infer successful files.

## State transitions and recovery

| From | Event | To |
| --- | --- | --- |
| none | valid start transaction | queued |
| queued | worker claims and runtime begins | processing/preparing |
| processing/screenplay | saved approval interrupt and revision | needs_approval |
| needs_approval | accepted current approve/revise command | queued (resume command) |
| queued | resume delivers decision | processing (screenplay for revision; storyboard for approved version) |
| processing | verified complete chunks + assembled movie | ready |
| queued/processing/needs_approval | definite terminal failure with complete safety evidence | failed, reconciliation_status=resolved, retry_allowed=true |
| queued/processing | uncertain remote execution | processing/reconciling, then failed with outcome_unresolved=true, reconciliation_status=pending, retry_allowed=false at recovery deadline |
| failed, retry_allowed=true | explicit retry | new queued successor; predecessor remains failed |

Ready/failed attempts never regress due to delayed events. Each state write is guarded by attempt version and lease fence. A failed uncertain attempt retains a durable exclusion guard in its checkpoint: even though the active-state index no longer covers it, start/retry use cases must refuse new work while unresolved remote submission exists. Late results may be recorded as orphan diagnostics but cannot overwrite terminal attempt state; only reconciliation proving old execution cannot dispatch further work AND all possibly submitted provider operations terminal or conclusively never submitted enables retry. Missing operation identifiers keep the exclusion guard in place. The pending failed attempt is polled in the UI; successful reconciliation preserves failed status and finished_at while updating reconciliation fields, version and updated_at. Provider uncertainty is not a promise of exactly-once external execution.

For a failed attempt, reconciliation pending -> resolved clears outcome_unresolved and enables retry only in the guarded evidence transaction. A failed attempt never transitions to Ready. New creation also checks unresolved attempts under the project lock, not just the active-status partial index.

## Transaction boundaries

1. Authorize, lock project, find idempotent command/existing active attempt, validate snapshot metadata, insert attempt+job+command, advance latest pointer, commit. Verify actual reference availability in a bounded preflight and again before provider work; an unavailable reference fails before generation.
2. Review command locks attempt/current revision; validates decision/version; records decision+resume job+idempotency result; commit.
3. Worker claim/heartbeat/checkpoint/progress each use short transactions. Never retain ORM sessions over HTTP, SDK, or FFmpeg work.
4. Finalize Ready in one guarded transaction only after the complete verified inventory exists.
