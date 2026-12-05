# Feature Specification: Create Project Videos and Timeline Playback

**Feature Branch**: Not created; specification is independent of the current `main` branch.

**Created**: 2026-09-09

**Status**: Draft — ready for planning

**Input**: User description: Add an action to project items to start video creation using the saved duration, language, short description, and reference image through the existing production_workflow agent. Show a creating or processing indicator, store every generated chunk in the project's existing cloud bucket folder, and expose a timeline-style viewer after completion to play individual chunks or the entire movie, inspired by Adobe Premiere.

**Refinement (2026-09-09)**: Record fallback provenance; represent unresolved failures and evidence-based retry; require trusted execution context; refresh pending reconciliation; align attempt timestamp constraints.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Start Production from a Saved Project (Priority: P1)

A signed-in project owner selects **Create video** on a project card or its details page. The saved brief and reference are used without requiring the owner to re-enter information. The project immediately communicates that work has been requested and then shows its confirmed production state.

**Why this priority**: It connects the existing project workspace to movie production.

**Independent Test**: Start a valid saved project with a controlled production service and verify the accepted inputs, single production attempt, and visible state without waiting for generated media.

**Acceptance Scenarios**:

1. **Given** an owned project with complete settings and an available reference image, **When** its owner selects Create video, **Then** the system starts one production attempt using the saved title, description, exact target duration, language, video type, and original reference image.
2. **Given** an accepted attempt, **When** the owner stays on the list or opens project details, **Then** both views show the same confirmed state and an unavailable Create video action while production is active.
3. **Given** simultaneous clicks, repeated requests, or two open tabs, **When** the owner starts the same project, **Then** at most one active production attempt is created; repeated actions return the existing attempt.
4. **Given** missing or invalid settings, unavailable reference media, or an unavailable production service, **When** creation is requested, **Then** an actionable message is shown and no successful start or completion is claimed.
5. **Given** a visitor or another account, **When** they attempt to start or inspect this project, **Then** access is denied without exposing its private settings or media.
6. **Given** a queued attempt, **When** it is accepted, begins execution, waits for review, and reaches Ready or Failed, **Then** its creation and update times are always present, its start time first appears when execution begins, and its finish time first appears at the terminal transition. Failure before execution retains a null start time.
7. **Given** a current worker and a stale or mismatched execution, **When** either requests generation or a checkpoint change, **Then** only the execution matching the persisted attempt, runtime binding, and current lease generation may proceed. Missing context, prompt-supplied replacements, another attempt's identity, and an expired or superseded lease are rejected without side effects or checkpoint changes.

---

### User Story 2 - Review the Screenplay and Follow Production (Priority: P1)

The owner can follow preparation, review a proposed screenplay, approve it or request revisions, and then follow generation and saving without keeping the page open. A waiting-for-review state is visibly different from ongoing processing.

**Why this priority**: Production must preserve the existing screenplay approval requirement and remain understandable during long-running work.

**Independent Test**: Supply controlled progress, review, revision, and failure events; verify displayed states, explicit approval, and restoration after refresh without generating paid media.

**Acceptance Scenarios**:

1. **Given** a proposed screenplay, **When** review is required, **Then** the project shows **Needs approval** with **Review screenplay**, and no downstream video production begins until the owner explicitly approves that version.
2. **Given** a screenplay under review, **When** the owner submits non-empty revision notes, **Then** a revised screenplay is prepared, saved creative constraints remain intact, and fresh approval is required. Blank notes show a field error and are not submitted.
3. **Given** an outdated review in another tab, **When** approval is submitted after the screenplay changed, **Then** the stale approval is rejected and the current version is displayed.
4. **Given** approved production, **When** its stage or chunk progress changes, **Then** the owner sees the current stage and known completed/total chunk counts. Unknown totals show an indeterminate indicator rather than an invented percentage.
5. **Given** ongoing production or pending approval, **When** the owner navigates away, closes the tab, refreshes, or signs in again, **Then** reopening the project restores its current state without starting duplicate work or losing the review request.
6. **Given** an interrupted connection, **When** progress cannot be refreshed, **Then** the UI marks the last known state as temporarily unavailable or stale and offers manual refresh and reconnection without declaring production failed solely because the browser disconnected.
7. **Given** Failed — outcome unresolved with reconciliation pending, **When** the owner keeps either project view open, **Then** status is polled every two seconds despite the failed state. Confirmed resolution stops automatic polling for that terminal attempt and updates retry eligibility without a reload; manual refresh remains available. Reloading an unresolved attempt resumes polling.
8. **Given** a status view with no successful refresh for six seconds, **When** reconciliation or production is still pending, **Then** the last known state is marked stale with its last successful refresh time and a manual refresh action; failed refreshes do not enable retry or end reconciliation.

