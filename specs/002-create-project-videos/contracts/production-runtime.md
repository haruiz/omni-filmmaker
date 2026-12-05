# Production Runtime and Artifact Contract

Planned internal integration, verified against installed google-adk 2.3.0 source. Pin the tested runtime version during implementation; do not assume later versions retain Workflow interrupt behavior.

## Execution ownership

A new `workers.production` process polls the application ProductionJob table. It calls a private ADK API server through an HTTPX adapter implementing an application ProductionRuntime port. The browser never calls ADK. The worker persists events and domain status; the browser uses bounded polling through authenticated application routes. Existing `omni-filmmaker run` remains a supported development Web UI entry point, not the production scheduler.

Runtime must bind only to a private interface and be reachable only by the application worker. Loopback is appropriate locally; deployed service-to-service access must be authenticated and network-restricted. Never expose the stock unauthenticated ADK surface publicly. The app's API service token must not be forwarded to an arbitrary runtime URL.

## Trusted dispatch channel (FR-022)

Deploy a project-owned private runtime entry point (`runtime.production`) wrapping ADK 2.3.0 `get_fast_api_app(web=False)` with pure ASGI middleware. Authenticate the worker using a dedicated `PRODUCTION_RUNTIME_SERVICE_TOKEN`, distinct from the browser/backend secret, and require `X-Production-Dispatch-ID` on execution requests. The opaque ID selects a persisted RuntimeDispatch; it is not sufficient authorization by itself. Do not forward these headers into prompts, tool arguments, logs, events, or browser responses.

1. Worker commits RuntimeDispatch before sending start/resume. It binds attempt_id, job_id, lease_owner/token/generation, app/user/session, expected invocation (null only on initial invocation), and canonical request digest. It sends the dispatch ID header, not caller-selected authority fields in the message.
2. Middleware authenticates the service, resolves the dispatch through the application persistence port, compares run body identity/digest with the binding, validates current persisted lease and allowed attempt state, and claims prepared -> started atomically. Duplicate dispatch returns 409 and requires reconciliation; it must never call Runner a second time. Unknown or mismatched dispatch fails closed. Session creation/read is separately authenticated and restricted to the worker's persisted attempt binding. Disable unneeded execution/state-mutation endpoints; reject run state_delta/custom_metadata authority overrides.
3. Set an immutable execution context in a ContextVar around the entire downstream ASGI call, including consumption of StreamingResponse; reset in finally on completion/cancellation. Do not use BaseHTTPMiddleware or reset on response creation. Concurrent requests must not share context. Pass context explicitly to offloaded adapters where context propagation is not guaranteed.
4. Tool wrappers read context, compare actual ADK session/user and ToolContext.invocation_id, and pass a domain execution value to use cases. Initial invocation is bound once using compare-and-set before any production side effect; resume must match the recorded invocation. Missing context never falls back to prompt/session-state identity. Existing standalone CLI tools retain an explicitly separate local execution composition, with no authority over application production attempts.
5. Before provider submission, upload, assembly or state mutation, use a short transaction to lock/check current job owner/token/generation and expiry, dispatch, attempt, snapshot and checkpoint relationship. Preparation and screenplay revision require valid execution ownership but no prior approval; storyboard, video generation, media upload and assembly require approval of the current screenplay and input snapshot. State updates validate the approval appropriate to their stage, so recording a pending review is allowed before approval. Every checkpoint/progress write repeats these checks atomically with its update and attempt version predicate; zero rows or mismatched relationships means rejection. Lease takeover cannot interleave between validation and guarded commit. No DB transaction spans remote calls or media processing.
6. A new lease creates a new dispatch; it never upgrades an old execution's context. A separate reconciliation job may read provider/session/artifact outcomes and append evidence under its own fence, but cannot submit generation or mutate old checkpoints as if it were the old worker. Already accepted external work may continue after lease loss; fencing alone does not prove retry safety.

Producers/consumers: worker creates binding and sends header; middleware authenticates/resolves and installs context; ADK tool wrappers validate actual invocation and pass a domain value; persistence adapters enforce the fence; reconciler writes evidence separately. Compatibility fixtures must prove context lifetime through SSE and cancellation before deployment.

## Session and turn protocol

