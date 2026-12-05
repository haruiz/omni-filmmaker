# Workspace and Timeline UI Contract

Status: planned interfaces, not implemented by this planning phase.

## Routes and composition

- `/projects`: extend ProjectList cards with ProductionStatus and ProductionActions. Include summaries in the existing paginated response; do not fetch every card separately.
- `/projects/[id]`: retain story/settings/reference and show current attempt, progress, recoverable errors, and Review screenplay when applicable.
- `/projects/[id]/timeline`: owner-authorized server layout; load the Ready attempt's timeline via a server-safe service. Non-ready projects show a return action and current production state, not an empty player.
- Review is an accessible dialog from project details, composed as ScreenplayReviewDialog + ScreenplayReviewForm. Card Review screenplay navigates to those details with review opened.
- Keep WorkspaceShell breadcrumbs, All projects, and Back to project. Update its location labels for timeline routes.

## Actions by production state

| State | Label and primary action | Behavior |
| --- | --- | --- |
| not_started | Create video | Pending mutation appears immediately; no fabricated queued state |
| queued | Queued | Start disabled; view details remains available |
| processing | Processing + stage | Start disabled; known chunk count or indeterminate indicator |
| needs_approval | Needs approval / Review screenplay | No active-processing spinner while waiting on the owner |
| ready | Ready / Open timeline | No regeneration control |
| failed, pending reconciliation | Failed — outcome unresolved / Retry creation disabled | Show “Checking whether previous generation finished”; no production spinner or new Create action |
| failed, resolved | Failed / Retry creation | Enabled only when `retry_allowed`; manual status refresh retained |

Stages: preparing, screenplay, storyboard, generating, saving, assembling, validating, reconciling. Safe display text maps domain enums; never show raw provider payloads or secrets.

## State ownership and synchronization

- React Hook Form + Zod own revision notes and review decisions. Revision notes: trim, required for revise, 1–2,000 characters; approve carries the displayed immutable review version and no feedback. Use a discriminated schema, inferred types, and onTouched/onChange validation behavior.
- `features/production/forms/screenplay-review/{index,schema,types,defaultValues,mappers}.ts` owns setup and submission, outside rendering components.
- TanStack Query owns production summaries, attempts, screenplay reviews and timeline manifests. Hooks live in production/queries; services use the shared HTTP client. No component HTTP calls.
- Poll visible project-list and detail queries every 2 seconds when any summary is queued/processing/needs_approval OR reconciliation_status=pending, even if status=failed. Stop only when no visible summary meets that predicate; a resolved terminal attempt stops its detail polling even while other list items remain active; refresh on focus/reconnect. A separate batched status query may later replace full-list polling, but is not required initially.
- Requests carry abort signals; no overlapping refetches. After 6 seconds without successful status refresh, show a stale-state banner with last successful fetch time and Retry status. Use query fetch-success time, not production updated_at, so an unchanged but freshly confirmed state is not falsely stale. Keep manual refresh available after terminal resolution. Reload restores the server reconciliation flags and resumes pending polling; Offline errors never mutate domain state.
- Start/review/retry success invalidates both production keys and existing project list/detail keys. Cache updates accept only newer versions for the same attempt. A changed latest attempt replaces the prior summary deliberately.
- Existing SessionBoundary clears private caches on owner change; media must additionally pause and remove its source when authentication becomes unresolved or invalid. Already buffered bytes cannot be retracted, but no new requests may be authorized after revocation.
- Playback state lives in a dedicated local hook, not server cache or form state. No new Zustand dependency is needed.

## Fallback notices and attempt times

Project details render the durable `fallbacks` list as concise notices: “Chunk 3 used reference-image generation instead of extension: [safe reason].” Use mapped path labels and escaped reasons. Keep notices visible after reload, reauthentication, and later stage failure; multiple events retain chunk/attempt attribution. Empty provenance means no notice, not an inferred fallback. No browser-local storage is the source of truth.

Render required created/updated times; display an unstarted or unfinished label for nullable start/finish times. Failed — outcome unresolved has a finish time even while reconciliation continues. A newer version may update eligibility without changing the failed label or finish time.

## Timeline behavior

Use one HTML video element. Play all uses the assembled fast-start MP4; Play chunk uses the selected chunk MP4. Both are authenticated same-origin media routes. No iframe or direct public cloud URL.

- Start paused with first chunk selected; no autoplay.
- Clicking a segment stops old playback, selects that chunk and loads it at time zero. Play chunk plays only that source and stops on ended.
- Play all explicitly selects full mode and begins at zero. Pause/resume retains position; Replay all restarts at zero after completion.
- During full playback, map current time to the manifest's half-open `[start,end)` chunk intervals; exact final time belongs to the last chunk. Never infer boundaries from file names.
- Seeking in full mode uses global movie seconds; seeking in chunk mode uses local chunk seconds. The ruler/playhead show corresponding global position while the transport time label identifies local/full mode clearly.
- Mode/source changes pause first, discard stale media events, then load the requested source. Only the current source may play audio.
- One labeled scrub slider supports arrows/Home/End; transport controls are buttons with visible focus. Chunk buttons identify number and duration and expose selection through aria-pressed.
- Render equal or proportionate segment widths with labels; horizontal overflow is confined to the timeline. Main controls remain reachable at 390 px. Thumbnails are optional and never delay access.
- Waiting/stalled events show Buffering. Error shows Retry playback, which reloads the authorized source while preserving the intended position when possible. It never invokes a creation mutation.
- On route exit, auth invalidation, or unmount: pause, remove src, call load(), dispose event listeners.

## Verification

Component tests cover action state table, failed/pending two-second polling and resolution stop with fake timers, six-second stale feedback measured from successful fetches, manual refresh/reconnect, timestamp parsing, durable fallback notices after reload, stale data, review validation, immutable version submission, and cache invalidation. Browser tests use real authentication with fixture media and verify one-chunk/ten-chunk playback, seeking, no overlapping audio, private media denial, keyboard access, navigation cleanup, and mobile viewport layout. The mounted player must be inspected visually; mocked schema tests alone do not prove playback.