---

### User Story 3 - Retain Project Outputs and Recover from Failure (Priority: P1)

The owner receives a completed movie only when its ordered chunks and full movie are available in the project's private storage. If a stage fails, the owner sees what failed and can explicitly retry once safe; an unresolved outcome keeps retry disabled without confusing partial media with completed output.

**Why this priority**: Reliable storage and honest completion are prerequisites for playback.

**Independent Test**: Use representative media fixtures and controlled generation/storage failures to verify project placement, ordering, completion checks, and retry isolation.

**Acceptance Scenarios**:

1. **Given** successfully generated chunks, **When** outputs are saved, **Then** every chunk and the full movie are stored beneath the existing project folder in the configured Google Cloud Storage bucket alongside the reference, with their production order recorded.
2. **Given** all planned chunks and a full movie, **When** their availability and playability are verified, **Then** the attempt becomes **Ready** and **Open timeline** appears on its project card and details page.
3. **Given** a provider refusal, missing chunk, unreadable output, failed upload, or assembly failure, **When** the stage ends unsuccessfully and prior work is confirmed unable to continue, **Then** the attempt shows **Failed**, identifies the affected stage and chunk when known, and offers **Retry creation** without falsely showing Ready. Uncertain outstanding work instead follows the unresolved-failure rules below.
4. **Given** a failed attempt with partial outputs and confirmed retry eligibility, **When** the owner explicitly retries, **Then** a distinct attempt uses the same recorded creative inputs, preserves prior outputs, and never mixes chunks from different attempts into one movie. Valid prior screenplay approval may be reused only if its version and inputs are unchanged.
5. **Given** an interrupted production worker, **When** its configured recovery deadline is reached, **Then** confirmed continuing work remains visible, confirmed failure becomes retryable only with the evidence required by FR-021, and an unconfirmed outcome becomes **Failed — outcome unresolved** with reconciliation pending and Retry creation disabled. An elapsed deadline alone is not evidence that generation stopped; another start cannot bypass this restriction.
6. **Given** requested and produced durations that differ beyond one output video frame, **When** completion is evaluated, **Then** the discrepancy is surfaced and the result is not presented as a fully successful movie.
7. **Given** a permitted generation fallback for a chunk, **When** production records its result, **Then** it retains the original generation path, actual fallback path, reason, and affected chunk identity with the attempt. Project details show a concise notice identifying that chunk, path change, and reason; it remains present after reload and sign-in on a later visit, including if a later stage fails.
8. **Given** an unresolved failure, **When** reconciliation checks recorded runtime execution, provider operations, checkpoints, and stored outputs, **Then** missing events, missing files, timeouts, or an unreachable provider alone do not permit retry. Only recorded evidence that prior execution cannot submit more work and all possible outstanding operations are terminal or conclusively never submitted enables Retry creation.
9. **Given** an unresolved failed attempt with a finish time, **When** reconciliation records delayed results or confirms retry eligibility, **Then** the attempt retains its failure and original finish time, updates its update time and reconciliation evidence, and never becomes Ready from a delayed event. Pending reconciliation ends only when the outcome is established; any subsequent generation requires explicit retry.

---

### User Story 4 - Explore and Play the Movie on a Timeline (Priority: P2)

The owner opens a completed project's timeline to see a large video preview, transport controls, a playhead, and ordered chunk segments. They can select and play one chunk or play the full sequence without manually opening each file.