1. The worker creates `/apps/production_workflow/users/{owner_uuid}/sessions/{attempt_uuid}` with POST, using a session identity recorded before dispatch. Retrieve that exact session on a replay/conflict rather than making another.
2. Initial `/run_sse` request carries `appName:production_workflow`, internally assigned `userId`/`sessionId`, and `newMessage` with `role:user` and parts containing the canonical saved creative brief and original image `inlineData:{mimeType,data}`. Use actual stored bytes and pinned generation, not a text URI alone. Limit media to the already validated project image limits.
3. The canonical brief names title, short description, exact duration text, language, and narrative/dialogue/mixed mode explicitly. Preserve the original reference through revisions, storyboard, continuation, and fallback. Attempt IDs and output destinations are trusted execution context, not prompt-selected paths.
4. Persist invocation ID and deduplicate each event by its ADK event ID before updating the attempt. The `adk_request_input` functionCall identifies a pending interrupt through its id and args.message. Save an immutable screenplay revision before exposing Needs approval. Use structured node/stage context to classify approval versus feedback; never infer authorization by parsing natural-language model text.
5. Resume the same invocation with `/run_sse` body:

```json
{
  "appName": "production_workflow",
  "userId": "<server-owned-owner-id>",
  "sessionId": "<attempt-id>",
  "invocationId": "<persisted-invocation-id>",
  "newMessage": {
    "role": "user",
    "parts": [{
      "functionResponse": {
        "name": "adk_request_input",
        "id": "<pending-interrupt-id>",
        "response": {"result": "yes"}
      }
    }]
  }
}
```

6. Revision is one browser command but two existing workflow turns: resume the approval interrupt with `result:no`, then resume the subsequent `get_user_feedback` interrupt with the saved notes. Persist both delivery checkpoints. If interrupted between them, reconcile events and deliver only the missing step. Bare text sent as a new invocation is not the approval contract.
7. Event stream EOF, an assistant final message, or an ADK artifact alone is not completion. Only the application's verified manifest permits Ready. A pending interrupt releases the job lease; it is not a failed or stalled provider call.

## Durable recovery and bounds

- Initial worker concurrency: one attempt per worker, one chunk generation at a time within an attempt; multiple workers may serve different projects.
- Lease 60 seconds; heartbeat every 15 seconds; scan every 5 seconds; begin reconciliation within 120 seconds of loss. The initial reconciliation window lasts at most 120 seconds after its first check (at most 240 seconds from detected loss to an unresolved terminal classification). Use fencing generations in all writes and provider-operation checkpoints.
- Provider readiness deadline: 30 minutes per submitted operation; active execution deadline: two hours per attempt, excluding review wait. FFmpeg command deadline: 10 minutes. These are validated operator settings, not UI completion estimates.
- Safe metadata/download reads and create-only uploads: at most three attempts with 1/2/4-second bounded delays. No automatic replay of ambiguous non-idempotent provider submission or refusal.
- On lost stream, first inspect persisted session events and provider checkpoint IDs. Resume only a known unresolved interrupt or recover known results; never submit another initial creative brief speculatively.
- Before every costly side effect, verify the current lease fence, snapshot and approval. Journal prepared/submitted/observed/completed states and provider operation IDs. Fencing prevents stale commits, but cannot cancel already accepted external work.
- If remote outcome remains uncertain after 120 seconds of reconciliation, mark failed with `retry_allowed:false` and a durable unresolved-operation guard. Set outcome_unresolved=true and reconciliation_status=pending. Subsequent starts/retries remain blocked until the complete evidence rule below is satisfied. Report uncertainty clearly; do not promise exactly-once execution from a provider without idempotency support.
- Worker shutdown closes HTTP streams, records interruption, terminates owned subprocesses within a grace deadline and leaves recoverable checkpoints. A runtime request may cancel when its worker connection closes; browser closure alone never affects this connection.

### Reconciliation evidence and ongoing checks (FR-021)

After terminal unresolved classification, enqueue a read-only reconcile job every 30 seconds, with at most one such job running per attempt. Each pass has a 20-second total deadline, uses known provider operation IDs, persisted ADK invocation/dispatch state, every prepared/submitted/uncertain checkpoint, and generation-pinned artifact metadata. Record observed sources/outcomes/check time; update reconciliation_checked_at and next-check time. Three bounded read attempts must fit inside the pass deadline; no retry submits media. After 30 minutes pending, emit an operator diagnostic without enabling retry; checks continue at the same bounded cadence. Browser manual refresh only reads status.