**Why this priority**: It turns generated files into a usable movie review experience.

**Independent Test**: Open a completed fixture project with several distinct clips and verify selection, individual playback, full-sequence playback, seeking, and navigation independently of generation.

**Acceptance Scenarios**:

1. **Given** a Ready project, **When** the owner selects Open timeline, **Then** the viewer displays the project title, preview, ordered chunk segments labeled by sequence and duration, time ruler, playhead, and total duration.
2. **Given** the timeline, **When** the owner selects a chunk and chooses **Play chunk**, **Then** that chunk is highlighted and plays independently from its beginning, stopping at its end without automatically playing the next chunk.
3. **Given** a completed sequence, **When** the owner selects **Play all**, **Then** playback begins at the start of the movie and advances through every chunk in recorded order with audio, without skipped or duplicated footage and without extra clicks between chunks.
4. **Given** playback in either mode, **When** the owner pauses, resumes, seeks, or changes volume, **Then** the preview, selected segment, and time display reflect that mode and position. Seeking during full playback identifies the corresponding chunk and full-movie time.
5. **Given** active playback, **When** the owner changes mode or selects another chunk, **Then** the previous playback stops and only the newly selected source can play audio.
6. **Given** the viewer, **When** the owner uses **Back to project** or **All projects**, **Then** the expected page opens and playback stops.
7. **Given** a missing or temporarily inaccessible media file, **When** playback is requested, **Then** the viewer presents a recoverable playback error and retry action without starting generation again or treating the missing chunk as successfully played.
8. **Given** a keyboard-only user or narrow screen, **When** they open the viewer, **Then** labeled playback and navigation controls remain operable, focus is visible, and the timeline can scroll without making the main controls unreachable.

### Edge Cases

- A single-chunk movie supports both playback modes without duplicating its content.
- Repeated project titles never influence ownership, output placement, or selection of another project's media.
- Project values changing after start do not silently alter the active attempt; its input snapshot remains authoritative.
- Empty or out-of-order output inventories cannot be mistaken for a complete ordered movie.
- Repeated or delayed progress notifications cannot regress Ready to Processing or apply an old attempt's state to a new attempt.
- Logout removes access to private project views; signing back in restores authorized state without starting work again.
- Expired playback access can be refreshed for the owner; permanent loss of a file shows an error, not an empty successful player.
- A rejected screenplay remains a review/revision step rather than a failed generation job.
- Provider content refusals are reported without attempts to evade the refusal through alternate prompts or providers.
- Multiple fallback events for one chunk remain attributable to that chunk and attempt; reasons are safe for display and never expose credentials. Fallbacks preserve the original reference and approved creative constraints.
- A failed attempt with an unknown provider outcome blocks both Retry creation and a fresh Create video, even though it is no longer processing. Checks may remain pending while evidence is unavailable; the user sees the unresolved outcome rather than a misleading processing spinner or retry promise.
- A lease changing between validation and a checkpoint write cannot let the old execution commit; a late result may inform reconciliation but cannot overwrite accepted production state.
- A queued attempt that fails before execution has a finish time and no start time; waiting for screenplay approval has no finish time.
- Buffering remains distinct from paused playback and failed production; the viewer must not silently skip an unavailable segment.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST expose Create video on eligible owned project cards and details pages using saved project values rather than asking for duplicate entry. (Story 1)
- **FR-002**: Each attempt MUST retain an immutable snapshot of the saved title, short description, exact duration, language, video type, and original reference identity; the existing `production_workflow` MUST receive those values and usable reference media. No required value may silently default. (Story 1; input-change edge case)
- **FR-003**: The system MUST validate ownership, complete settings, and usable reference media before generation; invalid requests MUST produce actionable errors. (Story 1)
- **FR-004**: The system MUST allow at most one active attempt per project, including while waiting for approval, and MUST handle repeated starts and approvals without duplicate work. (Stories 1–2)
- **FR-005**: Project views MUST distinguish **Not started**, **Queued**, **Processing**, **Needs approval**, **Ready**, and **Failed**, including **Failed — outcome unresolved**, with appropriate actions. A local start-request indicator MUST NOT imply acceptance before it is confirmed. (Stories 1–3)
- **FR-006**: Processing views MUST show the known production stage and chunk progress, use an indeterminate indicator when progress is unknown, and retain current state across navigation and later visits. (Story 2)
- **FR-007**: The owner MUST be able to inspect, approve, and request revisions to the proposed screenplay. Only explicit approval of the current version may release downstream production. Revised content MUST require new approval and preserve established creative constraints. (Story 2)
- **FR-008**: Browser disconnection MUST NOT cancel accepted production; unavailable live status MUST be distinguished from a confirmed production failure. Work interrupted outside the browser MUST be classified within documented recovery bounds as confirmed continuing work, confirmed failure, or Failed — outcome unresolved. Reconciliation may remain pending beyond those bounds when evidence is unavailable; no deadline may force retry eligibility. (Stories 2–3)
- **FR-009**: Every generated chunk and the assembled full movie MUST be durably stored within the project's already assigned cloud bucket folder. Attempts MUST have distinguishable outputs without changing the project root or overwriting its original reference. (Story 3)
- **FR-010**: The system MUST record stable chunk identity, attempt identity, sequence order, planned duration, actual playable duration, and private media location. Story order MUST NOT depend on upload completion order or filenames. (Stories 3–4)
- **FR-011**: Ready MUST require all planned chunks and the full movie to be available, readable, ordered, free from duplicated extension footage, and consistent with the approved plan. Duration checks MUST allow no more than one output video frame of rounding difference. (Story 3)
- **FR-012**: Failure MUST identify an actionable stage/chunk context when known. Retry creation MUST require confirmed eligibility under FR-021 and an explicit owner action, preserve earlier outputs, and isolate new outputs. Automatic recovery MUST have bounded retries and MUST NOT bypass refusals or approval. (Story 3)
- **FR-013**: Open timeline MUST appear on both project cards and details after Ready and MUST open that project's completed attempt, never unrelated or mixed-attempt media. (Stories 3–4)
- **FR-014**: The viewer MUST provide ordered chunk segments, selected-chunk highlighting, preview, time ruler, playhead, current/total time, play/pause, seeking, and volume controls. (Story 4)
- **FR-015**: Play chunk MUST stop at the selected chunk's end; Play all MUST play the full ordered sequence, including audio, without per-chunk intervention. Switching sources MUST prevent simultaneous playback. (Story 4)
- **FR-016**: Back to project and All projects MUST be available in the viewer; leaving it MUST stop playback. Primary controls MUST work with a keyboard and at narrow viewport widths. (Story 4)
- **FR-017**: Ownership checks MUST protect starting work, status, screenplay review, timeline access, and every media fetch. Storage credentials and internal service credentials MUST NOT appear in user-visible responses or progress. (Story 1; privacy edge cases)
- **FR-018**: Playback failures MUST offer media retry separately from production retry; missing files and buffering MUST not be represented as successful playback or trigger paid generation. (Story 4)
- **FR-019**: Completed projects MUST default to Open timeline, without automatically starting a new production attempt on refresh, playback, or navigation. (Stories 3–4)