Resolve only when evidence establishes both (a) old runtime execution cannot submit further work, including any in-flight tool dispatch, and (b) every possible external submission has terminated or was conclusively never submitted. A closed stream, expired lease, missing file/event, provider timeout, or absent operation ID is insufficient. A prepared checkpoint whose provider acceptance may precede its recorded ID stays unresolved until authoritative provider/runtime evidence closes that gap. Cancellation counts only when confirmed terminal, not merely requested. If evidence is unavailable indefinitely, retain Failed — outcome unresolved; there is no force-retry action.

Under project/attempt locks and the current reconcile-job fence, persist evidence and set reconciliation_status=resolved, outcome_unresolved=false, retry_allowed=true, reconciliation_resolved_at, updated_at and a new version. Preserve failed status and its original finished_at; delayed outputs are diagnostic artifacts and never resurrect Ready. Stop scheduling checks when resolved. An explicit owner retry creates a new attempt; no reconciliation path generates automatically.

## Tools and shared use cases

Extract touched provider, artifact and assembly operations from `agents/cinematography/tools.py` and `agents/production_tools.py` behind application ports and use cases. Existing ADK/CLI tools remain wrappers so local workflows share the same correctness rules. Domain/application code must not import ADK, HTTPX, GCS, SQLAlchemy or composition roots.

Each attempt gets a private temporary workspace keyed by project+attempt UUID. No shared output globbing. Enforce exact target duration and deterministic chunk plan before generation; reject provider-incompatible values instead of capping/defaulting them silently. Record supported model limits in configuration and validate plan totals with decimal arithmetic.

Provider/storage synchronous calls use explicit offloading; FFmpeg uses supervised subprocess execution. Heartbeats must continue while those operations run. Standardize compatible playable MP4 video/audio streams, trim cumulative extension footage to the novel segment, and assemble from the explicit ordered manifest. Probe every chunk and movie, check expected streams, decode readability, and compare durations with rational frame timing before upload/finalization.

## Artifact and progress outputs

Internal progress event: schema_version, attempt_id, fence, unique event_id, monotonic sequence, stage, chunk_id nullable, completed_chunks, total_chunks nullable, timestamp, safe error nullable. Persist before publishing summary. Events for another attempt/fence cannot modify this one.

Every output references a server-chosen project prefix and attempt subfolder as defined in data-model.md. Upload each verified chunk immediately, then record object generation/digest/size and update its count. Upload full movie and manifest last; verify them before atomically finalizing Ready. Keep previous attempt outputs and original reference intact.

FFmpeg assembly input is ordered asset metadata, never `glob('chunk_*.mp4')`. Timeline offsets derive actual segment duration; final movie timing must agree within one output frame. Use fast-start layout for responsive playback. Store assembled and individual media even though the full-movie player uses only the assembled source.

### Fallback production results (FR-020)

Each permitted fallback emits a structured result containing fallback_id, attempt_id, chunk_id, original_generation_path, fallback_generation_path, reason_code and sanitized reason. The tool use case validates reference/approval continuity, records ProductionFallback under the current execution fence before fallback submission, and returns its ID with the chunk result. Deduplicate by checkpoint/ordinal. Persist multiple events independently and retain them when later stages fail. The final manifest includes the same provenance; project details read persisted rows rather than parsing agent narration or requiring a successful final manifest. A persistence failure blocks fallback submission. Never use fallback to evade provider refusal.

## Required contract proofs

Use controlled nodes/provider responses to verify initial reference propagation, RequestInput serialization, yes/no+feedback resumption, persistent restart replay, duplicate event handling, lease loss, uncertain submission guards, and refusal handling. Also prove dispatch forgery/mismatch rejection, initial invocation binding, duplicate dispatch exclusion, stale checkpoint race rejection, concurrent context isolation, SSE cancellation cleanup, fallback reload after later failure, reconciliation evidence completeness and timestamp invariants. Use real local media fixtures to prove trimming, ordering, streams, timing and MP4 seeking. Add one opt-in live run with recorded runtime/model configuration before claiming provider integration is verified.

Sources: [ADK API Server guide](https://adk.dev/runtime/api-server/); installed `.venv/lib/python3.11/site-packages/google/adk/` is not assumed as a fixed path—resolve using the installed package. Key inspected modules: `cli/api_server.py`, `workflow/utils/_workflow_hitl_utils.py`, `workflow/utils/_rehydration_utils.py`, `workflow/_workflow.py`, and repository `agents/screenwriter_workflow/agent.py`.