- **FR-020**: Production results MUST durably record every fallback's original generation path, actual fallback path, reason, affected chunk, and attempt identity, including when later production fails. Project details MUST show a concise, credential-free notice that survives reload and later visits. Fallbacks MUST preserve the original reference and approved creative constraints and MUST NOT bypass provider refusals. (Story 3.7; fallback edge case)
- **FR-021**: An uncertain failure MUST retain failed status with an explicit unresolved outcome, reconciliation-pending state, and disabled retry. Both retry and fresh creation MUST be blocked for that project until evidence establishes safety. Reconciliation MUST check persisted runtime invocation state, known provider operation identifiers and outcomes, submission/completion checkpoints, and verified stored artifacts. Retry eligibility requires recorded evidence that the old execution cannot submit further work and every potentially outstanding operation has terminated or was conclusively never submitted. A crash between submission and recording its identifier remains uncertain unless authoritative evidence closes that gap; absence of records, timeouts, lease expiry, and unavailable services are insufficient. Evidence MUST record its source, observed outcome, and check time with the attempt. Each check and automatic recovery retry MUST be bounded, with scheduling and escalation documented in the plan; pending checks MUST continue without starting replacement generation. Resolution updates reconciliation and retry eligibility without resurrecting a failed attempt or implicitly retrying. (Story 3.3–5, 3.8–9)
- **FR-022**: For each start or resume, the worker MUST supply ADK with trusted execution context containing the attempt identity and current lease generation, bound to the persisted job and runtime session/invocation. This context MUST travel through a server-controlled runtime channel separate from user prompts and model-selected tool arguments; neither may create or override it. Before generation side effects, tools MUST validate that context against persisted ownership, attempt/job binding, allowed execution state, and the current unexpired lease. Checkpoint writes MUST enforce the same binding and lease generation atomically with the update, rejecting missing, stale, expired, or mismatched execution without mutation. Read-only reconciliation may observe late results but MUST NOT grant a stale execution authority to generate or update checkpoints. The plan MUST document the concrete transport and its producers/consumers. (Story 1.7; stale-execution edge case)
- **FR-023**: Project list and detail views MUST poll status every two seconds while production, approval, or reconciliation is pending, including when status is failed. Polling for a terminal attempt MUST stop when reconciliation is no longer pending; manual refresh MUST remain available. A pending view without a successful refresh for six seconds MUST show stale-status feedback and the last successful refresh time. Reopening, reconnecting, or manually refreshing MUST recover the persisted reconciliation state and retry eligibility without starting work. (Story 2.5–8)
- **FR-024**: Every production attempt MUST require non-null `created_at` and `updated_at` in persistence and returned attempt records. `started_at` MUST remain null until execution actually begins, then retain that first start time. `finished_at` MUST remain null until Ready or Failed, including Failed — outcome unresolved, and retain that first terminal time. Queuing, lease acquisition alone, and waiting for approval MUST NOT invent execution or completion times. Reconciliation MUST advance `updated_at` when persisted state changes without changing the original start or finish times. All timestamps MUST use UTC, with update/start/finish times no earlier than creation and finish no earlier than start when a start exists. (Stories 1.6, 3.9)

### Key Entities

- **Movie project**: Existing owned movie container with saved creative settings, original reference, and assigned private cloud storage folder; exposes current production status.
- **Production attempt**: One execution for a project, including input snapshot, status, stage, required creation/update times, nullable execution-start/terminal-finish times, chunk progress, failure context, fallback provenance, and output inventory. Unresolved outcome, reconciliation state, evidence, and retry eligibility are durable attributes; a failed attempt can have a distinct successor only after retry is safe.
- **Execution context**: Server-controlled binding of an attempt, persisted job, runtime session/invocation, and lease generation; determines which execution may generate media or change a checkpoint.
- **Fallback provenance**: Original and actual generation paths, safe reason, and affected chunk/attempt identities retained in production results and disclosed in project details.
- **Screenplay review**: Versioned proposed screenplay, revision feedback, approval decision, approving owner, and the input snapshot to which approval applies.
- **Video chunk**: An ordered, independently playable segment belonging to one attempt, with planned/actual duration and a private stored asset reference.
- **Completed movie**: The playable ordered assembly and associated chunk inventory for one successful attempt, including actual total duration.
- **Timeline playback state**: Selected attempt and chunk, individual/full playback mode, playhead, playback status, and volume. It does not change saved production outputs.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In 95% of normal-network trials, selecting Create video shows a pending indicator within one second and a confirmed queued/processing state or actionable start error within five seconds, without re-entering saved settings.
- **SC-002**: In all duplicate-click and two-tab tests, one project has no more than one active attempt and each accepted attempt uses the exact recorded inputs and original reference.
- **SC-003**: In all approval and revision tests, no video chunks are generated before approval of the current screenplay; stale approvals cannot release production.
- **SC-004**: In 95% of normal-network trials, project views reflect confirmed progress or terminal-state changes within five seconds; reopening a project restores its current state within five seconds without restarting work.
- **SC-005**: In all successful production acceptance tests, every planned chunk and full movie is available under the correct private project folder, in the right order, with no missing or duplicated footage and duration within one output frame of the approved plan.
- **SC-006**: In all controlled generation, storage, and recovery failure tests, the owner sees confirmed continuing work, a confirmed failure, or an explicitly unresolved failure within the configured recovery bounds. Every unresolved failure blocks retry and new creation until the required evidence is recorded; no failed attempt is labeled Ready.
- **SC-007**: In 95% of playback trials using a ten-chunk movie over a stable connection with bandwidth at least twice the media bitrate, selected-chunk or full-movie playback starts within three seconds. Play all traverses the complete ordered sequence without additional user actions.
- **SC-008**: At least four of five first-time test users can start production, locate screenplay review, and open and use both playback modes without assistance. Waiting for generation is excluded from task-completion time.
- **SC-009**: All cross-account and signed-out access tests deny private creation, review, status, and playback access; keyboard tests and 390-pixel-wide viewport tests leave every primary action reachable.

- **SC-010**: In all controlled fallback tests, project details identify the original path, fallback path, reason, and affected chunk after reload and a later signed-in visit, including when a later stage fails.
- **SC-011**: In all controlled unresolved-failure tests, visible project views refresh every two seconds while checks are pending, stop automatic refresh for the terminal attempt after resolution, and retain manual refresh. In 95% of normal-network trials, confirmed resolution and retry eligibility appear within five seconds; status becomes visibly stale after six seconds without a successful refresh.
- **SC-012**: In all stale, expired, missing, wrong-attempt, and forged-execution tests, unauthorized generation and checkpoint changes are rejected, including ownership changing immediately before a checkpoint is saved; valid current execution remains able to proceed.
- **SC-013**: All lifecycle acceptance tests preserve creation/update times, leave start and finish absent until their respective events, and retain the original start/finish times after reconciliation. Tests include failure before execution, approval waiting, unresolved failure, and delayed results.

## Assumptions

- This feature extends `001-auth-movie-projects`; existing authentication, saved settings, reference validation, and assigned project storage remain authoritative.
- The user's named `production_workflow` and Google Cloud Storage destination are required integration constraints, not alternatives selected by this specification.
- The existing screenplay approval flow is preserved. Create video initiates preparation; approved production then generates chunks without further per-chunk approval. This follows the current workflow and constitution, rather than introducing automatic screenplay approval.
- The initial timeline is a review and playback workspace inspired by a video editor. Trimming, splitting, rearranging, transitions, effects, multiple tracks, collaboration, download/export controls, cancellation, and regeneration of already successful movies are outside this version.
- Failed-attempt retry may recreate the sequence; selective chunk regeneration is not required. Prior files are retained under the same project root but are not silently reused as part of a new attempt.
- Only a fully completed attempt enables the timeline in this version. Partial output is tracked for progress and diagnostics, not presented as a complete movie.
- The target duration is passed exactly as saved. Actual media duration must satisfy the approved plan within frame rounding; unsupported values or provider limitations must be reported rather than silently substituted.
- Generating a movie can take substantially longer than a page request. No fixed end-to-end generation time is promised; configured retry and recovery deadlines must be documented during planning.
- The configured production service, media provider, and private cloud storage must be available. Their absence is a visible error, not a reason to replace outputs with demo media.
- The requested trusted worker-to-ADK context and timestamp field names are mandatory integration constraints. Their transport and storage implementation belong in the plan; prompts are not a trust boundary. An unresolved failure is terminal for execution but may still require reconciliation; it does not promise eventual retry while authoritative evidence is unavailable.
- Detailed runtime invocation, session resumption, job execution, storage transfer, and persistence design belong in the implementation plan. The supplied [ADK API Server guide](https://adk.dev/runtime/api-server/) is the runtime reference for that work.
